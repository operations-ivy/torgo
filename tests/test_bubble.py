import json
import os
import socket
import time

import pytest

from torgo import bubble as link
from torgo.bubble import Bubble, ascii_text


def wait_for(condition, seconds=3.0):
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.01)


class FakePort:
    """The bubble's end of a socket pair; torgo gets the other end as its port."""

    def __init__(self):
        self.torgo_end, self.board_end = socket.socketpair()
        self.board_end.settimeout(3)
        self.received = b""

    def opener(self):
        return self.torgo_end.detach()

    def tell(self, message):
        self.board_end.sendall((json.dumps(message) + "\n").encode())

    def lines(self):
        """Every line torgo has sent so far."""
        return [json.loads(line) for line in self.received.splitlines() if line]

    def wait_for_line(self, message):
        while message not in self.lines():
            self.received += self.board_end.recv(4096)  # times out after 3 s


@pytest.fixture
def started():
    bubbles = []

    def start(opener, **settings):
        settings.setdefault("flashing", lambda: False)
        bubble = Bubble(opener=opener, retry_every=0.05, **settings)
        bubble.start()
        bubbles.append(bubble)
        return bubble

    yield start
    for bubble in bubbles:
        bubble.stop()


def test_text_is_folded_to_ascii():
    assert ascii_text("It’s “fine” — café…") == 'It\'s "fine" - cafe...'
    assert ascii_text("snow ☃ man") == "snow  man"


def test_no_bubble_is_fine(started):
    asked = []

    def nothing_there():
        asked.append(True)
        return None

    bubble = started(nothing_there)
    wait_for(lambda: len(asked) >= 3)  # it keeps looking
    now = time.monotonic()
    assert not bubble.connected(now)
    bubble.say("hello", 1.0)  # dropped, not raised
    bubble.clear()
    bubble.show("idle", 80, now)


def test_a_port_that_wont_open_is_logged_once(started, caplog):
    attempts = []

    def broken():
        attempts.append(True)
        raise OSError("permission denied")

    started(broken)
    wait_for(lambda: len(attempts) >= 3)
    assert caplog.text.count("can't open it") == 1


def test_plugged_in_it_says_hello_and_its_touches_arrive(started):
    port = FakePort()
    bubble = started(port.opener)
    port.wait_for_line({"hello": True})
    assert not bubble.connected(time.monotonic())  # not until it answers

    port.tell({"hello": {"firmware": "0.1.0", "has": ["screen", "touch"]}})
    wait_for(lambda: bubble.connected(time.monotonic()))
    port.tell({"touch": "down"})
    port.tell({"touch": "up"})
    assert bubble.touches.get(timeout=3) is True
    assert bubble.touches.get(timeout=3) is False


def test_it_types_sentences_and_shows_the_state(started):
    port = FakePort()
    bubble = started(port.opener)
    port.wait_for_line({"hello": True})
    bubble.say("Paris—of course.", 1.25)
    port.wait_for_line({"bubble": "Paris-of course.", "ms": 1250})
    bubble.show("thinking", 80, 10.0)
    port.wait_for_line({"state": "thinking", "backlight": 80, "rotation": 1})
    port.wait_for_line({"beat": 1})


def test_the_status_goes_only_when_it_changes(started):
    port = FakePort()
    bubble = started(port.opener)
    port.wait_for_line({"hello": True})
    for now in (10.0, 10.1, 10.2):
        bubble.show("idle", 80, now)
    bubble.show("listening", 80, 10.3)
    port.wait_for_line({"state": "listening", "backlight": 80, "rotation": 1})
    statuses = [line for line in port.lines() if "state" in line]
    assert statuses == [
        {"state": "idle", "backlight": 80, "rotation": 1},
        {"state": "listening", "backlight": 80, "rotation": 1},
    ]
    assert [line for line in port.lines() if "beat" in line] == [{"beat": 1}]  # every 2 s


def test_unplugged_it_carries_on_and_plugs_back_in(started):
    ports = [FakePort(), FakePort()]
    opened = []

    def opener():
        if len(opened) >= len(ports):
            return None
        port = ports[len(opened)]
        opened.append(port)
        return port.opener()

    bubble = started(opener)
    ports[0].wait_for_line({"hello": True})
    ports[0].tell({"beat": 1})
    wait_for(lambda: bubble.connected(time.monotonic()))
    ports[0].board_end.close()  # unplugged
    wait_for(lambda: not bubble.connected(time.monotonic()))
    ports[1].wait_for_line({"hello": True})  # and found again
    ports[1].tell({"beat": 1})
    wait_for(lambda: bubble.connected(time.monotonic()))


def test_silence_means_its_gone(started):
    port = FakePort()
    now = [100.0]
    bubble = started(port.opener, clock=lambda: now[0])
    port.wait_for_line({"hello": True})
    port.tell({"beat": 1})
    wait_for(lambda: bubble.connected(now[0]))
    assert not bubble.connected(now[0] + link.LINK_LOST)


def test_noise_and_half_lines_are_ignored(started):
    port = FakePort()
    bubble = started(port.opener)
    port.wait_for_line({"hello": True})
    port.board_end.sendall(b"ESP-ROM:esp32c6 boot chatter\n[1, 2]\n{\"touch\": \"do")
    port.board_end.sendall(b"wn\"}\n")
    assert bubble.touches.get(timeout=3) is True


def test_while_its_flashed_the_port_is_let_go(started):
    ports = [FakePort(), FakePort()]
    opened = []
    flashing = [False]

    def opener():
        port = ports[len(opened)]
        opened.append(port)
        return port.opener()

    bubble = started(opener, flashing=lambda: flashing[0])
    ports[0].wait_for_line({"hello": True})
    ports[0].tell({"beat": 1})
    wait_for(lambda: bubble.connected(time.monotonic()))
    flashing[0] = True
    wait_for(lambda: not bubble.connected(time.monotonic()))
    ports[0].board_end.settimeout(3)
    assert ports[0].board_end.recv(4096) == b""  # torgo closed its end
    assert len(opened) == 1  # and doesn't open it again while it's flashed
    flashing[0] = False
    ports[1].wait_for_line({"hello": True})


def test_a_stale_flashing_marker_is_ignored(tmp_path):
    marker = tmp_path / "bubble-flashing"
    assert not link.being_flashed(marker)
    marker.touch()
    assert link.being_flashed(marker)
    old = time.time() - link.FLASHING_STALE - 1
    os.utime(marker, (old, old))
    assert not link.being_flashed(marker)
