import os
import uuid
import tempfile
import shutil
from flask import render_template, request, jsonify, send_from_directory, current_app
from flask_login import login_required, current_user
from app.routes import novel_bp
from app.models.project import Project, Script, NovelSegment
from app.services.deepseek import get_deepseek_service
from app.services.image_gen import get_image_service
from app.services.tts import generate_narration, create_segment_video, concat_videos
from app.utils.decorators import project_owner_required
from app import db


NOVEL_SYSTEM_PROMPT = """你是一位专业的小说推文写手，擅长创作适合社交媒体传播的短篇故事。你的任务是根据用户提供的主题/创意，创作一篇第三人称口述风格的短篇故事，用于制作"图片+配音"形式的推文视频。

【写作要求】
1. **开头3秒必须抓人——这是最重要的要求！**：你的故事将被做成视频，前3秒（约前2个段落）决定观众是否划走。开头必须具备以下特点之一：
   - **悬念式**：抛出一个让人想知道的疑问或谜团。如："谁也没想到，那扇门后面藏着一个秘密，足以毁掉她的一切。"
   - **冲突式**：直接切入一个紧张/激烈的瞬间。如："刀光闪过，他下意识抬手去挡，鲜血顺着指缝滴落。"
   - **反转式**：用一个意料之外的开场钩住观众。如："她穿上婚纱那天，收到了一条来自死者的短信。"
   - **画面冲击式**：用极具视觉冲击力的画面开场。如："整个城市陷入火海，只有她站在楼顶，手里握着最后一个火柴。"
   不要铺垫，不要背景介绍，直接甩出最精彩的那一帧画面！

2. **第三人称叙事**：通篇使用第三人称视角，以"讲述者"的口吻娓娓道来。适合做成配音朗读+配图的形式。

3. **强画面感**：每个段落只描述一个具体的画面或动作瞬间，便于AI生成对应的配图。描写场景、人物动作、表情细节、光影氛围。

4. **段落极短**：每个段落控制在40-80字（2-3句话），一个段落只讲一个画面。段落之间用空行分隔。全文至少12-20个段落。这是为了给每段配一张图，形成丰富的图文流。

5. **情感饱满**：故事要有情感张力——悬念、感动、震撼、温馨。让读者有代入感。

6. **节奏紧凑**：每段推进剧情一步，不要拖沓。全文控制在1000-2000字。

7. **语言流畅自然**：口语化的书面语，不要过于文学腔，像朋友在给你讲一个精彩的故事。

输出格式：
标题：xxx

段落1的正文（40-80字，一个画面）

段落2的正文（40-80字，一个画面）

段落3的正文（40-80字，一个画面）
...

用空行分隔每个段落，不要编序号。全文至少12个段落。"""


ILLUSTRATION_SYSTEM_PROMPT = """你是一位专业的插画师。根据故事的每个段落，为每个段落生成1张插画提示词。

要求：
1. 每个段落生成1张配图提示词，精准捕捉该段落的核心画面
2. 配图提示词用英文，anime/manga/comic illustration风格
3. 所有段落的插画保持统一的日系漫画/二次元风格
4. 提示词需包含：场景构图、人物位置/动作、光影氛围、色彩倾向

输出格式（每个段落之间用===分隔）：
段落编号：1
配图提示词：english illustration prompt (scene composition, lighting, mood)

请严格按格式输出。为每个段落都输出配图提示词，不要跳过任何段落。"""


@novel_bp.route('/projects/<int:project_id>/novel')
@login_required
@project_owner_required
def view_novel(project_id):
    project = db.session.get(Project, project_id)
    script = Script.query.filter_by(project_id=project_id).first()
    segments = NovelSegment.query.filter_by(project_id=project_id) \
        .order_by(NovelSegment.segment_number.asc()).all()
    return render_template('novel/detail.html', project=project,
                           script=script, segments=segments,
                           active_step='novel')


@novel_bp.route('/projects/<int:project_id>/novel/generate-story', methods=['POST'])
@login_required
@project_owner_required
def generate_story(project_id):
    project = db.session.get(Project, project_id)
    data = request.get_json() or {}
    topic = data.get('topic', project.description or project.name)

    if not topic.strip():
        return jsonify({'success': False, 'message': '请提供故事主题或创意描述。'}), 400

    try:
        service = get_deepseek_service()
        result = service.generate(
            f'请根据以下主题创作一篇短篇故事：\n{topic}',
            system_prompt=NOVEL_SYSTEM_PROMPT,
            max_tokens=4096,
        )
    except ValueError as e:
        return jsonify({'success': False, 'message': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'message': f'故事生成失败：{str(e)}'}), 500

    raw = result.strip()
    lines = raw.split('\n')
    title = project.name

    # Try to extract title from first line
    content_lines = []
    for line in lines:
        if line.startswith('标题：') or line.startswith('标题:'):
            title = line.split('：', 1)[-1].split(':', 1)[-1].strip() or title
        else:
            content_lines.append(line)

    content = '\n'.join(content_lines).strip()

    existing = Script.query.filter_by(project_id=project_id).first()
    if existing:
        existing.title = title
        existing.content = content
        existing.generated_prompt = topic
    else:
        script = Script(
            project_id=project_id,
            title=title,
            content=content,
            generated_prompt=topic,
        )
        db.session.add(script)

    # Parse paragraphs for preview
    paragraphs = _parse_paragraphs(content)

    project.status = 'script'
    db.session.commit()

    return jsonify({
        'success': True,
        'title': title,
        'content': content,
        'paragraphs': paragraphs,
        'paragraph_count': len(paragraphs),
    })


@novel_bp.route('/projects/<int:project_id>/novel/save-story', methods=['POST'])
@login_required
@project_owner_required
def save_story(project_id):
    data = request.get_json()
    title = (data.get('title', '') or '').strip()
    content = (data.get('content', '') or '').strip()

    if not content:
        return jsonify({'success': False, 'message': '故事内容不能为空。'}), 400

    existing = Script.query.filter_by(project_id=project_id).first()
    if existing:
        existing.title = title or existing.title
        existing.content = content
    else:
        script = Script(
            project_id=project_id,
            title=title or 'Untitled',
            content=content,
        )
        db.session.add(script)

    project = db.session.get(Project, project_id)
    if project.status == 'draft':
        project.status = 'script'
    db.session.commit()

    paragraphs = _parse_paragraphs(content)
    return jsonify({
        'success': True,
        'message': '故事已保存。',
        'paragraph_count': len(paragraphs),
    })


@novel_bp.route('/projects/<int:project_id>/novel/generate-illustrations', methods=['POST'])
@login_required
@project_owner_required
def generate_illustrations(project_id):
    script = Script.query.filter_by(project_id=project_id).first()
    if not script or not script.content.strip():
        return jsonify({'success': False, 'message': '请先生成或编写故事。'}), 400

    paragraphs = _parse_paragraphs(script.content)
    if not paragraphs:
        return jsonify({'success': False, 'message': '故事内容为空。'}), 400

    # Step 1: Use DeepSeek to generate image prompts for each paragraph
    para_text = '\n\n'.join(f'段落{i+1}：{p}' for i, p in enumerate(paragraphs))
    try:
        text_service = get_deepseek_service()
        result = text_service.generate(
            f'请为以下故事的每个段落生成配图提示词。\n\n{para_text}',
            system_prompt=ILLUSTRATION_SYSTEM_PROMPT,
            max_tokens=4096,
        )
    except ValueError as e:
        return jsonify({'success': False, 'message': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'message': f'插画提示词生成失败：{str(e)}'}), 500

    # Parse image prompts: returns list of strings (one per paragraph)
    prompts = _parse_image_prompts(result, len(paragraphs))

    # Step 2: Generate images — one per paragraph
    image_service = get_image_service()
    new_segments = []

    for i, para in enumerate(paragraphs):
        img_prompt = prompts[i] if i < len(prompts) else ''

        if not img_prompt or not img_prompt.strip():
            img_prompt = _stylize_illustration_prompt(
                f'illustration depicting: {para[:200]}'
            )
        else:
            img_prompt = _stylize_illustration_prompt(img_prompt)

        image_url = ''
        try:
            image_url = image_service.generate(img_prompt)
            if image_url and image_url.startswith('/uploads/'):
                image_url = ''
        except Exception:
            pass

        new_segments.append({
            'project_id': project_id,
            'segment_number': i + 1,
            'content': para,
            'image_prompt': img_prompt,
            'image_url': image_url,
        })

    # Step 3: Only NOW delete old segments and insert new ones (atomic)
    NovelSegment.query.filter_by(project_id=project_id).delete()
    created = []
    for seg_data in new_segments:
        segment = NovelSegment(**seg_data)
        db.session.add(segment)
        created.append(segment)

    project = db.session.get(Project, project_id)
    project.status = 'illustrated'
    project.merged_video_url = ''
    db.session.commit()

    return jsonify({
        'success': True,
        'segments': [{
            'id': s.id,
            'segment_number': s.segment_number,
            'content': s.content,
            'image_prompt': s.image_prompt,
            'image_url': s.image_url,
        } for s in created],
    })


@novel_bp.route('/projects/<int:project_id>/novel/<int:seg_id>/regenerate-image', methods=['POST'])
@login_required
@project_owner_required
def regenerate_segment_image(project_id, seg_id):
    segment = NovelSegment.query.filter_by(id=seg_id, project_id=project_id).first_or_404()
    data = request.get_json() or {}
    prompt = (data.get('image_prompt', '') or '').strip()

    if not prompt:
        prompt = segment.image_prompt
    if not prompt:
        return jsonify({'success': False, 'message': '请提供图片提示词。'}), 400

    prompt = _stylize_illustration_prompt(prompt)

    try:
        image_service = get_image_service()
        image_url = image_service.generate(prompt)
        if image_url and not image_url.startswith('/uploads/'):
            segment.image_url = image_url
            segment.image_prompt = prompt
            db.session.commit()
            return jsonify({'success': True, 'image_url': image_url})
        return jsonify({'success': False, 'message': '图片生成返回了无效链接。'}), 500
    except Exception as e:
        return jsonify({'success': False, 'message': f'图片生成失败：{str(e)}'}), 500


@novel_bp.route('/projects/<int:project_id>/novel/<int:seg_id>/update', methods=['POST'])
@login_required
@project_owner_required
def update_segment(project_id, seg_id):
    segment = NovelSegment.query.filter_by(id=seg_id, project_id=project_id).first_or_404()
    data = request.get_json()

    if 'content' in data:
        segment.content = data['content']
    if 'image_prompt' in data:
        segment.image_prompt = data['image_prompt']
    if 'image_url' in data:
        segment.image_url = data['image_url']

    db.session.commit()
    return jsonify({'success': True, 'message': '段落已更新。'})


@novel_bp.route('/projects/<int:project_id>/novel/generate-video', methods=['POST'])
@login_required
@project_owner_required
def generate_novel_video(project_id):
    """Generate narrated video from illustrated novel segments."""
    segments = NovelSegment.query.filter_by(project_id=project_id) \
        .order_by(NovelSegment.segment_number.asc()).all()

    if not segments:
        return jsonify({'success': False, 'message': '请先生成配图。'}), 400

    # Filter segments with images
    valid_segments = [s for s in segments if s.image_url and not s.image_url.startswith('/uploads/')]
    if len(valid_segments) < 2:
        return jsonify({'success': False, 'message': '至少需要2个有图片的段落。'}), 400

    data = request.get_json() or {}
    voice = data.get('voice', 'female')

    # Set generating status BEFORE starting (survives browser refresh)
    project = db.session.get(Project, project_id)
    project.status = 'video_generating'
    db.session.commit()

    novel_dir = os.path.join(current_app.config['UPLOAD_FOLDER'], 'novel_videos')
    os.makedirs(novel_dir, exist_ok=True)
    tmp_dir = tempfile.mkdtemp(prefix='novel_video_')
    segment_videos = []

    try:
        # Step 1: Generate TTS audio + video for each segment
        for seg in valid_segments:
            text = seg.content.strip()
            if not text:
                continue

            # Generate narration audio
            audio_path = os.path.join(tmp_dir, f'seg_{seg.segment_number}.mp3')
            try:
                generate_narration(text, audio_path, voice=voice)
            except Exception as e:
                # Fallback: create silent audio
                import subprocess
                subprocess.run([
                    'ffmpeg', '-y', '-f', 'lavfi',
                    '-i', 'anullsrc=r=24000:cl=mono',
                    '-t', str(max(len(text) / 5, 3)),
                    '-c:a', 'libmp3lame', '-b:a', '32k',
                    audio_path,
                ], capture_output=True, timeout=30)

            # Create video from image + audio
            video_path = os.path.join(tmp_dir, f'seg_{seg.segment_number}.mp4')
            try:
                create_segment_video(seg.image_url, audio_path, video_path)
                segment_videos.append(video_path)
            except Exception:
                continue

        if len(segment_videos) < 2:
            return jsonify({'success': False, 'message': '视频片段生成失败，请重试。'}), 500

        # Step 2: Concatenate all segment videos
        prefix = f'novel_{project_id}_{uuid.uuid4().hex[:8]}'
        merged_filename = f'{prefix}.mp4'
        merged_path = os.path.join(novel_dir, merged_filename)

        concat_videos(segment_videos, merged_path)

        # Save to project
        project = db.session.get(Project, project_id)
        merged_url = f'/uploads/novel_videos/{merged_filename}'
        project.merged_video_url = merged_url
        project.status = 'done'
        db.session.commit()

        return jsonify({
            'success': True,
            'video_url': merged_url,
            'segment_count': len(segment_videos),
        })

    except Exception as e:
        # Revert status on failure
        project = db.session.get(Project, project_id)
        project.status = 'illustrated'
        db.session.commit()
        return jsonify({'success': False, 'message': f'视频生成失败：{str(e)}'}), 500

    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


@novel_bp.route('/uploads/novel_videos/<path:filename>')
@login_required
def serve_novel_video(filename):
    novel_dir = os.path.join(current_app.config['UPLOAD_FOLDER'], 'novel_videos')
    return send_from_directory(novel_dir, filename)


def _parse_paragraphs(content):
    """Split story content into paragraphs."""
    if not content:
        return []
    parts = content.strip().split('\n\n')
    return [p.strip() for p in parts if p.strip()]


def _parse_image_prompts(text, expected_count):
    """Parse AI output to extract one image prompt per paragraph.
    Returns a list of strings (one per paragraph)."""
    prompts = []
    blocks = text.split('===')
    for block in blocks:
        block = block.strip()
        if not block:
            continue
        prompt = ''
        for line in block.split('\n'):
            line = line.strip()
            if '配图提示词：' in line or '配图提示词:' in line:
                prompt = line.split('：', 1)[-1].split(':', 1)[-1].strip()
                break
        if prompt:
            prompts.append(prompt)

    while len(prompts) < expected_count:
        prompts.append('')
    return prompts


def _stylize_illustration_prompt(prompt):
    """Ensure illustration prompt has anime/manga/comic style keywords."""
    prompt = prompt.strip()
    style_keywords = ['anime', 'manga', 'cartoon', 'illustration', 'comic', 'stylized', '2d']
    if not any(kw in prompt.lower() for kw in style_keywords):
        prompt = prompt + ', anime style, manga illustration, comic art, beautiful detailed illustration'
    return prompt
