from flask import render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user
from app.routes import project_bp
from app.models.project import Project
from app.project_types import PROJECT_TYPES, VALID_PROJECT_TYPES
from app.utils.decorators import project_owner_required
from app import db


@project_bp.route('/')
@login_required
def list_projects():
    projects = Project.query.filter_by(user_id=current_user.id) \
        .order_by(Project.updated_at.desc()).all()
    return render_template('project/list.html', projects=projects,
                           project_types=PROJECT_TYPES)


@project_bp.route('/create', methods=['GET', 'POST'])
@login_required
def create():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        description = request.form.get('description', '').strip()
        project_type = request.form.get('project_type', 'comic_drama').strip()

        if not name:
            flash('项目名称不能为空。', 'danger')
            return render_template('project/create.html', project_types=PROJECT_TYPES)

        if project_type not in VALID_PROJECT_TYPES:
            project_type = 'comic_drama'

        project = Project(
            name=name,
            description=description,
            project_type=project_type,
            user_id=current_user.id,
            status='draft'
        )
        db.session.add(project)
        db.session.commit()

        flash(f'项目 "{name}" 创建成功！', 'success')
        entry_route = PROJECT_TYPES[project_type]['entry_route']
        return redirect(url_for(entry_route, project_id=project.id))

    return render_template('project/create.html', project_types=PROJECT_TYPES)


@project_bp.route('/<int:project_id>')
@login_required
@project_owner_required
def detail(project_id):
    project = db.session.get(Project, project_id)
    return render_template('project/detail.html', project=project)


@project_bp.route('/<int:project_id>/delete', methods=['POST'])
@login_required
@project_owner_required
def delete(project_id):
    project = db.session.get(Project, project_id)
    name = project.name
    db.session.delete(project)
    db.session.commit()
    flash(f'项目 "{name}" 已删除。', 'info')
    return redirect(url_for('project.list_projects'))
