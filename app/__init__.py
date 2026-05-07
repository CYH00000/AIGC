from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_migrate import Migrate
from sqlalchemy import inspect, text
from config import Config

db = SQLAlchemy()
login_manager = LoginManager()
migrate = Migrate()

login_manager.login_view = 'auth.login'
login_manager.login_message = '请先登录以访问此页面。'
login_manager.login_message_category = 'warning'


def _migrate_storyboard_columns(app):
    """Add new columns to storyboard table if they don't exist."""
    with app.app_context():
        try:
            inspector = inspect(db.engine)
            if 'storyboards' not in inspector.get_table_names():
                return
            existing = {col['name'] for col in inspector.get_columns('storyboards')}
            new_columns = {
                # Initial columns
                'sound_effect': 'TEXT DEFAULT \'\'',
                'background': 'TEXT DEFAULT \'\'',
                'video_prompt': 'TEXT DEFAULT \'\'',
                'chapter_number': 'INTEGER DEFAULT 1',
                'chapter_title': "VARCHAR(200) DEFAULT ''",
                # Professional director fields (visual composition)
                'shot_type': "VARCHAR(50) DEFAULT ''",
                'composition': "VARCHAR(50) DEFAULT ''",
                'focal_length': "VARCHAR(50) DEFAULT ''",
                'depth_of_field': "VARCHAR(50) DEFAULT ''",
                # Camera
                'camera_angle': "VARCHAR(100) DEFAULT ''",
                'camera_movement': "VARCHAR(100) DEFAULT ''",
                'movement_speed': "VARCHAR(50) DEFAULT ''",
                # Lighting
                'light_position': "VARCHAR(50) DEFAULT ''",
                'light_quality': "VARCHAR(50) DEFAULT ''",
                'light_ratio': "VARCHAR(50) DEFAULT ''",
                'light_source': "VARCHAR(100) DEFAULT ''",
                # Color & mood
                'color_tone': "VARCHAR(50) DEFAULT ''",
                'color_tendency': "VARCHAR(100) DEFAULT ''",
                'mood': "VARCHAR(100) DEFAULT ''",
                # Content
                'dialogue_tone': "VARCHAR(50) DEFAULT ''",
                'dialogue_volume': "VARCHAR(50) DEFAULT ''",
                'character_position': 'TEXT DEFAULT \'\'',
                # Sound expansion
                'ambient_sound': 'TEXT DEFAULT \'\'',
                'music_mood': "VARCHAR(200) DEFAULT ''",
                # Continuity
                'opening_frame': 'TEXT DEFAULT \'\'',
                'closing_frame': 'TEXT DEFAULT \'\'',
                'opening_frame_prompt': 'TEXT DEFAULT \'\'',
                'closing_frame_prompt': 'TEXT DEFAULT \'\'',
                'opening_frame_url': "VARCHAR(500) DEFAULT ''",
                'closing_frame_url': "VARCHAR(500) DEFAULT ''",
                'transition': "VARCHAR(100) DEFAULT ''",
            }
            for col_name, col_def in new_columns.items():
                if col_name not in existing:
                    db.session.execute(text(
                        f'ALTER TABLE storyboards ADD COLUMN {col_name} {col_def}'
                    ))
            db.session.commit()
        except Exception:
            db.session.rollback()


def _migrate_project_columns(app):
    """Add new columns to projects table if they don't exist."""
    with app.app_context():
        try:
            inspector = inspect(db.engine)
            if 'projects' not in inspector.get_table_names():
                return
            existing = {col['name'] for col in inspector.get_columns('projects')}
            new_columns = {
                'merged_video_url': "VARCHAR(500) DEFAULT ''",
                'project_type': "VARCHAR(20) DEFAULT 'comic_drama'",
            }
            for col_name, col_def in new_columns.items():
                if col_name not in existing:
                    db.session.execute(text(
                        f'ALTER TABLE projects ADD COLUMN {col_name} {col_def}'
                    ))
            db.session.commit()
        except Exception:
            db.session.rollback()


def _migrate_product_promo_columns(app):
    """Add new columns to product_promos table if they don't exist."""
    with app.app_context():
        try:
            inspector = inspect(db.engine)
            if 'product_promos' not in inspector.get_table_names():
                return
            existing = {col['name'] for col in inspector.get_columns('product_promos')}
            new_columns = {
                'promo_script': 'TEXT DEFAULT \'\'',
                'video_prompt': 'TEXT DEFAULT \'\'',
                'video_url': "VARCHAR(500) DEFAULT ''",
                'video_status': "VARCHAR(20) DEFAULT ''",
            }
            for col_name, col_def in new_columns.items():
                if col_name not in existing:
                    db.session.execute(text(
                        f'ALTER TABLE product_promos ADD COLUMN {col_name} {col_def}'
                    ))
            db.session.commit()
        except Exception:
            db.session.rollback()


def _migrate_character_images(app):
    """Create character_images table and migrate legacy comma-separated URLs."""
    with app.app_context():
        try:
            inspector = inspect(db.engine)
            if 'character_images' not in inspector.get_table_names():
                from app.models.project import CharacterImage
                db.create_all()
                inspector = inspect(db.engine)
                if 'character_images' not in inspector.get_table_names():
                    db.session.execute(text('''
                        CREATE TABLE IF NOT EXISTS character_images (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            character_id INTEGER NOT NULL,
                            view_type VARCHAR(50) NOT NULL DEFAULT 'default',
                            image_url VARCHAR(500) DEFAULT '',
                            image_prompt TEXT DEFAULT '',
                            created_at DATETIME,
                            FOREIGN KEY (character_id) REFERENCES characters (id)
                        )
                    '''))
                    db.session.commit()

            from app.models.project import Character, CharacterImage
            characters = Character.query.all()
            migrated = 0
            for char in characters:
                existing_count = CharacterImage.query.filter_by(character_id=char.id).count()
                if existing_count > 0:
                    continue
                if char.image_url and char.image_url.strip():
                    urls = [u.strip() for u in char.image_url.split(',') if u.strip()]
                    for url in urls:
                        img = CharacterImage(
                            character_id=char.id,
                            view_type='default',
                            image_url=url,
                            image_prompt=char.image_prompt or '',
                        )
                        db.session.add(img)
                        migrated += 1
            if migrated > 0:
                db.session.commit()
        except Exception:
            db.session.rollback()


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    db.init_app(app)
    login_manager.init_app(app)
    migrate.init_app(app, db)

    from app.models.user import User
    from app.models.project import Project, Script, Character, CharacterImage, Storyboard, Video, NovelSegment, Background, ProductPromo, ProductImage, PromoVideo

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    from app.routes import register_blueprints
    register_blueprints(app)

    @app.context_processor
    def inject_models():
        from flask import session
        from app.project_types import PROJECT_TYPES
        return {
            'image_gen_models': app.config.get('IMAGE_GEN_MODELS', []),
            'video_gen_models': app.config.get('VIDEO_GEN_MODELS', []),
            'current_image_model': session.get('image_gen_model', app.config.get('IMAGE_GEN_MODEL', '')),
            'current_video_model': session.get('video_gen_model', app.config.get('VIDEO_GEN_MODEL', '')),
            'project_types_config': PROJECT_TYPES,
            'has_deepseek_key': bool(session.get('deepseek_api_key') or app.config.get('DEEPSEEK_API_KEY', '')),
            'has_ark_key': bool(session.get('ark_api_key') or app.config.get('ARK_API_KEY', '')),
        }

    @app.template_filter('parse_chapters')
    def parse_chapters(text):
        """Parse chapter markers from script text into a list of {title, body} dicts."""
        if not text:
            return []
        import re
        chapters = []
        current = None
        for line in text.split('\n'):
            if re.match(r'^#{1,3}\s*(第[一二三四五六七八九十\d]+章[：:].*|Chapter\s+\d+.*)', line, re.IGNORECASE):
                if current:
                    chapters.append(current)
                current = {'title': re.sub(r'^#+\s*', '', line).strip(), 'body': ''}
            elif current:
                current['body'] += ('\n' if current['body'] else '') + line
        if current:
            chapters.append(current)
        return chapters

    with app.app_context():
        db.create_all()
        _migrate_storyboard_columns(app)
        _migrate_project_columns(app)
        _migrate_character_images(app)
        _migrate_product_promo_columns(app)

    return app
