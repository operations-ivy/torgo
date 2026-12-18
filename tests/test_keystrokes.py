import array
import io
import random
import wave

import pytest

from torgo import conversation
from torgo.keystrokes import CLICK_SECONDS, PITCH, Keystrokes, click, click_times, with_keystrokes

RATE = 22050  # Piper's, not the recorder's: the clicks follow the audio's own rate


def silence(seconds, rate=RATE):
    return conversation.as_wav(bytes(2 * int(seconds * rate)), rate)


def samples_of(wav):
    with wave.open(io.BytesIO(wav)) as wav_file:
        return wav_file.getframerate(), array.array("h", wav_file.readframes(wav_file.getnframes()))


def test_a_click_per_character_but_not_spaces_in_time_with_the_typing():
    assert click_times("ab c", 2.0) == [0.5, 1.0, 2.0]
    assert click_times("café", 1.0) == [0.25, 0.5, 0.75, 1.0]  # as the bubble shows it
    assert click_times("", 1.0) == []
    assert click_times("hi", 0) == []


def test_a_click_is_short_and_falls_away():
    sound = click(RATE, random.Random(1))
    assert len(sound) == round(RATE * CLICK_SECONDS / PITCH)
    assert max(abs(level) for level in sound) <= 1
    head = max(abs(level) for level in sound[:20])
    tail = max(abs(level) for level in sound[-20:])
    assert tail < head / 10


def test_clicks_land_where_the_characters_appear():
    wav = with_keystrokes(silence(1.0), "a b", 1.0, 0.04, random.Random(2))
    rate, samples = samples_of(wav)
    assert rate == RATE and len(samples) == RATE  # same audio, same length
    heard = [index / rate for index, level in enumerate(samples) if level]

    def near(moment):
        return [when for when in heard if abs(when - moment) < 0.03]

    assert near(1 / 3) and near(1.0) and not near(2 / 3)  # the space is silent
    assert max(abs(level) for level in samples) <= 0.04 * 32767 * 1.4  # soft


def test_clicks_add_to_the_voice_and_never_clip():
    loud = conversation.as_wav(array.array("h", [32000] * RATE).tobytes(), RATE)
    rate, samples = samples_of(with_keystrokes(loud, "x" * 50, 1.0, 0.5, random.Random(3)))
    assert max(samples) <= 32767 and min(samples) >= -32768


def test_volume_zero_leaves_the_audio_alone():
    wav = silence(0.5)
    assert with_keystrokes(wav, "hello", 0.5, 0) is wav


def test_no_bubble_no_clicks():
    wav = silence(0.5)
    there = [False]
    keystrokes = Keystrokes(0.04, typing=lambda: there[0])
    assert keystrokes.add(wav, "hello", 0.5) is wav
    there[0] = True
    assert keystrokes.add(wav, "hello", 0.5) != wav


@pytest.mark.parametrize("width, channels", [(1, 1), (2, 2)])
def test_audio_it_doesnt_know_is_left_alone(width, channels):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav_file:
        wav_file.setsampwidth(width)
        wav_file.setnchannels(channels)
        wav_file.setframerate(RATE)
        wav_file.writeframes(bytes(width * channels * 100))
    wav = buffer.getvalue()
    assert with_keystrokes(wav, "hi", 0.1, 0.04) is wav


def crossings(sound):
    return sum(1 for before, after in zip(sound, sound[1:]) if (before < 0) != (after < 0)) / len(sound)


def test_an_octave_down_crosses_zero_half_as_often():
    chooser = random.Random(4)
    plain = sum(crossings(click(RATE, chooser, pitch=1.0)) for _ in range(200)) / 200
    lower = sum(crossings(click(RATE, chooser, pitch=0.5)) for _ in range(200)) / 200
    assert lower == pytest.approx(plain / 2, rel=0.2)
