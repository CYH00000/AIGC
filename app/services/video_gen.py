import uuid
import logging
from flask import current_app
from volcenginesdkarkruntime import Ark
from volcenginesdkarkruntime._exceptions import ArkAPIError
from app.services.base import BaseVideoService

logger = logging.getLogger(__name__)


class VolcanoEngineVideoService(BaseVideoService):
    def __init__(self, model=None, api_key=None):
        self.api_key = api_key or current_app.config.get('ARK_API_KEY', '')
        self.base_url = current_app.config.get('VIDEO_GEN_BASE_URL', 'https://ark.cn-beijing.volces.com/api/v3')
        self.model = model or current_app.config.get('VIDEO_GEN_MODEL', 'doubao-seedance-2-0-260128')

    def _get_client(self):
        return Ark(base_url=self.base_url, api_key=self.api_key)

    def _build_content(self, prompt, kwargs):
        content = [{'type': 'text', 'text': prompt}]

        for img_url in kwargs.get('ref_images', []):
            content.append({
                'type': 'image_url',
                'image_url': {'url': img_url},
                'role': 'reference_image',
            })

        for video_url in kwargs.get('ref_videos', []):
            content.append({
                'type': 'video_url',
                'video_url': {'url': video_url},
                'role': 'reference_video',
            })

        for audio_url in kwargs.get('ref_audios', []):
            content.append({
                'type': 'audio_url',
                'audio_url': {'url': audio_url},
                'role': 'reference_audio',
            })

        return content

    def _is_sensitive_content_error(self, error):
        try:
            body = getattr(error, 'body', None) or {}
            code = body.get('error', {}).get('code', '')
            return 'SensitiveContent' in code or 'PrivacyInformation' in code
        except Exception:
            return False

    def generate(self, prompt: str, **kwargs) -> str:
        task_id = f'task_{uuid.uuid4().hex[:16]}'

        if not self.api_key:
            return task_id

        duration = int(kwargs.get('duration', 0))
        ratio = kwargs.get('ratio', '16:9')
        resolution = kwargs.get('resolution', '720p')
        generate_audio = kwargs.get('generate_audio', True)
        watermark = kwargs.get('watermark', True)
        model = kwargs.pop('model', self.model)

        # seedance-2-0 r2v mode doesn't support duration parameter
        if duration <= 0 or 'seedance-2-0' in model:
            duration = None

        content = self._build_content(prompt, kwargs)
        client = self._get_client()

        create_kwargs = dict(
            model=model,
            content=content,
            ratio=ratio,
            resolution=resolution,
            generate_audio=generate_audio,
            watermark=watermark,
        )
        if duration is not None:
            create_kwargs['duration'] = duration

        try:
            create_result = client.content_generation.tasks.create(**create_kwargs)
            logger.info('Video task created: %s', create_result.id)
            return create_result.id
        except ArkAPIError as e:
            if self._is_sensitive_content_error(e) and kwargs.get('ref_images'):
                logger.warning('Reference images rejected by content moderation, retrying without images')
                create_kwargs['content'] = [{'type': 'text', 'text': prompt}]
                create_result = client.content_generation.tasks.create(**create_kwargs)
                logger.info('Video task created (no ref images): %s', create_result.id)
                return create_result.id
            raise

    def check_status(self, task_id: str) -> dict:
        if not self.api_key:
            return {'status': 'completed', 'video_url': ''}

        client = self._get_client()
        result = client.content_generation.tasks.get(task_id=task_id)

        status = result.status
        if status == 'succeeded':
            video_url = ''
            if hasattr(result, 'content') and result.content:
                video_url = getattr(result.content, 'video_url', '')
            return {'status': 'completed', 'video_url': video_url}
        elif status in ('failed', 'cancelled', 'expired'):
            return {'status': 'failed', 'video_url': ''}
        else:
            return {'status': 'processing', 'video_url': ''}


def get_video_service(model=None):
    from flask import session
    if model is None:
        model = session.get('video_gen_model', None)
    api_key = session.get('ark_api_key') or None
    return VolcanoEngineVideoService(model=model, api_key=api_key)
