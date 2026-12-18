"""Text to speech: Piper, one WAV a sentence."""

import io
import re
import wave
from dataclasses import dataclass
from pathlib import Path

# A sentence ends at . ! or ? (and any closing quotes or brackets) before a space.
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|(?<=[.!?][\"')\]])\s+")


def sentences(text: str) -> list[str]:
    """The answer split into sentences, so torgo can start on the first."""
    return [piece for piece in map(str.strip, _SENTENCE_END.split(text.strip())) if piece]


@dataclass(frozen=True)
class Speech:
    text: str
    wav: bytes
    milliseconds: int


class Voice:
    def __init__(self, voice_dir: str, voice: str) -> None:
        # Imported here: loading the library and the voice takes a moment.
        from piper_tts import PiperVoice

        self._voice = PiperVoice.load(Path(voice_dir) / f"{voice}.onnx")

    def say(self, sentence: str) -> Speech:
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wav_file:
            # Piper sets the format (set_wav_format), so the writer knows its rate.
            self._voice.synthesize_wav(sentence, wav_file)
            milliseconds = round(1000 * wav_file.getnframes() / wav_file.getframerate())
        return Speech(sentence, buffer.getvalue(), milliseconds)
