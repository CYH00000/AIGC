from functools import wraps
from flask import abort
from flask_login import current_user


def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin():
            abort(403)
        return f(*args, **kwargs)
    return decorated_function


def project_owner_required(f):
    @wraps(f)
    def decorated_function(project_id, *args, **kwargs):
        from app.models.project import Project
        from app import db
        project = db.session.get(Project, project_id)
        if not project:
            abort(404)
        if project.user_id != current_user.id and not current_user.is_admin():
            abort(403)
        return f(project_id, *args, **kwargs)
    return decorated_function
