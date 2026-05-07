from datetime import datetime, timezone
from app import db


class Project(db.Model):
    __tablename__ = 'projects'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, default='')
    project_type = db.Column(db.String(20), default='comic_drama')
    status = db.Column(db.String(20), default='draft')
    merged_video_url = db.Column(db.String(500), default='')
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                           onupdate=lambda: datetime.now(timezone.utc))

    script = db.relationship('Script', backref='project', uselist=False, cascade='all, delete-orphan')
    characters = db.relationship('Character', backref='project', lazy='dynamic', cascade='all, delete-orphan')
    storyboards = db.relationship('Storyboard', backref='project', lazy='dynamic', cascade='all, delete-orphan')
    videos = db.relationship('Video', backref='project', lazy='dynamic', cascade='all, delete-orphan')
    novel_segments = db.relationship('NovelSegment', backref='project', lazy='dynamic', cascade='all, delete-orphan')
    backgrounds = db.relationship('Background', backref='project', lazy='dynamic', cascade='all, delete-orphan')
    product_promo = db.relationship('ProductPromo', backref='project', uselist=False, cascade='all, delete-orphan')

    def __repr__(self):
        return f'<Project {self.name}>'


class Script(db.Model):
    __tablename__ = 'scripts'

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey('projects.id'), unique=True, nullable=False)
    title = db.Column(db.String(200), default='')
    content = db.Column(db.Text, default='')
    generated_prompt = db.Column(db.Text, default='')
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                           onupdate=lambda: datetime.now(timezone.utc))

    def __repr__(self):
        return f'<Script for Project {self.project_id}>'


class Character(db.Model):
    __tablename__ = 'characters'

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey('projects.id'), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, default='')
    appearance = db.Column(db.Text, default='')
    image_url = db.Column(db.String(500), default='')
    image_prompt = db.Column(db.Text, default='')
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                           onupdate=lambda: datetime.now(timezone.utc))

    @property
    def all_image_urls(self):
        """Return all valid (non-placeholder) image URLs from CharacterImage rows.
        Falls back to legacy comma-separated image_url if no CharacterImage rows exist."""
        urls = [img.image_url for img in self.images.all()
                if img.image_url and not img.image_url.startswith('/uploads/')]
        if not urls and self.image_url:
            urls = [u.strip() for u in self.image_url.split(',')
                    if u.strip() and not u.strip().startswith('/uploads/')]
        return urls

    def __repr__(self):
        return f'<Character {self.name}>'


class CharacterImage(db.Model):
    __tablename__ = 'character_images'

    id = db.Column(db.Integer, primary_key=True)
    character_id = db.Column(db.Integer, db.ForeignKey('characters.id'), nullable=False)
    view_type = db.Column(db.String(50), nullable=False)
    image_url = db.Column(db.String(500), default='')
    image_prompt = db.Column(db.Text, default='')
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    character = db.relationship('Character', backref=db.backref(
        'images', lazy='dynamic', cascade='all, delete-orphan'))

    def __repr__(self):
        return f'<CharacterImage {self.view_type} for Character {self.character_id}>'


class Storyboard(db.Model):
    __tablename__ = 'storyboards'

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey('projects.id'), nullable=False)
    chapter_number = db.Column(db.Integer, default=1)
    chapter_title = db.Column(db.String(200), default='')
    scene_number = db.Column(db.Integer, nullable=False)
    # Visual composition
    shot_type = db.Column(db.String(50), default='')
    composition = db.Column(db.String(50), default='')
    focal_length = db.Column(db.String(50), default='')
    depth_of_field = db.Column(db.String(50), default='')
    # Camera
    camera_angle = db.Column(db.String(100), default='')
    camera_movement = db.Column(db.String(100), default='')
    movement_speed = db.Column(db.String(50), default='')
    # Lighting
    light_position = db.Column(db.String(50), default='')
    light_quality = db.Column(db.String(50), default='')
    light_ratio = db.Column(db.String(50), default='')
    light_source = db.Column(db.String(100), default='')
    # Color & mood
    color_tone = db.Column(db.String(50), default='')
    color_tendency = db.Column(db.String(100), default='')
    mood = db.Column(db.String(100), default='')
    # Content
    description = db.Column(db.Text, default='')
    dialogue = db.Column(db.Text, default='')
    dialogue_tone = db.Column(db.String(50), default='')
    dialogue_volume = db.Column(db.String(50), default='')
    character_position = db.Column(db.Text, default='')
    # Sound
    sound_effect = db.Column(db.Text, default='')
    ambient_sound = db.Column(db.Text, default='')
    music_mood = db.Column(db.String(200), default='')
    # Scene & continuity
    background = db.Column(db.Text, default='')
    opening_frame = db.Column(db.Text, default='')
    closing_frame = db.Column(db.Text, default='')
    opening_frame_prompt = db.Column(db.Text, default='')
    closing_frame_prompt = db.Column(db.Text, default='')
    opening_frame_url = db.Column(db.String(500), default='')
    closing_frame_url = db.Column(db.String(500), default='')
    transition = db.Column(db.String(100), default='')
    # Prompts & duration
    camera_prompt = db.Column(db.Text, default='')
    video_prompt = db.Column(db.Text, default='')
    duration = db.Column(db.Float, default=5.0)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                           onupdate=lambda: datetime.now(timezone.utc))

    videos = db.relationship('Video', backref='storyboard', lazy='dynamic')

    def __repr__(self):
        return f'<Storyboard Scene {self.scene_number} for Project {self.project_id}>'


class Video(db.Model):
    __tablename__ = 'videos'

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey('projects.id'), nullable=False)
    storyboard_id = db.Column(db.Integer, db.ForeignKey('storyboards.id'), nullable=True)
    video_url = db.Column(db.String(500), default='')
    status = db.Column(db.String(20), default='pending')
    prompt = db.Column(db.Text, default='')
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                           onupdate=lambda: datetime.now(timezone.utc))

    def __repr__(self):
        return f'<Video {self.id} - {self.status}>'


class NovelSegment(db.Model):
    __tablename__ = 'novel_segments'

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey('projects.id'), nullable=False)
    segment_number = db.Column(db.Integer, nullable=False)
    content = db.Column(db.Text, default='')
    image_prompt = db.Column(db.Text, default='')
    image_url = db.Column(db.String(500), default='')
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                           onupdate=lambda: datetime.now(timezone.utc))

    def __repr__(self):
        return f'<NovelSegment {self.segment_number} for Project {self.project_id}>'


class Background(db.Model):
    __tablename__ = 'backgrounds'

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey('projects.id'), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, default='')
    image_prompt = db.Column(db.Text, default='')
    image_url = db.Column(db.String(500), default='')
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                           onupdate=lambda: datetime.now(timezone.utc))

    def __repr__(self):
        return f'<Background {self.name} for Project {self.project_id}>'


class ProductPromo(db.Model):
    __tablename__ = 'product_promos'

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey('projects.id'), unique=True, nullable=False)
    product_name = db.Column(db.String(200), default='')
    product_desc = db.Column(db.Text, default='')
    selling_points = db.Column(db.Text, default='')
    promo_copy = db.Column(db.Text, default='')
    promo_script = db.Column(db.Text, default='')
    image_prompt = db.Column(db.Text, default='')
    video_prompt = db.Column(db.Text, default='')
    image_url = db.Column(db.String(500), default='')
    video_url = db.Column(db.String(500), default='')
    video_status = db.Column(db.String(20), default='')
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                           onupdate=lambda: datetime.now(timezone.utc))

    product_images = db.relationship('ProductImage', backref='product_promo', lazy='dynamic',
                                     cascade='all, delete-orphan')
    promo_videos = db.relationship('PromoVideo', backref='product_promo', lazy='dynamic',
                                   cascade='all, delete-orphan')

    def __repr__(self):
        return f'<ProductPromo for Project {self.project_id}>'


class ProductImage(db.Model):
    __tablename__ = 'product_images'

    id = db.Column(db.Integer, primary_key=True)
    promo_id = db.Column(db.Integer, db.ForeignKey('product_promos.id'), nullable=False)
    image_url = db.Column(db.String(500), default='')
    is_ai_generated = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def __repr__(self):
        return f'<ProductImage {self.id} for Promo {self.promo_id}>'


class PromoVideo(db.Model):
    __tablename__ = 'promo_videos'

    id = db.Column(db.Integer, primary_key=True)
    promo_id = db.Column(db.Integer, db.ForeignKey('product_promos.id'), nullable=False)
    video_url = db.Column(db.String(500), default='')
    prompt = db.Column(db.Text, default='')
    status = db.Column(db.String(20), default='pending')
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def __repr__(self):
        return f'<PromoVideo {self.id} - {self.status}>'
