from flask import render_template, request, jsonify, flash, redirect, url_for
from flask_login import login_required, current_user
from app.routes import script_bp
from app.models.project import Project, Script
from app.services.deepseek import get_deepseek_service
from app.utils.decorators import project_owner_required
from app import db


SCRIPT_SYSTEM_PROMPT = """你是一位专业的故事作家。根据用户提供的主题或创意，创作一个完整的短篇故事。

故事要求：
1. 完整的叙事结构：包含开端、发展、高潮、结局
2. 有明显的章节划分，每个章节有独立的小标题
3. 有鲜明的人物形象和性格特点
4. 情节生动有趣，有画面感和情感张力
5. 适合改编为短视频（建议1-3分钟时长）
6. 语言优美流畅，像小说一样有可读性

请按以下格式输出：
# 故事标题
（一个吸引人的故事标题）

## 第1章：章节标题
（该章节的故事内容，用小说的笔法写作，包括环境描写、人物刻画、情节推进）

## 第2章：章节标题
（该章节的故事内容...）

（根据故事需要，输出多个章节。每个章节是一个完整的叙事单元，有明确的画面感和场景转换点。不要写成剧本格式或分镜格式，就是一个有章节划分的故事叙述。）
"""


@script_bp.route('/projects/<int:project_id>/script')
@login_required
@project_owner_required
def view_script(project_id):
    project = db.session.get(Project, project_id)
    script = Script.query.filter_by(project_id=project_id).first()
    return render_template('script/detail.html', project=project, script=script, active_step='script')


@script_bp.route('/projects/<int:project_id>/script/generate', methods=['POST'])
@login_required
@project_owner_required
def generate_script(project_id):
    project = db.session.get(Project, project_id)
    data = request.get_json()

    topic = data.get('topic', project.description or project.name)

    if not topic.strip():
        return jsonify({'success': False, 'message': '请输入剧本主题或创意描述。'}), 400

    try:
        service = get_deepseek_service()
        result = service.generate(topic, system_prompt=SCRIPT_SYSTEM_PROMPT)
    except ValueError as e:
        return jsonify({'success': False, 'message': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'message': f'AI服务调用失败：{str(e)}'}), 500

    script = Script.query.filter_by(project_id=project_id).first()
    if not script:
        script = Script(project_id=project_id)
        db.session.add(script)

    script.title = _extract_title(result)
    script.content = result
    script.generated_prompt = topic

    project.status = 'scripting'
    db.session.commit()

    return jsonify({
        'success': True,
        'script': {
            'id': script.id,
            'title': script.title,
            'content': script.content,
        }
    })


@script_bp.route('/projects/<int:project_id>/script/save', methods=['POST'])
@login_required
@project_owner_required
def save_script(project_id):
    data = request.get_json()
    content = data.get('content', '')
    title = data.get('title', '')

    script = Script.query.filter_by(project_id=project_id).first()
    if not script:
        script = Script(project_id=project_id)
        db.session.add(script)

    script.content = content
    if title:
        script.title = title
    db.session.commit()

    return jsonify({'success': True, 'message': '剧本已保存。'})


def _extract_title(text: str) -> str:
    for line in text.split('\n'):
        line = line.strip()
        if line.startswith('# ') or line.startswith('# '):
            return line.lstrip('#').strip()
    return ''
