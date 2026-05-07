from flask import render_template, request, jsonify, flash
from flask_login import login_required, current_user
from app.routes import character_bp
from app.models.project import Project, Character, CharacterImage, Script, Background
from app.services.deepseek import get_deepseek_service
from app.services.image_gen import get_image_service
from app.utils.decorators import project_owner_required
from app import db


CHARACTER_SYSTEM_PROMPT = """你是一位专业的角色设计师。根据剧本内容，设计角色。你需要为每个角色生成一套多视角设定图。

【重要】角色外观一致性：你必须先设定角色的完整外貌，然后所有视角都基于这个统一设定。不同视角只是拍摄角度不同，必须是同一个人！

为每个主要角色按以下格式输出：

名称：角色名
性格：性格描述（50字以内）
角色外观设定：detailed english description of the character's complete appearance, including hairstyle, hair color, eye color, facial features, body type, clothing style, colors, accessories, distinctive marks. This will be used as the base for all views. MUST be anime/manga/comic illustration style. Use keywords like: anime style, manga illustration, character design, consistent character, same character.

【以下每个视角的描述只需补充镜头角度和姿态，不要重新描述外貌！】
上半身图补充：bust shot, upper body portrait, from waist up, looking at viewer
全身图正视图补充：full body front view, standing straight, facing camera, full body shot
俯视图补充：top-down view, overhead perspective, looking down at the character
左视图补充：left side profile, viewed from the left, side profile
右视图补充：right side profile, viewed from the right, side profile
后视图补充：back view, rear view, seen from behind

请严格用如下格式输出（每个角色之间用---分隔）：
名称：xxx
性格：xxx
角色外观设定：english base character design description
上半身图补充：english camera angle description only
全身图正视图补充：english camera angle description only
俯视图补充：english camera angle description only
左视图补充：english camera angle description only
右视图补充：english camera angle description only
后视图补充：english camera angle description only
"""


VIEW_TYPES = [
    ('upper_body', '上半身图', '上半身图补充'),
    ('full_body_front', '全身图-正视图', '全身图正视图补充'),
    ('top_down', '俯视图', '俯视图补充'),
    ('left_side', '左视图', '左视图补充'),
    ('right_side', '右视图', '右视图补充'),
    ('back', '后视图', '后视图补充'),
]
VIEW_TYPE_LABELS = {k: v for k, v, _ in VIEW_TYPES}
VIEW_TYPE_KEYS = {v: k for k, v, _ in VIEW_TYPES}
VIEW_SUPPLEMENT_KEYS = {k: key for key, _, k in VIEW_TYPES}  # supplement field name -> view_key


@character_bp.route('/projects/<int:project_id>/characters')
@login_required
@project_owner_required
def view_characters(project_id):
    project = db.session.get(Project, project_id)
    characters = Character.query.filter_by(project_id=project_id) \
        .order_by(Character.created_at.asc()).all()
    backgrounds = Background.query.filter_by(project_id=project_id) \
        .order_by(Background.created_at.asc()).all()
    return render_template('character/detail.html', project=project,
                           characters=characters, backgrounds=backgrounds,
                           active_step='character',
                           VIEW_TYPE_LABELS=VIEW_TYPE_LABELS)


@character_bp.route('/projects/<int:project_id>/characters/generate', methods=['POST'])
@login_required
@project_owner_required
def generate_characters(project_id):
    project = db.session.get(Project, project_id)
    script = Script.query.filter_by(project_id=project_id).first()
    if not script or not script.content.strip():
        return jsonify({'success': False, 'message': '请先生成或编写剧本。'}), 400
    script_content = script.content

    try:
        text_service = get_deepseek_service()
        result = text_service.generate(script_content, system_prompt=CHARACTER_SYSTEM_PROMPT)
    except ValueError as e:
        return jsonify({'success': False, 'message': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'message': f'角色生成失败：{str(e)}'}), 500

    characters_data = _parse_characters(result)
    image_service = get_image_service()

    # Delete existing characters for this project (with cascade to CharacterImage)
    for old_char in Character.query.filter_by(project_id=project_id).all():
        db.session.delete(old_char)
    db.session.flush()

    created = []

    for char_data in characters_data:
        base_design = char_data.get('base_design', '')
        view_prompts = char_data.get('view_prompts', {})
        view_supplements = char_data.get('view_supplements', {})

        # Determine main appearance from base_design or fallback
        main_appearance = base_design or char_data.get('appearance', '')
        if not main_appearance and view_prompts:
            main_appearance = view_prompts.get('full_body_front', '') or \
                              next(iter(view_prompts.values()), '')

        character = Character(
            project_id=project_id,
            name=char_data.get('name', 'Unknown'),
            description=char_data.get('personality', ''),
            appearance=main_appearance,
            image_prompt=main_appearance,
            image_url='',
        )
        db.session.add(character)
        db.session.flush()

        first_url = ''
        for view_key, view_label, supp_field in VIEW_TYPES:
            # Build prompt: base_design + view supplement
            if base_design and view_key in view_supplements:
                prompt = f'{base_design}, {view_supplements[view_key]}'
            elif view_key in view_prompts:
                prompt = view_prompts[view_key]
            else:
                continue

            styled = _stylize_prompt(prompt)
            url = ''
            try:
                url = image_service.generate(styled)
                if url and url.startswith('/uploads/'):
                    url = ''
            except Exception:
                pass

            char_img = CharacterImage(
                character_id=character.id,
                view_type=view_key,
                image_url=url,
                image_prompt=styled,
            )
            db.session.add(char_img)
            if not first_url and url:
                first_url = url

        character.image_url = first_url
        created.append(character)

    project.status = 'character'
    db.session.commit()

    return jsonify({
        'success': True,
        'characters': [{
            'id': c.id,
            'name': c.name,
            'description': c.description,
            'appearance': c.appearance,
            'image_url': c.image_url,
            'images': [{
                'id': img.id,
                'view_type': img.view_type,
                'image_url': img.image_url,
            } for img in c.images.all()],
        } for c in created],
    })


@character_bp.route('/projects/<int:project_id>/characters/create', methods=['POST'])
@login_required
@project_owner_required
def create_character(project_id):
    data = request.get_json()
    name = (data.get('name', '') or '').strip()
    image_url = (data.get('image_url', '') or '').strip()
    prompt = (data.get('prompt', '') or '').strip()

    if not name:
        return jsonify({'success': False, 'message': '请填写角色名称。'}), 400

    if not image_url and not prompt:
        return jsonify({'success': False, 'message': '请填写图片URL或提示词。'}), 400

    if prompt and not image_url:
        try:
            image_service = get_image_service()
            styled_prompt = _stylize_prompt(prompt)
            image_url = image_service.generate(styled_prompt)
        except Exception as e:
            return jsonify({'success': False, 'message': f'图像生成失败：{str(e)}'}), 500

    character = Character(
        project_id=project_id,
        name=name,
        description=data.get('description', ''),
        appearance=prompt,
        image_url=image_url,
        image_prompt=prompt,
    )
    db.session.add(character)
    db.session.flush()

    # Create a CharacterImage row too
    char_img = CharacterImage(
        character_id=character.id,
        view_type='full_body_front',
        image_url=image_url,
        image_prompt=prompt,
    )
    db.session.add(char_img)

    project = db.session.get(Project, project_id)
    if project.status == 'script':
        project.status = 'character'
    db.session.commit()

    return jsonify({
        'success': True,
        'character': {
            'id': character.id,
            'name': character.name,
            'description': character.description,
            'appearance': character.appearance,
            'image_url': character.image_url,
            'images': [{
                'id': char_img.id,
                'view_type': char_img.view_type,
                'image_url': char_img.image_url,
            }],
        },
    })


@character_bp.route('/projects/<int:project_id>/characters/<int:char_id>/update', methods=['POST'])
@login_required
@project_owner_required
def update_character(project_id, char_id):
    character = Character.query.filter_by(id=char_id, project_id=project_id).first_or_404()
    data = request.get_json()

    if 'name' in data:
        character.name = data['name']
    if 'description' in data:
        character.description = data['description']
    if 'appearance' in data:
        character.appearance = data['appearance']
    if 'image_url' in data:
        character.image_url = data['image_url']

    db.session.commit()
    return jsonify({'success': True, 'message': '角色信息已更新。'})


@character_bp.route('/projects/<int:project_id>/characters/<int:char_id>/delete', methods=['POST'])
@login_required
@project_owner_required
def delete_character(project_id, char_id):
    character = Character.query.filter_by(id=char_id, project_id=project_id).first_or_404()
    db.session.delete(character)
    db.session.commit()
    return jsonify({'success': True, 'message': f'角色 "{character.name}" 已删除。'})


@character_bp.route('/projects/<int:project_id>/characters/<int:char_id>/regenerate-image', methods=['POST'])
@login_required
@project_owner_required
def regenerate_image(project_id, char_id):
    character = Character.query.filter_by(id=char_id, project_id=project_id).first_or_404()
    data = request.get_json() or {}
    view_type = data.get('view_type', '')

    if view_type and view_type in VIEW_TYPE_LABELS:
        # Regenerate a specific view
        char_img = CharacterImage.query.filter_by(
            character_id=char_id, view_type=view_type).first()
        if not char_img:
            char_img = CharacterImage(
                character_id=char_id,
                view_type=view_type,
            )
            db.session.add(char_img)

        prompt = (data.get('prompt', '') or '').strip() or char_img.image_prompt
        if not prompt:
            return jsonify({'success': False, 'message': f'请先为{VIEW_TYPE_LABELS[view_type]}提供提示词。'}), 400

        styled = _stylize_prompt(prompt)
        try:
            image_service = get_image_service()
            url = image_service.generate(styled)
            if url and not url.startswith('/uploads/'):
                char_img.image_url = url
                char_img.image_prompt = styled
                if not character.image_url:
                    character.image_url = url
                db.session.commit()
                return jsonify({
                    'success': True,
                    'image_url': url,
                    'view_type': view_type,
                    'img_id': char_img.id,
                })
            return jsonify({'success': False, 'message': '图片生成返回了无效链接。'}), 500
        except Exception as e:
            return jsonify({'success': False, 'message': f'图像生成失败：{str(e)}'}), 500

    # Legacy mode: regenerate using character.appearance
    prompt = data.get('appearance', character.appearance)
    if not prompt.strip():
        return jsonify({'success': False, 'message': '请提供外貌描述。'}), 400

    try:
        image_service = get_image_service()
        styled_prompt = _stylize_prompt(prompt)
        image_urls = []
        for _ in range(2):
            try:
                url = image_service.generate(styled_prompt)
                if url and not url.startswith('/uploads/'):
                    image_urls.append(url)
            except Exception:
                pass
        image_url = ','.join(image_urls) if image_urls else ''
        character.image_url = image_url
        character.image_prompt = styled_prompt
        db.session.commit()
        return jsonify({'success': True, 'image_url': image_url})
    except Exception as e:
        return jsonify({'success': False, 'message': f'图像生成失败：{str(e)}'}), 500


BG_SYSTEM_PROMPT = """你是一位专业的场景设计师。根据剧本内容，识别出故事中所有重要的场景/背景地点。

为每个场景输出：
1. 场景名称（中文，简洁）
2. 场景描述（中文，50字以内，描述环境、氛围、时间）
3. 场景提示词（用于AI图像生成的英文prompt，必须是动画/二次元/游戏原画风格，背景/场景图，使用 background art, scene illustration, anime background, environment design 等关键词）
4. 第二角度提示词（同一场景的不同角度/构图/光影的英文prompt，与第一个提示词有明显区别，如不同时间、不同视角、不同焦距等）
5. 第三角度提示词（同一场景的第三个不同角度/变体的英文prompt）

请用如下格式输出（每个场景之间用---分隔）：
名称：场景名
描述：场景描述
提示词：detailed english prompt (wide establishing shot, full scene view)
第二角度：detailed english prompt (different angle, close-up or alternate lighting)
第三角度：detailed english prompt (another variation, different time of day or perspective)
"""


@character_bp.route('/projects/<int:project_id>/backgrounds/generate', methods=['POST'])
@login_required
@project_owner_required
def generate_backgrounds(project_id):
    script = Script.query.filter_by(project_id=project_id).first()
    if not script or not script.content.strip():
        return jsonify({'success': False, 'message': '请先生成或编写剧本。'}), 400

    try:
        text_service = get_deepseek_service()
        result = text_service.generate(script.content, system_prompt=BG_SYSTEM_PROMPT)
    except ValueError as e:
        return jsonify({'success': False, 'message': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'message': f'场景生成失败：{str(e)}'}), 500

    bgs_data = _parse_backgrounds(result)
    image_service = get_image_service()

    # Delete existing backgrounds for this project
    Background.query.filter_by(project_id=project_id).delete()
    created = []

    for bg_data in bgs_data:
        prompts = bg_data.get('prompts', [])
        if not prompts and bg_data.get('prompt'):
            prompts = [bg_data['prompt']]

        image_urls = []
        for p in prompts:
            if not p or not p.strip():
                continue
            p = _stylize_prompt(p)
            try:
                url = image_service.generate(p)
                if url and not url.startswith('/uploads/'):
                    image_urls.append(url)
            except Exception:
                pass
        image_url = ','.join(image_urls) if image_urls else ''

        bg = Background(
            project_id=project_id,
            name=bg_data.get('name', 'Unknown'),
            description=bg_data.get('description', ''),
            image_prompt=prompts[0] if prompts else '',
            image_url=image_url,
        )
        db.session.add(bg)
        created.append(bg)

    db.session.commit()

    return jsonify({
        'success': True,
        'backgrounds': [{
            'id': b.id,
            'name': b.name,
            'description': b.description,
            'image_prompt': b.image_prompt,
            'image_url': b.image_url,
        } for b in created],
    })


@character_bp.route('/projects/<int:project_id>/backgrounds/create', methods=['POST'])
@login_required
@project_owner_required
def create_background(project_id):
    data = request.get_json()
    name = (data.get('name', '') or '').strip()
    prompt = (data.get('image_prompt', '') or '').strip()

    if not name:
        return jsonify({'success': False, 'message': '请填写场景名称。'}), 400
    if not prompt:
        return jsonify({'success': False, 'message': '请填写场景提示词。'}), 400

    image_url = ''
    try:
        image_service = get_image_service()
        styled_prompt = _stylize_prompt(prompt)
        image_urls = []
        for _ in range(2):
            try:
                url = image_service.generate(styled_prompt)
                if url and not url.startswith('/uploads/'):
                    image_urls.append(url)
            except Exception:
                pass
        image_url = ','.join(image_urls) if image_urls else ''
    except Exception:
        pass

    bg = Background(
        project_id=project_id,
        name=name,
        description=data.get('description', ''),
        image_prompt=prompt,
        image_url=image_url,
    )
    db.session.add(bg)
    db.session.commit()

    return jsonify({
        'success': True,
        'background': {
            'id': bg.id,
            'name': bg.name,
            'description': bg.description,
            'image_prompt': bg.image_prompt,
            'image_url': bg.image_url,
        },
    })


@character_bp.route('/projects/<int:project_id>/backgrounds/<int:bg_id>/update', methods=['POST'])
@login_required
@project_owner_required
def update_background(project_id, bg_id):
    bg = Background.query.filter_by(id=bg_id, project_id=project_id).first_or_404()
    data = request.get_json()

    for field in ['name', 'description', 'image_prompt', 'image_url']:
        if field in data:
            setattr(bg, field, data[field])

    db.session.commit()
    return jsonify({'success': True, 'message': '场景信息已更新。'})


@character_bp.route('/projects/<int:project_id>/backgrounds/<int:bg_id>/delete', methods=['POST'])
@login_required
@project_owner_required
def delete_background(project_id, bg_id):
    bg = Background.query.filter_by(id=bg_id, project_id=project_id).first_or_404()
    db.session.delete(bg)
    db.session.commit()
    return jsonify({'success': True, 'message': f'场景 "{bg.name}" 已删除。'})


@character_bp.route('/projects/<int:project_id>/backgrounds/<int:bg_id>/regenerate-image', methods=['POST'])
@login_required
@project_owner_required
def regenerate_bg_image(project_id, bg_id):
    bg = Background.query.filter_by(id=bg_id, project_id=project_id).first_or_404()
    data = request.get_json() or {}
    prompt = (data.get('image_prompt', '') or '').strip() or bg.image_prompt

    if not prompt.strip():
        return jsonify({'success': False, 'message': '请提供场景提示词。'}), 400

    try:
        image_service = get_image_service()
        styled_prompt = _stylize_prompt(prompt)
        image_urls = []
        for _ in range(2):
            try:
                url = image_service.generate(styled_prompt)
                if url and not url.startswith('/uploads/'):
                    image_urls.append(url)
            except Exception:
                pass
        image_url = ','.join(image_urls) if image_urls else ''
        if image_url:
            bg.image_url = image_url
            bg.image_prompt = styled_prompt
            db.session.commit()
            return jsonify({'success': True, 'image_url': image_url})
        return jsonify({'success': False, 'message': '图片生成返回了无效链接。'}), 500
    except Exception as e:
        return jsonify({'success': False, 'message': f'图片生成失败：{str(e)}'}), 500


_STYLE_SUFFIX = ', anime style, cartoon illustration, game character art, non-photorealistic, 2D stylized design'


def _stylize_prompt(prompt):
    """Append style keywords to prevent photorealistic output that triggers content moderation."""
    prompt = prompt.strip()
    if not any(kw in prompt.lower() for kw in ('anime', 'cartoon', 'illustration', 'stylized', '2d', 'non-photorealistic')):
        prompt = prompt + _STYLE_SUFFIX
    return prompt


def _parse_backgrounds(text: str) -> list:
    backgrounds = []
    blocks = text.split('---')
    for block in blocks:
        block = block.strip()
        if not block:
            continue
        bg_data = {'prompts': []}
        for line in block.split('\n'):
            line = line.strip()
            if line.startswith('名称：') or line.startswith('名称:'):
                bg_data['name'] = line.split('：', 1)[-1].split(':', 1)[-1].strip()
            elif line.startswith('描述：') or line.startswith('描述:'):
                bg_data['description'] = line.split('：', 1)[-1].split(':', 1)[-1].strip()
            elif line.startswith('提示词：') or line.startswith('提示词:'):
                p = line.split('：', 1)[-1].split(':', 1)[-1].strip()
                bg_data['prompt'] = p
                bg_data['prompts'].append(p)
            elif line.startswith('第二角度：') or line.startswith('第二角度:'):
                p = line.split('：', 1)[-1].split(':', 1)[-1].strip()
                bg_data['prompts'].append(p)
            elif line.startswith('第三角度：') or line.startswith('第三角度:'):
                p = line.split('：', 1)[-1].split(':', 1)[-1].strip()
                bg_data['prompts'].append(p)
        if bg_data.get('name'):
            backgrounds.append(bg_data)
    return backgrounds


def _parse_characters(text: str) -> list:
    characters = []
    blocks = text.split('---')
    for block in blocks:
        block = block.strip()
        if not block:
            continue
        char_data = {'view_prompts': {}, 'view_supplements': {}}
        for line in block.split('\n'):
            line = line.strip()
            if line.startswith('名称：') or line.startswith('名称:'):
                char_data['name'] = line.split('：', 1)[-1].split(':', 1)[-1].strip()
            elif line.startswith('性格：') or line.startswith('性格:'):
                char_data['personality'] = line.split('：', 1)[-1].split(':', 1)[-1].strip()
            elif line.startswith('角色外观设定：') or line.startswith('角色外观设定:'):
                char_data['base_design'] = line.split('：', 1)[-1].split(':', 1)[-1].strip()
            elif line.startswith('外貌：') or line.startswith('外貌:'):
                char_data['appearance'] = line.split('：', 1)[-1].split(':', 1)[-1].strip()
            else:
                # Try view supplement fields (e.g. "上半身图补充：")
                for supp_field_name, view_key in VIEW_SUPPLEMENT_KEYS.items():
                    if line.startswith(f'{supp_field_name}：') or line.startswith(f'{supp_field_name}:'):
                        val = line.split('：', 1)[-1].split(':', 1)[-1].strip()
                        char_data['view_supplements'][view_key] = val
                        break
                # Fallback: try old format view prompts
                for cn_label, key in VIEW_TYPE_KEYS.items():
                    if line.startswith(f'{cn_label}：') or line.startswith(f'{cn_label}:'):
                        prompt = line.split('：', 1)[-1].split(':', 1)[-1].strip()
                        char_data['view_prompts'][key] = prompt
                        break
        if char_data.get('name'):
            characters.append(char_data)
    return characters
