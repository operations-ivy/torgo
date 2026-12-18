import random

import pytest

from torgo.face import State
from torgo.mood import BLINK_SECONDS, ERROR_SECONDS, Mood


def started(**options):
    mood = Mood(chooser=random.Random(7), **options)
    mood.start(0.0)
    return mood


def test_it_starts_idle_with_the_led_off():
    mood = started()
    assert mood.state is State.IDLE
    assert mood.led() is None


def asked(mood, at=1.0):
    mood.button_down(at)
    mood.button_up(at + 1.0)
    return mood


def test_holding_the_button_listens_and_letting_go_thinks_until_the_answer():
    mood = started()
    mood.button_down(1.0)
    assert mood.state is State.LISTENING
    assert mood.led() is not None
    mood.button_up(2.0)
    assert mood.state is State.THINKING
    mood.update(60.0)
    assert mood.state is State.THINKING


def test_an_answer_speaks_then_idles():
    mood = asked(started())
    mood.speaking((0.2, 1.0, 0.5), 0.1, 3.0)
    assert mood.state is State.SPEAKING
    mood.speaking((0.4,), 0.1, 4.0)
    assert mood.state is State.SPEAKING
    mood.finished(5.0)
    assert mood.state is State.IDLE


def test_the_mouth_follows_the_sentence():
    mood = asked(started())
    mood.speaking((0.2, 1.0, 0.5), 0.1, 3.0)
    assert mood.level(3.0) == 0.2
    assert mood.level(3.15) == 1.0
    assert mood.level(3.25) == 0.5
    assert mood.level(3.5) == 0.0
    mood.finished(4.0)
    assert mood.level(4.0) == 0.0


def test_nothing_heard_looks_puzzled_while_it_says_so():
    mood = asked(started())
    mood.missed((0.3, 1.0), 0.1, 3.0)
    assert mood.state is State.PUZZLED
    assert mood.led() is not None
    assert mood.level(3.15) == 1.0
    mood.finished(4.0)
    assert mood.state is State.IDLE


def test_a_failure_shows_then_goes_back_to_idle():
    mood = asked(started())
    mood.failed(3.0)
    assert mood.state is State.ERROR
    mood.update(3.0 + ERROR_SECONDS - 0.01)
    assert mood.state is State.ERROR
    mood.update(3.0 + ERROR_SECONDS)
    assert mood.state is State.IDLE


@pytest.mark.parametrize(
    "news",
    [
        pytest.param(lambda mood: mood.speaking((1.0,), 0.1, 1.5), id="speaking"),
        pytest.param(lambda mood: mood.missed((1.0,), 0.1, 1.5), id="missed"),
        pytest.param(lambda mood: mood.finished(1.5), id="finished"),
        pytest.param(lambda mood: mood.failed(1.5), id="failed"),
    ],
)
def test_news_of_an_old_answer_doesnt_interrupt_a_new_question(news):
    mood = started()
    mood.button_down(1.0)
    news(mood)
    assert mood.state is State.LISTENING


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
