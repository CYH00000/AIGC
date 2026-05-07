import os
import logging
import shutil
import uuid
import subprocess
import tempfile
import requests as http_requests
from flask import render_template, request, jsonify, current_app, send_from_directory
from flask_login import login_required, current_user
from app.routes import storyboard_bp
from app.models.project import Project, Script, Storyboard, Video, Character, Background
from app.services.deepseek import get_deepseek_service
from app.services.image_gen import get_image_service
from app.services.video_gen import get_video_service
from app.utils.decorators import project_owner_required
from app import db

logger = logging.getLogger(__name__)


STORYBOARD_SYSTEM_PROMPT = """你是一位拥有30年从业经验的专业影视导演。根据提供的剧本（包含章节划分）和角色信息，将每个章节拆解为分镜脚本，并为每个分镜设计首帧和尾帧的画面。

剧本中的章节用 ## 标记，如 "## 第1章：开端"。

**⚠️ 核心铁律：每个章节至少生成3个分镜场景，绝对不能只生成1个！即使剧本内容较短，也要从不同角度（远景/近景/特写）拆分为多个镜头。1个镜头根本无法讲好一个章节的故事！**

每个章节的推荐分镜数：
- 剧本300字以内的章节 → 2-3个分镜
- 剧本300-600字的章节 → 3-4个分镜
- 剧本600字以上的章节 → 4-5个分镜

每个分镜包含以下字段：

【基本信息】
- 场景描述：详细描述画面内的人物连续动态过程，包括面部表情、身体语言、微动作。必须是动态过程而非静态描述。
- 人物位置：人物在画面中的位置关系（前景/中景/后景/左/右/中心）
- 对白：该镜头中的台词原文（必须忠于剧本原文字）
- 对白语调：平稳/上扬/下沉/颤抖/急促/缓慢/哽咽/冰冷/温柔/愤怒压抑/兴奋高昂
- 对白音量：耳语(30dB)/轻声(40dB)/正常对话(60dB)/大声(70dB)/呼喊(80dB)/嘶吼(90dB)
- 时长：镜头时长（秒），对白字数÷3字/秒估算

【运镜】
- 运镜方式：固定/推/拉/摇/移/跟/升/降/手持/斯坦尼康
- 运镜速度：极缓/缓慢/匀速/快速/急速

【首帧画面提示词】（用于AI图片生成）
必须详细描述该镜头的「起始画面」。首帧提示词要足够详细，让AI能精准生成该镜头的第一帧静态画面。
- **必须引用角色外貌**：首帧提示词中必须使用上面"已创建的角色信息"中的角色名和具体外貌描述（如"[角色名]，外貌：具体的外貌特征"），严禁自己编造角色的外貌！
- **必须引用场景/背景**：首帧提示词中必须出现已创建的场景/背景名（用 场景：xxx 格式）
- 语言保持一致：中文剧本用中文写提示词，英文剧本用英文写

【尾帧画面提示词】（用于AI图片生成）
必须详细描述该镜头的「结束画面」：经过该镜头的动作和运镜后，画面最终定格在什么状态。
- 同样必须使用已创建角色的具体外貌描述，严禁自己编造
- 尾帧画面应和首帧画面有明显的变化（人物移动、表情变化、镜头推拉等），体现该镜头的动态过程

【首尾帧衔接】
- 第一镜的首帧填"无（本镜头为第一镜）"
- 后续每镜的首帧内容应承接上一镜尾帧的画面状态
- 每镜尾帧要写出具体画面状态，以便下一镜首帧精确引用

【视频综合提示词】（用于AI视频生成）
融合场景描述、对白、运镜、首尾帧变化，形成一段完整的视频生成提示词。必须包含：
- 角色引用（[角色名] 格式）
- 场景引用（场景：xxx 格式）
- 对白（「语调，音量：台词」格式）
- 运镜方式

请严格用以下格式输出（**同一章节内的不同场景之间必须用===分隔**）：

章节：第1章：章节标题
场景编号：1
场景描述：xxxx（动态过程描述）
人物位置：xxxx
对白：xxxx（剧本原台词）
对白语调：xxx
对白音量：xxx
运镜方式：xxx
运镜速度：xxx
首帧提示词：xxxx（用于生成首帧AI图片的详细提示词）
尾帧提示词：xxxx（用于生成尾帧AI图片的详细提示词）
视频提示词：xxxx（综合首尾帧变化和动态过程的视频生成提示词）
时长：N
===
场景编号：2
场景描述：xxxx
人物位置：xxxx
对白：xxxx
对白语调：xxx
对白音量：xxx
运镜方式：xxx
运镜速度：xxx
首帧提示词：xxxx
尾帧提示词：xxxx
视频提示词：xxxx
时长：N
===
场景编号：3
场景描述：xxxx
人物位置：xxxx
对白：xxxx
对白语调：xxx
对白音量：xxx
运镜方式：xxx
运镜速度：xxx
首帧提示词：xxxx
尾帧提示词：xxxx
视频提示词：xxxx
时长：N

（下一个章节继续用相同格式，章节行开头写"章节：第2章：xxx"，然后用===分隔该章节的各个场景）

**重要提醒：**
1. 以上每一个字段都必须输出，不能遗漏！
2. 每个章节必须输出至少3个场景，用===分隔！
3. 同一章节内的场景2、3、4不需要重复写"章节："行，第一次写了就行
4. 跨章节时才需要写新的"章节：第X章：xxx"
5. 不要用数字编号以外的任何符号来标注字段名（如不要用**加粗**）"""



# ── Page View ────────────────────────────────────────────────────────────────

@storyboard_bp.route('/projects/<int:project_id>/storyboard')
@login_required
@project_owner_required
def view_storyboard(project_id):
    project = db.session.get(Project, project_id)
    storyboards = Storyboard.query.filter_by(project_id=project_id) \
        .order_by(Storyboard.chapter_number.asc(), Storyboard.scene_number.asc()).all()
    script = Script.query.filter_by(project_id=project_id).first()
    characters = Character.query.filter_by(project_id=project_id) \
        .order_by(Character.created_at.asc()).all()
    backgrounds = Background.query.filter_by(project_id=project_id) \
        .order_by(Background.created_at.asc()).all()
    videos = Video.query.filter_by(project_id=project_id) \
        .order_by(Video.created_at.desc()).all()
    return render_template('storyboard/detail.html', project=project,
                           storyboards=storyboards, script=script,
                           characters=characters, backgrounds=backgrounds,
                           videos=videos, active_step='storyboard')


# ── AI Storyboard Generation ─────────────────────────────────────────────────

@storyboard_bp.route('/projects/<int:project_id>/storyboard/generate', methods=['POST'])
@login_required
@project_owner_required
def generate_storyboard(project_id):
    script = Script.query.filter_by(project_id=project_id).first()
    if not script or not script.content.strip():
        return jsonify({'success': False, 'message': '请先生成或编写剧本。'}), 400

    characters = Character.query.filter_by(project_id=project_id) \
        .order_by(Character.created_at.asc()).all()
    char_context = ''
    if characters:
        char_context = '\n\n【已创建的角色信息 - 首帧/尾帧/视频提示词中必须原样使用下面的外貌描述，严禁自创！】\n'
        char_context += '以下是角色的确切外貌，生成任何画面提示词时直接复制粘贴：\n'
        for i, c in enumerate(characters):
            char_context += f'\n角色{i+1}：{c.name}\n'
            char_context += f'  性格：{c.description}\n'
            char_context += f'  外貌：{c.appearance}\n'
            urls = c.all_image_urls
            if urls:
                char_context += f'  参考图：{",".join(urls[:3])}\n'

    backgrounds = Background.query.filter_by(project_id=project_id) \
        .order_by(Background.created_at.asc()).all()
    bg_context = ''
    if backgrounds:
        bg_context = '\n\n【已创建的场景/背景信息 - 分镜中的首帧/尾帧提示词要体现对应的场景环境】\n'
        for i, bg in enumerate(backgrounds):
            bg_context += f'\n场景{i+1}：{bg.name}\n'
            bg_context += f'  描述：{bg.description}\n'
            bg_context += f'  提示词：{bg.image_prompt}\n'
            if bg.image_url and not bg.image_url.startswith('/uploads/'):
                bg_context += f'  场景参考图：{bg.image_url}\n'

    try:
        service = get_deepseek_service()
        prompt = f"请根据以下剧本、角色信息和场景背景信息，为剧本中的【每一个章节】生成分镜脚本。\n\n⚠️ 重要：每个章节至少输出3个分镜场景，用===分隔！绝对不能一个章节只输出1个场景！\n\n1. 不要遗漏任何章节\n2. 剧本中的每一句台词/对白都必须原样分配到分镜中，不能漏掉任何一句\n3. 每个分镜的「首帧提示词」和「尾帧提示词」要足够详细，能直接用于AI图片生成\n4. 同一章节的场景之间用===分隔，不要用其他分隔符\n\n剧本：\n{script.content}{char_context}{bg_context}"
        result = service.generate(prompt, system_prompt=STORYBOARD_SYSTEM_PROMPT, max_tokens=8192)
    except ValueError as e:
        return jsonify({'success': False, 'message': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'message': f'分镜生成失败：{str(e)}'}), 500

    Storyboard.query.filter_by(project_id=project_id).delete()
    storyboards_data = _parse_storyboards(result)
    storyboards_data = _chain_frames(storyboards_data)

    created = []
    for sb_data in storyboards_data:
        chapter_title = sb_data.get('chapter_title', '')
        chapter_number = sb_data.get('chapter_number', 1)
        if not chapter_title:
            chapter_title = f'第{chapter_number}章'

        storyboard = Storyboard(
            project_id=project_id,
            chapter_number=chapter_number,
            chapter_title=chapter_title,
            scene_number=sb_data.get('scene_number', 1),
            description=sb_data.get('description', ''),
            dialogue=sb_data.get('dialogue', ''),
            dialogue_tone=sb_data.get('dialogue_tone', ''),
            dialogue_volume=sb_data.get('dialogue_volume', ''),
            character_position=sb_data.get('character_position', ''),
            camera_movement=sb_data.get('camera_movement', ''),
            movement_speed=sb_data.get('movement_speed', ''),
            background=sb_data.get('background', ''),
            opening_frame=sb_data.get('opening_frame', ''),
            closing_frame=sb_data.get('closing_frame', ''),
            opening_frame_prompt=sb_data.get('opening_frame_prompt', ''),
            closing_frame_prompt=sb_data.get('closing_frame_prompt', ''),
            video_prompt=sb_data.get('video_prompt', ''),
            duration=float(sb_data.get('duration', 5)),
        )
        db.session.add(storyboard)
        created.append(storyboard)

    project = db.session.get(Project, project_id)
    project.status = 'storyboard'
    db.session.commit()

    _fields = ['id', 'chapter_number', 'chapter_title', 'scene_number',
               'description', 'dialogue', 'dialogue_tone', 'dialogue_volume',
               'character_position', 'camera_movement', 'movement_speed',
               'background',
               'opening_frame', 'closing_frame',
               'opening_frame_prompt', 'closing_frame_prompt',
               'opening_frame_url', 'closing_frame_url',
               'video_prompt', 'duration']
    return jsonify({
        'success': True,
        'storyboards': [{f: getattr(s, f) for f in _fields} for s in created],
    })


# ── Frame Image Generation ───────────────────────────────────────────────────

def _build_frame_prompt(storyboard, frame_type='opening'):
    """Build an enriched image generation prompt by injecting character appearance
    descriptions. frame_type is 'opening' or 'closing'."""
    raw_prompt = (storyboard.opening_frame_prompt if frame_type == 'opening'
                  else storyboard.closing_frame_prompt or '').strip()
    if not raw_prompt:
        return None

    # Collect all characters for this project
    characters = Character.query.filter_by(project_id=storyboard.project_id) \
        .order_by(Character.created_at.asc()).all()
    if not characters:
        return raw_prompt

    # Build a searchable text from this scene to detect which characters appear
    scene_text = ' '.join([
        storyboard.description or '',
        storyboard.dialogue or '',
        storyboard.character_position or '',
        raw_prompt,
    ])

    # Find characters appearing in this scene and build appearance context
    char_descriptions = []
    for c in characters:
        if c.name and c.name in scene_text:
            desc = f'{c.name}：{c.appearance}' if c.appearance else c.name
            char_descriptions.append(desc)

    if not char_descriptions:
        # If no character matched, include all characters as fallback
        for c in characters:
            desc = f'{c.name}：{c.appearance}' if c.appearance else c.name
            char_descriptions.append(desc)

    # Build the enriched prompt: character appearances first, then the scene frame description
    char_prefix = '；'.join(char_descriptions)
    enriched = f'角色外貌设定：{char_prefix}。画面内容：{raw_prompt}'

    # Also collect character reference image URLs for the video service
    # (image API doesn't support ref images, but we include URLs as text for reference)
    for c in characters:
        if c.name and c.name in scene_text:
            urls = c.all_image_urls
            if urls:
                enriched += f' （{c.name}参考图：{urls[0]}）'

    return enriched


@storyboard_bp.route('/projects/<int:project_id>/storyboard/<int:sb_id>/generate-opening-frame', methods=['POST'])
@login_required
@project_owner_required
def generate_opening_frame(project_id, sb_id):
    storyboard = Storyboard.query.filter_by(id=sb_id, project_id=project_id).first_or_404()

    # Check if previous scene's closing frame can be reused as this scene's opening frame
    prev_sb = _get_previous_storyboard(storyboard)
    if prev_sb and prev_sb.closing_frame_url and not prev_sb.closing_frame_url.startswith('/uploads/'):
        storyboard.opening_frame_url = prev_sb.closing_frame_url
        db.session.commit()
        return jsonify({'success': True, 'url': prev_sb.closing_frame_url, 'inherited': True,
                        'from_scene': prev_sb.scene_number})

    prompt = _build_frame_prompt(storyboard, 'opening')
    if not prompt:
        return jsonify({'success': False, 'message': '该分镜没有首帧提示词，请先生成分镜或编辑首帧提示词。'}), 400

    try:
        img_service = get_image_service()
        url = img_service.generate(prompt)
    except Exception as e:
        return jsonify({'success': False, 'message': f'首帧图片生成失败：{str(e)}'}), 500

    storyboard.opening_frame_url = url
    db.session.commit()
    return jsonify({'success': True, 'url': url, 'inherited': False})


@storyboard_bp.route('/projects/<int:project_id>/storyboard/<int:sb_id>/generate-closing-frame', methods=['POST'])
@login_required
@project_owner_required
def generate_closing_frame(project_id, sb_id):
    storyboard = Storyboard.query.filter_by(id=sb_id, project_id=project_id).first_or_404()

    prompt = _build_frame_prompt(storyboard, 'closing')
    if not prompt:
        return jsonify({'success': False, 'message': '该分镜没有尾帧提示词，请先生成分镜或编辑尾帧提示词。'}), 400

    try:
        img_service = get_image_service()
        url = img_service.generate(prompt)
    except Exception as e:
        return jsonify({'success': False, 'message': f'尾帧图片生成失败：{str(e)}'}), 500

    storyboard.closing_frame_url = url
    db.session.commit()

    # Auto-propagate closing frame to next scene's opening frame if not yet set
    next_sb = _get_next_storyboard(storyboard)
    propagated = False
    if next_sb and not (next_sb.opening_frame_url and not next_sb.opening_frame_url.startswith('/uploads/')):
        next_sb.opening_frame_url = url
        db.session.commit()
        propagated = True

    return jsonify({'success': True, 'url': url, 'propagated_to_next': propagated})


# ── Video Generation ─────────────────────────────────────────────────────────

def _build_video_prompt(storyboard, project_id):
    """Build video generation prompt with frame references from storyboard."""
    video_prompt = (storyboard.video_prompt or '').strip()
    if not video_prompt:
        return None

    # Collect reference images: opening frame, closing frame, character images, background images
    MAX_REF_IMAGES = 4
    ref_images = []

    # Priority 1: Opening frame image
    if storyboard.opening_frame_url and not storyboard.opening_frame_url.startswith('/uploads/'):
        ref_images.append(storyboard.opening_frame_url)

    # Priority 2: Closing frame image
    if storyboard.closing_frame_url and not storyboard.closing_frame_url.startswith('/uploads/'):
        if len(ref_images) < MAX_REF_IMAGES:
            ref_images.append(storyboard.closing_frame_url)

    # Priority 3: Background image matching this scene
    scene_text = ' '.join([
        storyboard.description or '',
        storyboard.video_prompt or '',
        storyboard.dialogue or '',
        storyboard.character_position or '',
    ])
    bg_field = (storyboard.background or '').strip()
    backgrounds = Background.query.filter_by(project_id=project_id).all()
    for bg in backgrounds:
        if len(ref_images) >= MAX_REF_IMAGES:
            break
        url = (bg.image_url or '').strip()
        if not url or url.startswith('/uploads/'):
            continue
        if bg_field and (bg.name in bg_field or bg_field in bg.name):
            ref_images.append(url)

    # Priority 4: Character images appearing in this scene
    characters = Character.query.filter_by(project_id=project_id).all()
    for c in characters:
        if len(ref_images) >= MAX_REF_IMAGES:
            break
        if c.name and c.name in scene_text:
            urls = c.all_image_urls
            if urls:
                ref_images.append(urls[0])

    # Priority 5: Fallback to first character
    if len(ref_images) == 0 and characters:
        for c in characters:
            urls = c.all_image_urls
            if urls:
                ref_images.append(urls[0])
                break

    return {
        'prompt': video_prompt,
        'ref_images': ref_images,
    }


@storyboard_bp.route('/projects/<int:project_id>/storyboard/<int:sb_id>/prompt-preview')
@login_required
@project_owner_required
def prompt_preview(project_id, sb_id):
    storyboard = Storyboard.query.filter_by(id=sb_id, project_id=project_id).first_or_404()
    prompt_info = _build_video_prompt(storyboard, project_id)
    if not prompt_info:
        return jsonify({'success': False, 'message': '该分镜没有视频提示词。'}), 400

    characters = Character.query.filter_by(project_id=project_id).all()
    char_names = [c.name for c in characters]

    return jsonify({
        'success': True,
        'prompt': prompt_info['prompt'],
        'ref_images': prompt_info['ref_images'],
        'has_opening_frame': bool(storyboard.opening_frame_url and not storyboard.opening_frame_url.startswith('/uploads/')),
        'has_closing_frame': bool(storyboard.closing_frame_url and not storyboard.closing_frame_url.startswith('/uploads/')),
        'characters': char_names,
        'scene_number': storyboard.scene_number,
        'duration': storyboard.duration,
    })


@storyboard_bp.route('/projects/<int:project_id>/storyboard/<int:sb_id>/generate-video', methods=['POST'])
@login_required
@project_owner_required
def generate_video(project_id, sb_id):
    storyboard = Storyboard.query.filter_by(id=sb_id, project_id=project_id).first_or_404()

    # Check version limit
    existing_count = Video.query.filter_by(project_id=project_id, storyboard_id=sb_id).count()
    if existing_count >= 3:
        return jsonify({'success': False, 'message': '每个场景最多生成3个视频版本，请先清除旧版本。'}), 400

    prompt_info = _build_video_prompt(storyboard, project_id)
    if not prompt_info:
        return jsonify({'success': False, 'message': '该分镜没有视频提示词。'}), 400

    data = request.get_json() or {}
    extra_refs = data.get('extra_ref_images', [])
    if extra_refs:
        refs = prompt_info['ref_images']
        for url in extra_refs:
            if url and url not in refs and len(refs) < 4:
                refs.append(url)
        prompt_info['ref_images'] = refs

    try:
        video_service = get_video_service()
        extra = {'duration': storyboard.duration}
        if prompt_info['ref_images']:
            extra['ref_images'] = prompt_info['ref_images']
        task_id = video_service.generate(prompt_info['prompt'], **extra)
    except Exception as e:
        return jsonify({'success': False, 'message': f'视频生成请求失败：{str(e)}'}), 500

    video = Video(
        project_id=project_id,
        storyboard_id=sb_id,
        prompt=prompt_info['prompt'],
        status='processing',
    )
    video.video_url = task_id
    db.session.add(video)
    db.session.commit()

    return jsonify({
        'success': True,
        'video': {'id': video.id, 'storyboard_id': sb_id,
                  'scene_number': storyboard.scene_number,
                  'status': video.status, 'task_id': task_id},
    })


@storyboard_bp.route('/projects/<int:project_id>/storyboard/<int:sb_id>/video-status')
@login_required
@project_owner_required
def video_status(project_id, sb_id):
    """Get status for all videos of a storyboard scene."""
    videos = Video.query.filter_by(project_id=project_id, storyboard_id=sb_id) \
        .order_by(Video.created_at.desc()).all()

    results = []
    for v in videos:
        if v.status == 'processing' and v.video_url and v.video_url.startswith('task_'):
            try:
                video_service = get_video_service()
                result = video_service.check_status(v.video_url)
                new_status = result.get('status', v.status)
                if new_status == 'completed':
                    v.status = 'completed'
                    v.video_url = result.get('video_url', v.video_url)
                    db.session.commit()
                elif new_status == 'failed':
                    v.status = 'failed'
                    db.session.commit()
            except Exception:
                pass
        results.append({
            'id': v.id,
            'status': v.status,
            'video_url': v.video_url if v.status == 'completed' else '',
        })

    return jsonify({'success': True, 'videos': results})


# ── Chained Generation ───────────────────────────────────────────────────────

@storyboard_bp.route('/projects/<int:project_id>/storyboard/generate-chained', methods=['POST'])
@login_required
@project_owner_required
def generate_chained(project_id):
    """Generate videos for all scenes in order, chaining closing frame of scene N
    as extra reference for scene N+1."""
    data = request.get_json() or {}
    chapter_number = data.get('chapter_number')
    storyboard_ids = data.get('storyboard_ids', [])

    if storyboard_ids:
        storyboards = Storyboard.query.filter(
            Storyboard.id.in_(storyboard_ids),
            Storyboard.project_id == project_id
        ).order_by(Storyboard.chapter_number.asc(), Storyboard.scene_number.asc()).all()
    elif chapter_number is not None:
        storyboards = Storyboard.query.filter_by(
            project_id=project_id, chapter_number=chapter_number
        ).order_by(Storyboard.scene_number.asc()).all()
    else:
        storyboards = Storyboard.query.filter_by(project_id=project_id) \
            .order_by(Storyboard.chapter_number.asc(), Storyboard.scene_number.asc()).all()

    if len(storyboards) < 1:
        return jsonify({'success': False, 'message': '没有可生成的分镜。'}), 400

    video_service = get_video_service()
    results = []
    prev_closing_url = None

    for sb in storyboards:
        # Check version limit
        existing_count = Video.query.filter_by(project_id=project_id, storyboard_id=sb.id).count()
        if existing_count >= 3:
            results.append({
                'storyboard_id': sb.id,
                'scene_number': sb.scene_number,
                'skipped': True,
                'reason': '已达版本上限(3个)',
            })
            prev_closing_url = sb.closing_frame_url if sb.closing_frame_url and not sb.closing_frame_url.startswith('/uploads/') else prev_closing_url
            continue

        prompt_info = _build_video_prompt(sb, project_id)
        if not prompt_info:
            results.append({
                'storyboard_id': sb.id,
                'scene_number': sb.scene_number,
                'skipped': True,
                'reason': '无视频提示词',
            })
            prev_closing_url = sb.closing_frame_url if sb.closing_frame_url and not sb.closing_frame_url.startswith('/uploads/') else prev_closing_url
            continue

        # Chain: add previous scene's closing frame as extra reference
        # Also auto-propagate: if next scene doesn't have opening_frame_url, use this scene's closing
        if prev_closing_url:
            refs = prompt_info['ref_images']
            if prev_closing_url not in refs:
                if len(refs) >= 4:
                    refs = refs[:3]
                prompt_info['ref_images'] = [prev_closing_url] + refs
            # Auto-set this scene's opening_frame_url from previous closing
            if not sb.opening_frame_url or sb.opening_frame_url.startswith('/uploads/'):
                sb.opening_frame_url = prev_closing_url

        try:
            extra = {'duration': sb.duration}
            if prompt_info['ref_images']:
                extra['ref_images'] = prompt_info['ref_images']
            task_id = video_service.generate(prompt_info['prompt'], **extra)
        except Exception as e:
            results.append({
                'storyboard_id': sb.id,
                'scene_number': sb.scene_number,
                'error': str(e),
            })
            prev_closing_url = sb.closing_frame_url if sb.closing_frame_url and not sb.closing_frame_url.startswith('/uploads/') else prev_closing_url
            continue

        video = Video(
            project_id=project_id,
            storyboard_id=sb.id,
            prompt=prompt_info['prompt'],
            status='processing',
        )
        video.video_url = task_id
        db.session.add(video)
        db.session.commit()

        results.append({
            'storyboard_id': sb.id,
            'scene_number': sb.scene_number,
            'video_id': video.id,
            'task_id': task_id,
            'linked': bool(prev_closing_url),
        })

        # Use this scene's closing frame as chain for next scene
        if sb.closing_frame_url and not sb.closing_frame_url.startswith('/uploads/'):
            prev_closing_url = sb.closing_frame_url

    project = db.session.get(Project, project_id)
    project.status = 'video'
    db.session.commit()

    return jsonify({'success': True, 'results': results})


# ── Video Merging ────────────────────────────────────────────────────────────

@storyboard_bp.route('/projects/<int:project_id>/storyboard/merge', methods=['POST'])
@login_required
@project_owner_required
def merge_videos(project_id):
    project = db.session.get(Project, project_id)
    data = request.get_json() or {}
    chapter_number = data.get('chapter_number')

    query = Storyboard.query.filter_by(project_id=project_id)
    if chapter_number is not None:
        query = query.filter_by(chapter_number=chapter_number)
    storyboards = query.order_by(Storyboard.chapter_number.asc(), Storyboard.scene_number.asc()).all()

    video_urls = []
    for sb in storyboards:
        completed = Video.query.filter_by(
            project_id=project_id, storyboard_id=sb.id, status='completed'
        ).order_by(Video.created_at.desc()).first()
        if completed and completed.video_url and not completed.video_url.startswith('task_'):
            video_urls.append((sb.chapter_number, sb.scene_number, completed.video_url))

    if len(video_urls) < 2:
        return jsonify({'success': False, 'message': '至少需要2个已完成的视频才能合并。'}), 400

    merged_dir = os.path.join(current_app.config['UPLOAD_FOLDER'], 'merged')
    os.makedirs(merged_dir, exist_ok=True)

    tmp_dir = tempfile.mkdtemp(prefix='video_merge_')
    concat_file = os.path.join(tmp_dir, 'filelist.txt')
    downloaded = []

    try:
        for i, (ch_num, scene_num, url) in enumerate(video_urls):
            local_path = os.path.join(tmp_dir, f'v{i}_ch{ch_num}s{scene_num}.mp4')
            r = http_requests.get(url, timeout=120, stream=True)
            r.raise_for_status()
            with open(local_path, 'wb') as f:
                for chunk in r.iter_content(chunk_size=8192):
                    f.write(chunk)
            downloaded.append(local_path)

        with open(concat_file, 'w', encoding='utf-8') as f:
            for path in downloaded:
                f.write(f"file '{path.replace(os.sep, '/')}'\n")

        prefix = f'ch{chapter_number}_' if chapter_number is not None else ''
        merged_filename = f'{prefix}merged_{project_id}_{uuid.uuid4().hex[:8]}.mp4'
        merged_path = os.path.join(merged_dir, merged_filename)

        result = subprocess.run([
            'ffmpeg', '-y',
            '-f', 'concat', '-safe', '0', '-i', concat_file,
            '-c:v', 'libx264', '-preset', 'fast', '-crf', '23',
            '-c:a', 'aac', '-b:a', '128k',
            '-movflags', '+faststart',
            merged_path,
        ], capture_output=True, text=True, timeout=300)

        if result.returncode != 0:
            return jsonify({
                'success': False,
                'message': f'视频合并失败：{result.stderr[-300:]}',
            }), 500

        merged_video_url = f'/uploads/merged/{merged_filename}'

        if chapter_number is None:
            project.merged_video_url = merged_video_url
            db.session.commit()

        return jsonify({
            'success': True,
            'merged_video_url': merged_video_url,
            'scene_count': len(video_urls),
            'chapter_number': chapter_number,
        })

    except Exception as e:
        return jsonify({'success': False, 'message': f'视频合并失败：{str(e)}'}), 500

    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# ── Static File Serving ──────────────────────────────────────────────────────

@storyboard_bp.route('/uploads/merged/<path:filename>')
@login_required
def serve_merged_video(filename):
    merged_dir = os.path.join(current_app.config['UPLOAD_FOLDER'], 'merged')
    return send_from_directory(merged_dir, filename)


# ── Update / Delete ──────────────────────────────────────────────────────────

@storyboard_bp.route('/projects/<int:project_id>/storyboard/<int:sb_id>/update', methods=['POST'])
@login_required
@project_owner_required
def update_storyboard(project_id, sb_id):
    storyboard = Storyboard.query.filter_by(id=sb_id, project_id=project_id).first_or_404()
    data = request.get_json()

    str_fields = ['chapter_title', 'description', 'dialogue', 'dialogue_tone',
                  'dialogue_volume', 'character_position', 'camera_movement',
                  'movement_speed', 'background',
                  'opening_frame', 'closing_frame',
                  'opening_frame_prompt', 'closing_frame_prompt',
                  'video_prompt', 'transition']
    for field in str_fields:
        if field in data:
            setattr(storyboard, field, data[field])
    if 'chapter_number' in data:
        storyboard.chapter_number = int(data['chapter_number'])
    if 'scene_number' in data:
        storyboard.scene_number = int(data['scene_number'])
    if 'duration' in data:
        storyboard.duration = float(data['duration'])

    db.session.commit()
    return jsonify({'success': True, 'message': '分镜已更新。'})


@storyboard_bp.route('/projects/<int:project_id>/storyboard/<int:sb_id>/delete', methods=['POST'])
@login_required
@project_owner_required
def delete_storyboard(project_id, sb_id):
    storyboard = Storyboard.query.filter_by(id=sb_id, project_id=project_id).first_or_404()
    db.session.delete(storyboard)
    db.session.commit()
    return jsonify({'success': True, 'message': f'场景 {storyboard.scene_number} 已删除。'})


# ── Video Delete ─────────────────────────────────────────────────────────────

@storyboard_bp.route('/projects/<int:project_id>/storyboard/video/<int:video_id>/delete', methods=['POST'])
@login_required
@project_owner_required
def delete_video(project_id, video_id):
    video = Video.query.filter_by(id=video_id, project_id=project_id).first_or_404()
    db.session.delete(video)
    db.session.commit()
    return jsonify({'success': True, 'message': '视频已删除。'})


# ── Parsing Helpers ──────────────────────────────────────────────────────────

def _get_previous_storyboard(storyboard):
    """Get the storyboard scene immediately before this one in sequence order."""
    all_sb = Storyboard.query.filter_by(project_id=storyboard.project_id) \
        .order_by(Storyboard.chapter_number.asc(), Storyboard.scene_number.asc()).all()
    for i, sb in enumerate(all_sb):
        if sb.id == storyboard.id and i > 0:
            return all_sb[i - 1]
    return None

def _get_next_storyboard(storyboard):
    """Get the storyboard scene immediately after this one in sequence order."""
    all_sb = Storyboard.query.filter_by(project_id=storyboard.project_id) \
        .order_by(Storyboard.chapter_number.asc(), Storyboard.scene_number.asc()).all()
    for i, sb in enumerate(all_sb):
        if sb.id == storyboard.id and i < len(all_sb) - 1:
            return all_sb[i + 1]
    return None

def _parse_storyboards(text: str) -> list:
    import re
    storyboards = []
    blocks = text.split('===')
    current_chapter_title = ''
    current_chapter_number = 1

    for i, block in enumerate(blocks):
        block = block.strip()
        if not block:
            continue
        sb_data = {}
        for line in block.split('\n'):
            line = line.strip()
            for key, field in [
                ('章节：', 'chapter_title'), ('章节:', 'chapter_title'),
                ('场景编号：', 'scene_number'), ('场景编号:', 'scene_number'),
                ('场景描述：', 'description'), ('场景描述:', 'description'),
                ('人物位置：', 'character_position'), ('人物位置:', 'character_position'),
                ('对白语调：', 'dialogue_tone'), ('对白语调:', 'dialogue_tone'),
                ('对白音量：', 'dialogue_volume'), ('对白音量:', 'dialogue_volume'),
                ('对白：', 'dialogue'), ('对白:', 'dialogue'),
                ('运镜方式：', 'camera_movement'), ('运镜方式:', 'camera_movement'),
                ('运镜速度：', 'movement_speed'), ('运镜速度:', 'movement_speed'),
                ('背景：', 'background'), ('背景:', 'background'),
                ('入点/首帧：', 'opening_frame'), ('入点/首帧:', 'opening_frame'),
                ('出点/尾帧：', 'closing_frame'), ('出点/尾帧:', 'closing_frame'),
                ('首帧提示词：', 'opening_frame_prompt'), ('首帧提示词:', 'opening_frame_prompt'),
                ('尾帧提示词：', 'closing_frame_prompt'), ('尾帧提示词:', 'closing_frame_prompt'),
                ('转场方式：', 'transition'), ('转场方式:', 'transition'),
                ('视频提示词：', 'video_prompt'), ('视频提示词:', 'video_prompt'),
                ('时长：', 'duration'), ('时长:', 'duration'),
            ]:
                if key in line:
                    value = line.split(key, 1)[-1].strip()
                    sb_data[field] = value
                    break

        if sb_data.get('description') or sb_data.get('video_prompt'):
            if 'duration' in sb_data:
                sb_data['duration'] = _extract_number(sb_data['duration'])
            if 'chapter_title' in sb_data:
                current_chapter_title = sb_data['chapter_title']
                m = re.search(r'第([一二三四五六七八九十\d]+)章', current_chapter_title)
                if m:
                    num_str = m.group(1)
                    try:
                        current_chapter_number = int(num_str)
                    except ValueError:
                        current_chapter_number = _cn_num_to_int(num_str)
                else:
                    m = re.search(r'Chapter\s+(\d+)', current_chapter_title, re.IGNORECASE)
                    if m:
                        current_chapter_number = int(m.group(1))
                    else:
                        current_chapter_number += 1
            else:
                sb_data['chapter_title'] = current_chapter_title
            sb_data['chapter_number'] = current_chapter_number

            if 'scene_number' not in sb_data:
                sb_data['scene_number'] = i + 1
            else:
                try:
                    sb_data['scene_number'] = int(sb_data['scene_number'])
                except ValueError:
                    sb_data['scene_number'] = i + 1
            storyboards.append(sb_data)

    return storyboards


def _chain_frames(storyboards_data):
    """Chain frames: scene N+1 opening frame inherits from scene N closing frame."""
    if not storyboards_data:
        return storyboards_data

    sorted_data = sorted(storyboards_data,
                         key=lambda s: (s.get('chapter_number', 1), s.get('scene_number', 1)))

    for i, sb in enumerate(sorted_data):
        if i == 0:
            sb['opening_frame'] = '无（本镜头为第一镜，无前一镜头承接）'
        else:
            prev_closing = sorted_data[i - 1].get('closing_frame', '').strip()
            if prev_closing:
                sb['opening_frame'] = f'承接上一镜头尾帧：{prev_closing}'

    return sorted_data


def _extract_number(raw):
    import re
    m = re.search(r'[\d.]+', str(raw))
    if m:
        return float(m.group())
    return 5.0


def _cn_num_to_int(s):
    cn_map = {'一': 1, '二': 2, '三': 3, '四': 4, '五': 5,
              '六': 6, '七': 7, '八': 8, '九': 9, '十': 10}
    if len(s) == 1:
        return cn_map.get(s, 1)
    if s == '十':
        return 10
    if s.startswith('十'):
        return 10 + cn_map.get(s[1], 0)
    if s.endswith('十'):
        return cn_map.get(s[0], 1) * 10
    parts = s.split('十')
    if len(parts) == 2:
        tens = cn_map.get(parts[0], 1) if parts[0] else 1
        ones = cn_map.get(parts[1], 0) if parts[1] else 0
        return tens * 10 + ones
    return 1
