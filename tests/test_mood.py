import random

import pytest

from torgo.face import State
from torgo.mood import BLINK_SECONDS, THINKING_SECONDS, Mood


def started(**options):
    mood = Mood(chooser=random.Random(7), **options)
    mood.start(0.0)
    return mood


def test_it_starts_idle_with_the_led_off():
    mood = started()
    assert mood.state is State.IDLE
    assert mood.led() is None


def test_holding_the_button_listens_and_letting_go_thinks_then_idles():
    mood = started()
    mood.button_down(1.0)
    assert mood.state is State.LISTENING
    assert mood.led() is not None
    mood.button_up(2.0)
    assert mood.state is State.THINKING
    mood.update(2.0 + THINKING_SECONDS - 0.01)
    assert mood.state is State.THINKING
    mood.update(2.0 + THINKING_SECONDS)
    assert mood.state is State.IDLE


def test_it_sleeps_when_left_alone_and_the_button_wakes_it():
    mood = started(sleep_after=60.0, awake_backlight=80, asleep_backlight=10)
    mood.update(59.0)
    assert mood.state is State.IDLE
    mood.update(60.0)
    assert mood.state is State.SLEEPING
    assert mood.backlight() == 10
    mood.button_down(61.0)
    assert mood.state is State.LISTENING
    assert mood.backlight() == 80


def test_eyes_blink_only_where_they_show():
    mood = started()
    mood.button_down(0.0)
    blinks = 0
    for step in range(200):
        now = step * 0.05
        mood.update(now)
        blinks += int(mood.blinking(now))
    assert blinks > 0
    mood.button_up(10.0)
    mood.update(10.0)
    assert mood.state is State.THINKING
    assert not mood.blinking(10.0)


def test_a_blink_is_short():
    mood = started()
    mood.button_down(0.0)
    for step in range(2000):
        now = step * 0.01
        mood.update(now)
        if mood.blinking(now):
            break
    else:
        pytest.fail("no blink in 20 seconds")
    assert not mood.blinking(now + BLINK_SECONDS + 0.01)
