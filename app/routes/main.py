from flask import render_template, redirect, url_for, request, jsonify, session, current_app
from flask_login import login_required, current_user
from app.routes import main_bp
from app.models.project import Project


@main_bp.route('/')
def index():
    if not current_user.is_authenticated:
        return redirect(url_for('auth.login'))
    return redirect(url_for('main.dashboard'))


@main_bp.route('/dashboard')
@login_required
def dashboard():
    projects = Project.query.filter_by(user_id=current_user.id) \
        .order_by(Project.updated_at.desc()).all()
    return render_template('dashboard.html', projects=projects)


@main_bp.route('/switch-model', methods=['POST'])
@login_required
def switch_model():
    data = request.get_json()
    model_type = data.get('type', '')
    model_name = data.get('model', '')

    if model_type == 'image':
        available = current_app.config.get('IMAGE_GEN_MODELS', [])
        if model_name in available:
            session['image_gen_model'] = model_name
            return jsonify({'success': True, 'model': model_name})
        return jsonify({'success': False, 'message': '无效的图片模型。'}), 400

    elif model_type == 'video':
        available = current_app.config.get('VIDEO_GEN_MODELS', [])
        if model_name in available:
            session['video_gen_model'] = model_name
            return jsonify({'success': True, 'model': model_name})
        return jsonify({'success': False, 'message': '无效的视频模型。'}), 400

    return jsonify({'success': False, 'message': '请指定模型类型。'}), 400


@main_bp.route('/switch-apikey', methods=['POST'])
@login_required
def switch_apikey():
    data = request.get_json()
    key_type = data.get('type', '')
    api_key = data.get('api_key', '').strip()

    if key_type == 'deepseek':
        session['deepseek_api_key'] = api_key
        return jsonify({'success': True, 'type': 'deepseek'})

    elif key_type == 'ark':
        session['ark_api_key'] = api_key
        return jsonify({'success': True, 'type': 'ark'})

    return jsonify({'success': False, 'message': '请指定 API 类型。'}), 400
