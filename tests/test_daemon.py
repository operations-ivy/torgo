import queue
import random

import pytest

from torgo import daemon, face
from torgo.conversation import Failed, Finished, Missed, Speaking
from torgo.face import State
from torgo.mood import Mood


class FakeDisplay:
    def __init__(self):
        self.button_events = queue.SimpleQueue()
        self.frames = []
        self.leds = []
        self.backlights = []

    def show(self, image):
        self.frames.append(image)

    def led(self, color):
        self.leds.append(color)

    def backlight(self, level):
        self.backlights.append(level)

    def close(self):
        pass


class FakeClock:
    """Time that moves only when the daemon pauses."""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def pause(self, seconds):
        self.now += seconds


def run_for(display, mood, frames, before_frame=None, talk=None):
    clock = FakeClock()
    count = 0

    def stopping():
        nonlocal count
        if before_frame:
            before_frame(count, display)
        count += 1
        return count > frames

    daemon.run(display, mood, face.Screen(), talk, stopping=stopping, clock=clock, pause=clock.pause)
    return clock


def test_it_draws_ten_frames_a_second():
    display = FakeDisplay()
    clock = run_for(display, Mood(chooser=random.Random(1)), frames=20)
    assert len(display.frames) == 20
    assert clock.now == pytest.approx(2.0)
    assert display.frames[0].size == (face.WIDTH, face.HEIGHT)


def test_the_button_reaches_the_mood():
    display = FakeDisplay()
    mood = Mood(chooser=random.Random(1))

    def press_at_frame_three(count, shown_on):
        if count == 3:
            shown_on.button_events.put(True)

    run_for(display, mood, frames=5, before_frame=press_at_frame_three)
    assert mood.state is State.LISTENING
    assert display.leds[-1] == mood.led()


def test_asleep_it_slows_to_two_frames_a_second():
    display = FakeDisplay()
    mood = Mood(sleep_after=0.0, chooser=random.Random(1))
    clock = run_for(display, mood, frames=4)
    assert mood.state is State.SLEEPING
    assert clock.now == pytest.approx(2.0)


def test_a_press_and_release_listens_then_thinks():
    display = FakeDisplay()
    mood = Mood(chooser=random.Random(1))

    def press_then_release(count, shown_on):
        if count == 2:
            shown_on.button_events.put(True)
        if count == 4:
            shown_on.button_events.put(False)

    run_for(display, mood, frames=6, before_frame=press_then_release)
    assert mood.state is State.THINKING


@pytest.mark.parametrize(
    "text",
    ["", "face: {}\n", "daemon:\n"],
    ids=["empty file", "no daemon section", "empty daemon section"],
)
def test_missing_settings_fall_back_to_defaults(tmp_path, text):
    path = tmp_path / "settings.yaml"
    path.write_text(text)
    assert daemon.load_settings(path).backlight == daemon.DaemonSettings().backlight


@pytest.mark.parametrize(
    "text",
    ["- a list\n", "daemon: [1, 2]\n", "daemon:\n  backlight: bright\n"],
    ids=["not a mapping", "daemon not a mapping", "wrong type"],
)
def test_bad_settings_are_refused(tmp_path, text):
    path = tmp_path / "settings.yaml"
    path.write_text(text)
    with pytest.raises(ValueError):
        daemon.load_settings(path)


def test_settings_load_from_yaml(tmp_path):
    path = tmp_path / "settings.yaml"
    path.write_text("daemon:\n  whisplay_runtime: /opt/whisplay\n  sleep_after_minutes: 2\n")
    settings = daemon.load_settings(path)
    assert str(settings.whisplay_runtime) == "/opt/whisplay"
    assert settings.sleep_after_minutes == 2.0
    assert settings.backlight == 80


class FakeTalk:
    def __init__(self):
        self.events = queue.SimpleQueue()
        self.presses = 0
        self.releases = []

    def press(self):
        self.presses += 1

    def release(self, held_for):
        self.releases.append(held_for)


def test_the_button_asks_and_the_answer_moves_the_face():
    display = FakeDisplay()
    mood = Mood(chooser=random.Random(1))
    talk = FakeTalk()
    states = []

    def script(count, shown_on):
        if count == 2:
            shown_on.button_events.put(True)
        if count == 7:
            shown_on.button_events.put(False)
        if count == 9:
            talk.events.put(Speaking("Hi.", (1.0,) * 10))
        if count == 12:
            talk.events.put(Finished())
        states.append(mood.state)

    run_for(display, mood, 14, script, talk=talk)
    assert talk.presses == 1
    assert talk.releases == [pytest.approx(0.5)]
    assert State.SPEAKING in states
    assert mood.state is State.IDLE


def test_a_failed_answer_shows_an_error():
    display = FakeDisplay()
    mood = Mood(chooser=random.Random(1))
    talk = FakeTalk()

    def script(count, shown_on):
        if count == 1:
            shown_on.button_events.put(True)
        if count == 6:
            shown_on.button_events.put(False)
        if count == 8:
            talk.events.put(Failed("no network"))

    run_for(display, mood, 10, script, talk=talk)
    assert mood.state is State.ERROR



def test_nothing_heard_looks_puzzled():
    display = FakeDisplay()
    mood = Mood(chooser=random.Random(1))
    talk = FakeTalk()

    def script(count, shown_on):
        if count == 1:
            shown_on.button_events.put(True)
        if count == 4:
            shown_on.button_events.put(False)
        if count == 6:
            talk.events.put(Missed((1.0,) * 10))

    run_for(display, mood, 8, script, talk=talk)
    assert mood.state is State.PUZZLED


def test_a_release_with_no_press_is_ignored():
    display = FakeDisplay()
    mood = Mood(chooser=random.Random(1))
    talk = FakeTalk()
    display.button_events.put(False)
    run_for(display, mood, 3, talk=talk)
    assert talk.releases == []
    assert mood.state is State.IDLE
