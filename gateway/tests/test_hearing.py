import io
import wave

import numpy as np
import pytest

from torgo_gateway.hearing import BadAudio, samples


# 0x4000 little-endian is 16384: half of full scale, so each sample reads 0.5.
def wav(rate: int = 16000, channels: int = 1, width: int = 2, frames: bytes = b"\x00\x40" * 160) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav_file:
        wav_file.setnchannels(channels)
        wav_file.setsampwidth(width)
        wav_file.setframerate(rate)
        wav_file.writeframes(frames)
    return buffer.getvalue()


def test_samples_are_floats_in_range():
    audio = samples(wav())
    assert audio.dtype == np.float32
    assert len(audio) == 160
    assert audio[0] == pytest.approx(0.5)


@pytest.mark.parametrize(
    "recording",
    [
        pytest.param(wav(rate=44100), id="wrong rate"),
        pytest.param(wav(channels=2, frames=b"\x00\x00" * 320), id="stereo"),
        pytest.param(wav(width=1, frames=b"\x80" * 160), id="8-bit"),
        pytest.param(b"not a wav", id="not a wav"),
    ],
)
def test_other_recordings_are_refused(recording):
    with pytest.raises(BadAudio):
        samples(recording)
