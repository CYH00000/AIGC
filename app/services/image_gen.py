import uuid
import os
import requests
from flask import current_app
from app.services.base import BaseImageService


class VolcanoEngineImageService(BaseImageService):
    def __init__(self, model=None, api_key=None):
        self.api_key = api_key or current_app.config.get('ARK_API_KEY', '')
        self.base_url = current_app.config.get('IMAGE_GEN_BASE_URL', 'https://ark.cn-beijing.volces.com/api/v3')
        self.model = model or current_app.config.get('IMAGE_GEN_MODEL', 'doubao-seedream-4-5-251128')

    def generate(self, prompt: str, **kwargs) -> str:
        if not self.api_key:
            filename = _placeholder_image(prompt)
            return f'/uploads/characters/{filename}'

        headers = {
            'Authorization': f'Bearer {self.api_key}',
            'Content-Type': 'application/json',
        }

        model = kwargs.pop('model', self.model)
        payload = {
            'model': model,
            'prompt': prompt,
            'n': kwargs.get('n', 1),
            'size': kwargs.get('size', '2K'),
            'response_format': 'url',
            'watermark': kwargs.get('watermark', False),
        }

        resp = requests.post(
            f'{self.base_url}/images/generations',
            headers=headers,
            json=payload,
            timeout=120,
        )
        resp.raise_for_status()
        data = resp.json()

        image_url = data['data'][0].get('url', '')
        if image_url:
            return image_url
        return f'/uploads/characters/{_placeholder_image(prompt)}'


def _placeholder_image(prompt: str) -> str:
    filename = f'char_{uuid.uuid4().hex[:12]}.txt'
    filepath = os.path.join(current_app.config['UPLOAD_FOLDER'], 'characters', filename)
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(f'Character prompt: {prompt}\nImage not generated (no API configured).')
    return filename


def get_image_service(model=None):
    from flask import session
    if model is None:
        model = session.get('image_gen_model', None)
    api_key = session.get('ark_api_key') or None
    return VolcanoEngineImageService(model=model, api_key=api_key)
