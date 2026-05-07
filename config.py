import os
from dotenv import load_dotenv

basedir = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(basedir, '.env'))


class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-secret-key-change-in-production')
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL', f'sqlite:///{os.path.join(basedir, "app.db")}')
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    DEEPSEEK_API_KEY = os.environ.get('DEEPSEEK_API_KEY', '')
    DEEPSEEK_BASE_URL = os.environ.get('DEEPSEEK_BASE_URL', 'https://api.deepseek.com')

    ARK_API_KEY = os.environ.get('ARK_API_KEY', '')
    IMAGE_GEN_BASE_URL = os.environ.get('IMAGE_GEN_BASE_URL', 'https://ark.cn-beijing.volces.com/api/v3')
    IMAGE_GEN_MODEL = os.environ.get('IMAGE_GEN_MODEL', 'doubao-seedream-4-5-251128')
    IMAGE_GEN_MODELS = [
        'doubao-seedream-4-5-251128',
        'doubao-seedream-5-0-260128',
        'doubao-seedream-4-0-250828',
        'doubao-seedream-3-0-250128',
    ]
    VIDEO_GEN_BASE_URL = os.environ.get('VIDEO_GEN_BASE_URL', 'https://ark.cn-beijing.volces.com/api/v3')
    VIDEO_GEN_MODEL = os.environ.get('VIDEO_GEN_MODEL', 'doubao-seedance-1-5-pro-251215')
    VIDEO_GEN_MODELS = [
        'doubao-seedance-1-5-pro-251215',
        'doubao-seedance-2-0-260128',
        'doubao-seedance-1-0-pro-250528',
    ]

    UPLOAD_FOLDER = os.path.join(basedir, 'uploads')
