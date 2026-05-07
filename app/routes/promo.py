import os
import uuid
from flask import render_template, request, jsonify, current_app, send_from_directory
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename
from app.routes import promo_bp
from app.models.project import Project, ProductPromo, ProductImage, PromoVideo
from app.services.deepseek import get_deepseek_service
from app.services.image_gen import get_image_service
from app.services.video_gen import get_video_service
from app.utils.decorators import project_owner_required
from app import db


ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp'}

PROMO_COPY_SYSTEM_PROMPT = """你是一位专业的电商带货文案专家。根据用户提供的商品信息，撰写高质量的商品推广文案。

要求：
1. 文案必须引人注目，适合社交媒体传播
2. 突出商品的核心卖点和差异化优势
3. 包含使用场景和情感共鸣的描述
4. 语言活泼有感染力，符合目标受众的语言习惯
5. 文案控制在200-400字，适合配合产品图发布

请用如下格式输出：
带货文案：xxxx（200-400字的推广文案）
图片提示词：english product showcase image description（用于AI生成产品展示图的英文prompt，描述产品+场景+光线+构图）
"""

PROMO_SCRIPT_SYSTEM_PROMPT = """你是一位专业的带货短视频编导。根据商品信息、带货文案和产品图片，创作一个带货短视频脚本。

要求：
1. 脚本结构完整：开场吸引注意 → 产品展示 → 卖点讲解 → 使用场景 → 促销引导
2. 每个环节标注镜头描述（画面内容、运镜、时长）
3. 写出完整的口播台词（自然口語化的中文，有感染力）
4. 配合产品图的使用时机说明
5. 总时长控制在30-60秒，适合抖音/快手等短视频平台

请用如下格式输出（场景之间用===分隔）：
场景编号：1
场景描述：xxxx（该场景的画面内容和运镜）
台词：xxxx（该场景的口播台词，自然口语化）
镜头提示词：english camera prompt（用于AI视频生成的英文画面描述）
时长：8

重要：台词必须完整、有感染力、符合短视频带货风格。场景之间要有视觉上的连贯性。"""


def _allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


@promo_bp.route('/projects/<int:project_id>/promo')
@login_required
@project_owner_required
def view_promo(project_id):
    project = db.session.get(Project, project_id)
    promo = ProductPromo.query.filter_by(project_id=project_id).first()
    images = []
    videos = []
    if promo:
        images = promo.product_images.order_by(ProductImage.created_at.asc()).all()
        videos = promo.promo_videos.order_by(PromoVideo.created_at.desc()).all()
    return render_template('promo/edit.html', project=project, promo=promo,
                           images=images, videos=videos, active_step='promo')


@promo_bp.route('/projects/<int:project_id>/promo/save', methods=['POST'])
@login_required
@project_owner_required
def save_promo(project_id):
    data = request.get_json()
    promo = ProductPromo.query.filter_by(project_id=project_id).first()
    if not promo:
        promo = ProductPromo(project_id=project_id)
        db.session.add(promo)

    str_fields = ['product_name', 'product_desc', 'selling_points', 'promo_copy',
                  'promo_script', 'image_prompt', 'video_prompt', 'image_url']
    for field in str_fields:
        if field in data:
            setattr(promo, field, (data[field] or '').strip())

    project = db.session.get(Project, project_id)
    if project.status == 'draft':
        project.status = 'promo'
    db.session.commit()

    return jsonify({'success': True, 'message': '商品信息已保存。'})


@promo_bp.route('/projects/<int:project_id>/promo/generate-copy', methods=['POST'])
@login_required
@project_owner_required
def generate_copy(project_id):
    promo = ProductPromo.query.filter_by(project_id=project_id).first()
    if not promo or not promo.product_name.strip():
        return jsonify({'success': False, 'message': '请先填写商品名称和描述。'}), 400

    product_info = f"""商品名称：{promo.product_name}
商品描述：{promo.product_desc}
核心卖点：{promo.selling_points}"""

    try:
        service = get_deepseek_service()
        result = service.generate(product_info, system_prompt=PROMO_COPY_SYSTEM_PROMPT)
    except ValueError as e:
        return jsonify({'success': False, 'message': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'message': f'文案生成失败：{str(e)}'}), 500

    parsed = _parse_promo_result(result)
    promo.promo_copy = parsed.get('promo_copy', '')
    promo.image_prompt = parsed.get('image_prompt', '')
    db.session.commit()

    return jsonify({'success': True, 'promo_copy': promo.promo_copy,
                    'image_prompt': promo.image_prompt})


@promo_bp.route('/projects/<int:project_id>/promo/generate-script', methods=['POST'])
@login_required
@project_owner_required
def generate_script(project_id):
    promo = ProductPromo.query.filter_by(project_id=project_id).first()
    if not promo or not promo.product_name.strip():
        return jsonify({'success': False, 'message': '请先填写商品信息。'}), 400

    # Build context with product images
    images = promo.product_images.order_by(ProductImage.created_at.asc()).all()
    img_context = ''
    if images:
        img_context = '\n【已有产品图片】\n'
        for i, img in enumerate(images):
            img_context += f'图片{i+1}：{img.image_url}\n'

    script_input = f"""商品名称：{promo.product_name}
商品描述：{promo.product_desc}
核心卖点：{promo.selling_points}
带货文案：{promo.promo_copy}
{img_context}
请根据以上信息，创作一个完整的带货短视频脚本。"""

    try:
        service = get_deepseek_service()
        result = service.generate(script_input, system_prompt=PROMO_SCRIPT_SYSTEM_PROMPT, max_tokens=4096)
    except ValueError as e:
        return jsonify({'success': False, 'message': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'message': f'脚本生成失败：{str(e)}'}), 500

    promo.promo_script = result
    db.session.commit()

    scenes = _parse_promo_script(result)
    return jsonify({'success': True, 'promo_script': result, 'scenes': scenes})


@promo_bp.route('/projects/<int:project_id>/promo/generate-image', methods=['POST'])
@login_required
@project_owner_required
def generate_image(project_id):
    promo = ProductPromo.query.filter_by(project_id=project_id).first()
    if not promo or not promo.image_prompt.strip():
        return jsonify({'success': False, 'message': '请先生成带货文案。'}), 400

    styled_prompt = promo.image_prompt.strip()
    if not any(kw in styled_prompt.lower() for kw in ('anime', 'cartoon', 'illustration', 'stylized',
               '2d', 'product', 'marketing', 'commercial')):
        styled_prompt = styled_prompt + ', product photography style, commercial marketing visual'

    try:
        image_service = get_image_service()
        url = image_service.generate(styled_prompt)
        if url and url.startswith('/uploads/'):
            return jsonify({'success': False, 'message': '图片生成返回了无效链接。'}), 500
        promo.image_url = url
        img = ProductImage(promo_id=promo.id, image_url=url, is_ai_generated=True)
        db.session.add(img)
        db.session.commit()
        return jsonify({'success': True, 'image_url': url, 'img_id': img.id})
    except Exception as e:
        return jsonify({'success': False, 'message': f'图片生成失败：{str(e)}'}), 500


@promo_bp.route('/projects/<int:project_id>/promo/generate-video', methods=['POST'])
@login_required
@project_owner_required
def generate_video(project_id):
    promo = ProductPromo.query.filter_by(project_id=project_id).first()
    if not promo:
        return jsonify({'success': False, 'message': '请先完成商品信息和脚本。'}), 400

    prompt = (promo.video_prompt or '').strip()
    if not prompt:
        # Build video prompt from script + product info
        parts = []
        if promo.product_name:
            parts.append(f'产品：{promo.product_name}')
        if promo.promo_copy:
            parts.append(promo.promo_copy[:500])
        if promo.promo_script:
            parts.append(promo.promo_script[:800])
        prompt = '；'.join(parts) if parts else promo.product_name

    # Gather product images as reference
    ref_images = []
    for img in promo.product_images.order_by(ProductImage.created_at.asc()).all():
        if img.image_url and not img.image_url.startswith('/uploads/'):
            ref_images.append(img.image_url)

    try:
        video_service = get_video_service()
        extra = {'duration': 8, 'ref_images': ref_images} if ref_images else {'duration': 8}
        task_id = video_service.generate(prompt, **extra)
    except Exception as e:
        return jsonify({'success': False, 'message': f'视频生成请求失败：{str(e)}'}), 500

    video = PromoVideo(promo_id=promo.id, prompt=prompt, status='processing')
    video.video_url = task_id
    db.session.add(video)

    promo.video_status = 'processing'
    project = db.session.get(Project, project_id)
    project.status = 'promo'
    db.session.commit()

    return jsonify({'success': True, 'video': {'id': video.id, 'status': video.status, 'task_id': task_id}})


@promo_bp.route('/projects/<int:project_id>/promo/video/<int:video_id>/status')
@login_required
@project_owner_required
def video_status(project_id, video_id):
    video = PromoVideo.query.filter_by(id=video_id, promo_id=ProductPromo.query.filter_by(
        project_id=project_id).first_or_404().id).first_or_404()

    try:
        video_service = get_video_service()
        result = video_service.check_status(video.video_url)
        new_status = result.get('status', video.status)
        if new_status == 'completed':
            video.status = 'completed'
            video.video_url = result.get('video_url', video.video_url)
            db.session.commit()
        elif new_status == 'failed':
            video.status = 'failed'
            db.session.commit()
    except Exception:
        pass

    return jsonify({'id': video.id, 'status': video.status, 'video_url': video.video_url})


@promo_bp.route('/projects/<int:project_id>/promo/video/<int:video_id>/delete', methods=['POST'])
@login_required
@project_owner_required
def delete_video(project_id, video_id):
    promo = ProductPromo.query.filter_by(project_id=project_id).first_or_404()
    video = PromoVideo.query.filter_by(id=video_id, promo_id=promo.id).first_or_404()
    db.session.delete(video)
    db.session.commit()
    return jsonify({'success': True, 'message': '视频已删除。'})


@promo_bp.route('/projects/<int:project_id>/promo/upload-image', methods=['POST'])
@login_required
@project_owner_required
def upload_image(project_id):
    promo = ProductPromo.query.filter_by(project_id=project_id).first()
    if not promo:
        promo = ProductPromo(project_id=project_id)
        db.session.add(promo)
        db.session.flush()

    if 'file' not in request.files:
        return jsonify({'success': False, 'message': '请选择图片文件。'}), 400

    file = request.files['file']
    if not file.filename:
        return jsonify({'success': False, 'message': '请选择图片文件。'}), 400

    if not _allowed_file(file.filename):
        return jsonify({'success': False, 'message': '不支持的图片格式，请上传 jpg/png/gif/webp。'}), 400

    upload_dir = os.path.join(current_app.config['UPLOAD_FOLDER'], 'products')
    os.makedirs(upload_dir, exist_ok=True)

    ext = file.filename.rsplit('.', 1)[1].lower()
    filename = f'prod_{uuid.uuid4().hex[:12]}.{ext}'
    filepath = os.path.join(upload_dir, filename)
    file.save(filepath)

    image_url = f'/uploads/products/{filename}'
    img = ProductImage(promo_id=promo.id, image_url=image_url, is_ai_generated=False)
    db.session.add(img)
    db.session.commit()

    return jsonify({'success': True, 'img_id': img.id, 'image_url': image_url})


@promo_bp.route('/projects/<int:project_id>/promo/delete-image/<int:img_id>', methods=['POST'])
@login_required
@project_owner_required
def delete_image(project_id, img_id):
    promo = ProductPromo.query.filter_by(project_id=project_id).first_or_404()
    img = ProductImage.query.filter_by(id=img_id, promo_id=promo.id).first_or_404()

    if img.image_url and img.image_url.startswith('/uploads/'):
        filepath = os.path.join(current_app.config['UPLOAD_FOLDER'], 'products',
                                os.path.basename(img.image_url))
        if os.path.exists(filepath):
            os.remove(filepath)

    db.session.delete(img)
    db.session.commit()
    return jsonify({'success': True, 'message': '图片已删除。'})


@promo_bp.route('/uploads/products/<path:filename>')
@login_required
def serve_product_image(filename):
    products_dir = os.path.join(current_app.config['UPLOAD_FOLDER'], 'products')
    return send_from_directory(products_dir, filename)


def _parse_promo_result(text: str) -> dict:
    result = {}
    for line in text.split('\n'):
        line = line.strip()
        if line.startswith('带货文案：') or line.startswith('带货文案:'):
            result['promo_copy'] = line.split('：', 1)[-1].split(':', 1)[-1].strip()
        elif line.startswith('图片提示词：') or line.startswith('图片提示词:'):
            result['image_prompt'] = line.split('：', 1)[-1].split(':', 1)[-1].strip()
    return result


def _parse_promo_script(text: str) -> list:
    scenes = []
    blocks = text.split('===')
    for i, block in enumerate(blocks):
        block = block.strip()
        if not block:
            continue
        scene = {}
        for line in block.split('\n'):
            line = line.strip()
            if line.startswith('场景编号：') or line.startswith('场景编号:'):
                scene['number'] = line.split('：', 1)[-1].split(':', 1)[-1].strip()
            elif line.startswith('场景描述：') or line.startswith('场景描述:'):
                scene['description'] = line.split('：', 1)[-1].split(':', 1)[-1].strip()
            elif line.startswith('台词：') or line.startswith('台词:'):
                scene['dialogue'] = line.split('：', 1)[-1].split(':', 1)[-1].strip()
            elif line.startswith('镜头提示词：') or line.startswith('镜头提示词:'):
                scene['camera'] = line.split('：', 1)[-1].split(':', 1)[-1].strip()
            elif line.startswith('时长：') or line.startswith('时长:'):
                try:
                    scene['duration'] = float(line.split('：', 1)[-1].split(':', 1)[-1].strip())
                except ValueError:
                    scene['duration'] = 8
        if scene.get('description'):
            scenes.append(scene)
    return scenes
