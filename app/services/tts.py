import os
import uuid
import asyncio
import subprocess
import tempfile
import logging

logger = logging.getLogger(__name__)

# Chinese voice options for edge-tts
# zh-CN-XiaoxiaoNeural - Female, warm, natural (best for storytelling)
# zh-CN-YunxiNeural - Male, deep, narrative
# zh-CN-XiaoyiNeural - Female, lively
VOICES = {
    'female': 'zh-CN-XiaoxiaoNeural',
    'male': 'zh-CN-YunxiNeural',
}


def _run_async(coro):
    """Run an async coroutine in a sync context."""
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            import nest_asyncio
            nest_asyncio.apply()
            return loop.run_until_complete(coro)
        return loop.run_until_complete(coro)
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        return loop.run_until_complete(coro)


def generate_narration(text: str, output_path: str, voice: str = 'female', rate: str = '+10%') -> str:
    """Generate TTS narration audio using edge-tts."""
    import edge_tts

    voice_name = VOICES.get(voice, VOICES['female'])

    async def _generate():
        communicate = edge_tts.Communicate(text, voice_name, rate=rate)
        await communicate.save(output_path)

    _run_async(_generate())
    return output_path


def create_segment_video(image_url: str, audio_path: str, output_path: str, duration: float = None) -> str:
    """Create a video from an image + audio using ffmpeg."""
    # If image is a URL, download it first
    import requests as http_requests
    tmp_img = None
    try:
        if image_url.startswith('http://') or image_url.startswith('https://'):
            tmp_img = tempfile.NamedTemporaryFile(suffix='.jpg', delete=False)
            r = http_requests.get(image_url, timeout=60, stream=True)
            r.raise_for_status()
            for chunk in r.iter_content(chunk_size=8192):
                tmp_img.write(chunk)
            tmp_img.close()
            image_path = tmp_img.name
        else:
            image_path = image_url

        # Get audio duration for the video length
        if duration is None:
            probe = subprocess.run([
                'ffprobe', '-v', 'error', '-show_entries',
                'format=duration', '-of', 'default=noprint_wrappers=1:nokey=1',
                audio_path,
            ], capture_output=True, text=True)
            try:
                duration = float(probe.stdout.strip())
            except ValueError:
                duration = 5.0

        result = subprocess.run([
            'ffmpeg', '-y',
            '-loop', '1', '-i', image_path,
            '-i', audio_path,
            '-c:v', 'libx264', '-tune', 'stillimage',
            '-c:a', 'aac', '-b:a', '192k',
            '-pix_fmt', 'yuv420p',
            '-t', str(duration),
            '-shortest',
            output_path,
        ], capture_output=True, text=True, timeout=120)

        if result.returncode != 0:
            raise RuntimeError(f'ffmpeg failed: {result.stderr[-300:]}')

        return output_path

    finally:
        if tmp_img and os.path.exists(tmp_img.name):
            os.unlink(tmp_img.name)


def concat_videos(input_paths: list, output_path: str) -> str:
    """Concatenate multiple video files into one using ffmpeg concat demuxer."""
    tmp_dir = tempfile.mkdtemp(prefix='novel_concat_')
    concat_file = os.path.join(tmp_dir, 'filelist.txt')

    try:
        with open(concat_file, 'w', encoding='utf-8') as f:
            for path in input_paths:
                f.write(f"file '{path.replace(os.sep, '/')}'\n")

        result = subprocess.run([
            'ffmpeg', '-y',
            '-f', 'concat', '-safe', '0', '-i', concat_file,
            '-c:v', 'libx264', '-preset', 'fast', '-crf', '23',
            '-c:a', 'aac', '-b:a', '192k',
            '-movflags', '+faststart',
            '-vsync', 'cfr',
            output_path,
        ], capture_output=True, text=True, timeout=300)

        if result.returncode != 0:
            raise RuntimeError(f'ffmpeg concat failed: {result.stderr[-300:]}')

        return output_path

    finally:
        import shutil
        shutil.rmtree(tmp_dir, ignore_errors=True)
