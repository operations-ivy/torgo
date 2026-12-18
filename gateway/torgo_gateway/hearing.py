"""Speech to text: faster-whisper on the CPU, from torgo's 16 kHz mono WAV."""

import io
import wave

import numpy as np

SAMPLE_RATE = 16000


class BadAudio(ValueError):
    """The upload isn't the 16 kHz, mono, 16-bit WAV torgo records."""


def samples(wav_bytes: bytes) -> np.ndarray:
    """The recording as float32 samples in -1..1, as Whisper wants them.

    Read with the standard library: torgo always sends the same format, so
    there's no need for Whisper's own decoder (and its `av` dependency).
    """
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wav_file:
            shape = (wav_file.getframerate(), wav_file.getnchannels(), wav_file.getsampwidth())
            frames = wav_file.readframes(wav_file.getnframes())
    except (wave.Error, EOFError) as error:
        raise BadAudio(f"not a WAV file: {error}") from error
    if shape != (SAMPLE_RATE, 1, 2):
        rate, channels, width = shape
        raise BadAudio(f"want {SAMPLE_RATE} Hz mono 16-bit, got {rate} Hz, {channels} channel(s), {8 * width}-bit")
    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768


class Ears:
    def __init__(self, model_dir: str, model: str = "small.en") -> None:
        # Imported here: loading the library and the model takes seconds.
        from faster_whisper import WhisperModel

        self._model = WhisperModel(model, device="cpu", compute_type="int8", download_root=model_dir)

    def hear(self, wav_bytes: bytes) -> str:
        audio = samples(wav_bytes)
        segments, _ = self._model.transcribe(audio, language="en", beam_size=1, vad_filter=True)
        return " ".join(segment.text.strip() for segment in segments).strip()
