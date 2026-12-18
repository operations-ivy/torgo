"""Soft keystroke clicks under torgo's voice, in time with the speech bubble
typing each sentence out.

The bubble spreads a sentence's characters evenly over its audio (`bubble.py`
sends it the sentence and how long it plays), so the clicks are mixed into
that same audio before it plays: one per character, none for spaces, at the
moment the bubble shows it. No second sound stream, and nothing to drift.

Standard library only, like the rest of `device/`.
"""

import array
import io
import math
import random
import wave
from collections.abc import Callable

from torgo.bubble import ascii_text

CLICK_SECONDS = 0.008
CLICK_DECAY = 0.0015  # seconds for a click to fall to 1/e
# Played at this speed: 0.5 is half speed, an octave down (the user, 2026-12-18),
# and twice as long.
PITCH = 0.5
# Each click a little louder or softer, a little early or late, as fingers are.
LOUDNESS_SPREAD = 0.35
TIMING_SPREAD = 0.012
FULL_SCALE = 32767


def click(rate: int, chooser: random.Random, pitch: float = PITCH) -> list[float]:
    """One click: a burst of noise, high-passed so it ticks rather than hisses,
    falling away fast, played at `pitch` speed (resampled). Peak about 1."""
    length = max(1, round(rate * CLICK_SECONDS / pitch))
    steps = int(length * pitch) + 2
    noise = [chooser.uniform(-1.0, 1.0) for _ in range(steps + 1)]
    tick = [(noise[step + 1] - noise[step]) / 2 for step in range(steps)]
    sound = []
    for index in range(length):
        position = index * pitch
        lower = int(position)
        between = position - lower
        level = tick[lower] * (1 - between) + tick[lower + 1] * between
        sound.append(level * math.exp(-position / (rate * CLICK_DECAY)))
    return sound


def click_times(text: str, seconds: float) -> list[float]:
    """When the bubble shows each of `text`'s characters, if it types the
    whole of it over `seconds`; spaces are left out (nothing to hear)."""
    shown = ascii_text(text)
    if not shown or seconds <= 0:
        return []
    step = seconds / len(shown)
    return [(index + 1) * step for index, character in enumerate(shown) if not character.isspace()]


def with_keystrokes(
    wav: bytes, text: str, seconds: float, volume: float, chooser: random.Random | None = None
) -> bytes:
    """`wav` (mono, 16-bit) with a click for each character of `text` typed
    over `seconds`. `volume` is a click's peak, 0 to 1 of full scale."""
    if volume <= 0:
        return wav
    chooser = chooser or random.Random()
    with wave.open(io.BytesIO(wav), "rb") as wav_file:
        params = wav_file.getparams()
        samples = array.array("h", wav_file.readframes(wav_file.getnframes()))
    if params.sampwidth != 2 or params.nchannels != 1:
        return wav  # not what Piper makes: leave it be
    rate = params.framerate
    for moment in click_times(text, seconds):
        moment += chooser.uniform(-TIMING_SPREAD, TIMING_SPREAD)
        start = max(0, round(moment * rate))
        loudness = volume * FULL_SCALE * (1 + chooser.uniform(-LOUDNESS_SPREAD, LOUDNESS_SPREAD))
        for offset, level in enumerate(click(rate, chooser)):
            position = start + offset
            if position >= len(samples):
                break
            samples[position] = max(-FULL_SCALE, min(FULL_SCALE, samples[position] + round(level * loudness)))
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav_file:
        wav_file.setparams(params)
        wav_file.writeframes(samples.tobytes())
    return buffer.getvalue()


class Keystrokes:
    """Clicks for a sentence, but only while the bubble is there to type it."""

    def __init__(self, volume: float, typing: Callable[[], bool]) -> None:
        self._volume = volume
        self._typing = typing

    def add(self, wav: bytes, text: str, seconds: float) -> bytes:
        if not self._typing():
            return wav
        return with_keystrokes(wav, text, seconds, self._volume)
