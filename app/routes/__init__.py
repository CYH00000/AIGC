from flask import Blueprint

auth_bp = Blueprint('auth', __name__, url_prefix='/auth')
main_bp = Blueprint('main', __name__)
project_bp = Blueprint('project', __name__, url_prefix='/projects')
script_bp = Blueprint('script', __name__)
character_bp = Blueprint('character', __name__)
storyboard_bp = Blueprint('storyboard', __name__)
video_bp = Blueprint('video', __name__)
novel_bp = Blueprint('novel', __name__)
promo_bp = Blueprint('promo', __name__)


def register_blueprints(app):
    from app.routes import auth, main, project, script, character, storyboard, video, novel, promo
    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(project_bp)
    app.register_blueprint(script_bp)
    app.register_blueprint(character_bp)
    app.register_blueprint(storyboard_bp)
    app.register_blueprint(video_bp)
    app.register_blueprint(novel_bp)
    app.register_blueprint(promo_bp)
