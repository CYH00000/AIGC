import requests
from flask import current_app
from app.services.base import BaseTextService


class DeepSeekService(BaseTextService):
    def __init__(self, api_key=None):
        self.api_key = api_key or current_app.config.get('DEEPSEEK_API_KEY', '')
        self.base_url = current_app.config.get('DEEPSEEK_BASE_URL', 'https://api.deepseek.com')
        self.model = 'deepseek-chat'

    def generate(self, prompt: str, system_prompt: str = None, **kwargs) -> str:
        if not self.api_key:
            raise ValueError('DEEPSEEK_API_KEY 未配置，请在 .env 文件中设置。')

        messages = []
        if system_prompt:
            messages.append({'role': 'system', 'content': system_prompt})
        messages.append({'role': 'user', 'content': prompt})

        headers = {
            'Authorization': f'Bearer {self.api_key}',
            'Content-Type': 'application/json',
        }

        payload = {
            'model': self.model,
            'messages': messages,
            'temperature': kwargs.get('temperature', 0.8),
            'max_tokens': kwargs.get('max_tokens', 4096),
        }

        resp = requests.post(
            f'{self.base_url}/v1/chat/completions',
            headers=headers,
            json=payload,
            timeout=120,
        )
        resp.raise_for_status()
        data = resp.json()
        return data['choices'][0]['message']['content']


def get_deepseek_service():
    from flask import session
    api_key = session.get('deepseek_api_key') or None
    return DeepSeekService(api_key=api_key)
