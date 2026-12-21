import queue
import random

import pytest

from torgo import daemon, face
from torgo.power import Action, PowerMenu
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


def run_for(display, mood, frames, before_frame=None, talk=None, bubble=None, power=None):
    clock = FakeClock()
    count = 0

    def stopping():
        nonlocal count
        if before_frame:
            before_frame(count, display)
        count += 1
        return count > frames

    daemon.run(display, mood, face.Screen(), talk, bubble, power, stopping=stopping, clock=clock, pause=clock.pause)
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
    assert settings.bubble_rotation == 1
    assert settings.keystroke_volume == 8


def test_the_bubbles_rotation_is_a_quarter_turn_count(tmp_path):
    path = tmp_path / "settings.yaml"
    path.write_text("daemon:\n  bubble_rotation: 7\n")
    assert daemon.load_settings(path).bubble_rotation == 3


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
            talk.events.put(Missed("Didn't catch that.", (1.0,) * 10))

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


class FakeBubble:
    def __init__(self, connected=True):
        self.touches = queue.SimpleQueue()
        self.choices = queue.SimpleQueue()
        self.is_connected = connected
        self.menus = []
        self.said = []
        self.clears = 0
        self.shown = []

    def connected(self, now):
        return self.is_connected

    def say(self, text, seconds):
        self.said.append((text, seconds))

    def clear(self):
        self.clears += 1

    def menu(self, items):
        self.menus.append(items)

    def show(self, state, backlight, now, battery=None):
        self.shown.append((state, backlight))
        self.battery = battery


def test_with_the_bubble_a_touch_is_the_button():
    display, talk, bubble = FakeDisplay(), FakeTalk(), FakeBubble()
    mood = Mood(chooser=random.Random(1))

    def script(count, shown_on):
        if count == 2:
            shown_on.button_events.put(True)  # ignored while the bubble's there
        if count == 3:
            bubble.touches.put(True)
        if count == 8:
            bubble.touches.put(False)

    run_for(display, mood, frames=10, before_frame=script, talk=talk, bubble=bubble)
    assert talk.presses == 1
    assert talk.releases == [pytest.approx(0.5)]
    assert bubble.clears == 1
    assert mood.state is State.THINKING
    assert bubble.shown[-1] == ("thinking", mood.backlight())


def test_without_the_bubble_the_button_still_works():
    display, talk, bubble = FakeDisplay(), FakeTalk(), FakeBubble(connected=False)
    mood = Mood(chooser=random.Random(1))

    def script(count, shown_on):
        if count == 2:
            bubble.touches.put(True)  # a stale touch from before it went: ignored
            shown_on.button_events.put(True)
        if count == 6:
            shown_on.button_events.put(False)

    run_for(display, mood, frames=8, before_frame=script, talk=talk, bubble=bubble)
    assert (talk.presses, talk.releases) == (1, [pytest.approx(0.4)])
    assert mood.state is State.THINKING


def test_the_bubble_going_mid_press_ends_the_press():
    display, talk, bubble = FakeDisplay(), FakeTalk(), FakeBubble()
    mood = Mood(chooser=random.Random(1))

    def script(count, shown_on):
        if count == 2:
            bubble.touches.put(True)
        if count == 5:
            bubble.is_connected = False  # unplugged with the finger still down

    run_for(display, mood, frames=8, before_frame=script, talk=talk, bubble=bubble)
    assert (talk.presses, talk.releases) == (1, [pytest.approx(0.3)])
    assert mood.state is State.THINKING


def test_each_sentence_goes_to_the_bubble():
    display, talk, bubble = FakeDisplay(), FakeTalk(), FakeBubble()
    mood = Mood(chooser=random.Random(1))

    def script(count, shown_on):
        if count == 1:
            bubble.touches.put(True)
        if count == 3:
            bubble.touches.put(False)
        if count == 5:
            talk.events.put(Speaking("Paris.", (0.5,) * 12))
        if count == 6:
            talk.events.put(Missed("Didn't catch that.", (0.5,) * 8))

    run_for(display, mood, frames=8, before_frame=script, talk=talk, bubble=bubble)
    assert bubble.said == [("Paris.", pytest.approx(1.2)), ("Didn't catch that.", pytest.approx(0.8))]


def test_three_taps_on_the_bubble_open_the_power_menu():
    display, talk, bubble = FakeDisplay(), FakeTalk(), FakeBubble()
    done = []
    power = PowerMenu(show=bubble.menu, act=done.append)
    mood = Mood(chooser=random.Random(1))

    def script(count, shown_on):
        if count in (2, 4, 6):
            bubble.touches.put(True)
        if count in (3, 5, 7):
            bubble.touches.put(False)
        if count == 9:  # POWER OFF: a touch, and the band it landed in
            bubble.touches.put(True)
            bubble.choices.put(0)
        if count == 10:
            bubble.touches.put(False)
        if count == 12:  # and again, to confirm
            bubble.touches.put(True)
            bubble.choices.put(0)

    run_for(display, mood, frames=14, before_frame=script, talk=talk, bubble=bubble, power=power)
    assert bubble.menus[0] == ["POWER OFF", "RESTART"]
    assert done == [Action.POWER_OFF]
    # The taps were too short to ask anything, and the menu's touches never talked.
    assert talk.presses == 3
    assert all(held < 0.15 for held in talk.releases)
