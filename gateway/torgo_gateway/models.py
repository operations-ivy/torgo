"""The models, fetched into the volume on the first start and kept there.

Whisper's model comes from Hugging Face (faster-whisper fetches it itself
into its folder); Piper's voice from rhasspy/piper-voices. Both are only
fetched when missing, so a restart starts from the volume in seconds.
"""

from pathlib import Path

import brick_observe

log = brick_observe.get_logger(__name__)


def ensure_voice(voice_dir: Path, voice: str) -> Path:
    """The voice's model file, downloaded first if it isn't there yet."""
    model = voice_dir / f"{voice}.onnx"
    config = voice_dir / f"{voice}.onnx.json"
    if not (model.exists() and config.exists()):
        # Imported here: it pulls in Piper, which takes a moment.
        from piper_tts.download_voices import download_voice

        log.info("fetching Piper's voice %s", voice)
        voice_dir.mkdir(parents=True, exist_ok=True)
        download_voice(voice, voice_dir)
    return model
