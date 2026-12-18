import base64
import io
import json
import math
import os
import threading
import time
import wave

import pytest

from torgo import conversation
from torgo.conversation import Conversation, Failed, Finished, Gateway, Missed, Speaking


def tone(seconds, loudness, rate=conversation.SAMPLE_RATE):
    """A 440 Hz tone, `loudness` of full scale, as 16-bit samples."""
    count = int(seconds * rate)
    return b"".join(
        int(loudness * 32767 * math.sin(2 * math.pi * 440 * index / rate)).to_bytes(2, "little", signed=True)
        for index in range(count)
    )


class FakeRecorder:
    def __init__(self):
        self.recording = False

    def start(self):
        self.recording = True

    def stop(self):
        self.recording = False
        return conversation.as_wav(tone(0.5, 0.3))


class FakeGateway:
    def __init__(self, lines, gate=None):
        self.lines = lines
        self.asked = []
        self.gate = gate

    def ask(self, wav):
        self.asked.append(wav)
        for line in self.lines:
            if self.gate:
                self.gate.wait(5)
            if isinstance(line, Exception):
                raise line
            yield line


class FakePlayer:
    def __init__(self):
        self.played = []
        self.stopped = 0

    def play(self, wav, cancelled):
        if not cancelled.is_set():
            self.played.append(wav)

    def stop(self):
        self.stopped += 1


def sentence(text, seconds=0.3):
    wav = conversation.as_wav(tone(seconds, 0.5))
    return {"say": text, "audio": base64.b64encode(wav).decode(), "ms": int(seconds * 1000)}


def drained(talk):
    events = []
    while not talk.events.empty():
        events.append(talk.events.get())
    return events


def talk_with(lines, gate=None):
    gateway = FakeGateway(lines, gate)
    player = FakePlayer()
    return Conversation(FakeRecorder(), gateway, player), gateway, player


def test_a_question_plays_each_sentence_then_finishes():
    lines = [{"heard": "hello"}, sentence("Hi."), sentence("Still here."), {"done": True}]
    talk, gateway, player = talk_with(lines)
    talk.press()
    talk.release(1.0)
    talk.wait(5)
    events = drained(talk)
    assert [type(event) for event in events] == [Speaking, Speaking, Finished]
    assert [event.text for event in events[:2]] == ["Hi.", "Still here."]
    assert len(player.played) == 2
    with wave.open(io.BytesIO(gateway.asked[0])) as sent:
        assert (sent.getframerate(), sent.getnchannels(), sent.getsampwidth()) == (16000, 1, 2)


def test_nothing_heard_is_said_so():
    talk, _, player = talk_with([{"heard": ""}, {**sentence("Didn't catch that."), "missed": True}, {"done": True}])
    talk.press()
    talk.release(0.5)
    talk.wait(5)
    missed, finished = drained(talk)
    assert isinstance(missed, Missed)
    assert missed.envelope
    assert finished == Finished()
    assert len(player.played) == 1


def test_a_bump_of_the_button_sends_nothing():
    talk, gateway, player = talk_with([sentence("Hi.")])
    talk.press()
    talk.release(conversation.SHORTEST_PRESS / 2)
    talk.wait(5)
    assert drained(talk) == [Finished()]
    assert gateway.asked == []


@pytest.mark.parametrize(
    "lines",
    [
        pytest.param([{"heard": "hello"}, {"error": "claude exited 1"}], id="the gateway's error"),
        pytest.param([OSError("network is unreachable")], id="no network"),
        pytest.param([{"say": "no audio"}], id="a bad line"),
    ],
)
def test_a_failure_is_reported(lines):
    talk, _, _ = talk_with(lines)
    talk.press()
    talk.release(1.0)
    talk.wait(5)
    events = drained(talk)
    assert len(events) == 1
    assert isinstance(events[0], Failed)


def test_a_new_press_cuts_off_the_answer():
    gate = threading.Event()
    talk, _, player = talk_with([sentence("One."), sentence("Two."), {"done": True}], gate)
    talk.press()
    talk.release(1.0)
    talk.press()  # before the gateway has said anything
    gate.set()
    talk.wait(5)
    assert drained(talk) == []
    assert player.played == []
    assert player.stopped == 2


def test_the_envelope_follows_loudness():
    wav = conversation.as_wav(tone(0.2, 0.1) + tone(0.2, 0.8) + bytes(2 * 1600))
    levels = conversation.envelope(wav)
    assert len(levels) == 5
    assert levels[2] == pytest.approx(1.0)
    assert levels[0] == pytest.approx(0.125, abs=0.02)
    assert levels[4] == 0.0


def test_silence_has_a_flat_envelope():
    assert conversation.envelope(conversation.as_wav(bytes(6400))) == (0.0, 0.0)


def test_the_gateway_client_reads_lines(monkeypatch):
    sent = {}

    def fake_urlopen(request, timeout):
        sent["url"], sent["body"], sent["timeout"] = request.full_url, request.data, timeout
        body = b"".join(json.dumps(line).encode() + b"\n" for line in [{"heard": "hi"}, {"done": True}])
        return io.BytesIO(body + b"\n")  # the blank last line is skipped

    monkeypatch.setattr(conversation.urllib.request, "urlopen", fake_urlopen)
    lines = list(Gateway("https://gateway.example/", timeout=7).ask(b"RIFF"))
    assert lines == [{"heard": "hi"}, {"done": True}]
    assert sent == {"url": "https://gateway.example/ask", "body": b"RIFF", "timeout": 7}



def fake_arecord(folder, monkeypatch, script):
    """Put an `arecord` on PATH that runs `script` instead of recording."""
    program = folder / "arecord"
    program.write_text(f"#!/bin/sh\n{script}\n")
    program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ['PATH']}")


def wait_for(marker):
    deadline = time.monotonic() + 5
    while not marker.exists():
        assert time.monotonic() < deadline, f"{marker.name} never appeared"
        time.sleep(0.01)


def test_stopping_the_recorder_keeps_its_complaint_out_of_the_log(tmp_path, monkeypatch, caplog, capfd):
    fake_arecord(tmp_path, monkeypatch, f"""
trap 'touch {tmp_path}/stopped; echo read error: Interrupted system call >&2; exit 1' TERM
touch {tmp_path}/ready
while :; do sleep 0.01; done""")
    recorder = conversation.Recorder("fake")
    recorder.start()
    wait_for(tmp_path / "ready")
    recorder.stop()
    assert (tmp_path / "stopped").exists()
    assert "Interrupted" not in caplog.text
    assert "Interrupted" not in capfd.readouterr().err


def test_a_recorder_that_quits_by_itself_is_logged(tmp_path, monkeypatch, caplog):
    fake_arecord(tmp_path, monkeypatch, f"""
echo audio open error: No such device >&2
touch {tmp_path}/ready
exit 1""")
    recorder = conversation.Recorder("fake")
    recorder.start()
    wait_for(tmp_path / "ready")
    time.sleep(0.05)
    recorder.stop()
    assert "arecord: audio open error: No such device" in caplog.text


class FakeKeystrokes:
    def __init__(self):
        self.asked = []

    def add(self, wav, text, seconds):
        self.asked.append((text, seconds))
        return b"clicked:" + wav


def test_keystrokes_dress_the_audio_but_not_the_mouth():
    keystrokes = FakeKeystrokes()
    player = FakePlayer()
    plain = talk_with([sentence("Hi.", 0.3), {"done": True}])
    talk = Conversation(FakeRecorder(), FakeGateway([sentence("Hi.", 0.3), {"done": True}]), player, keystrokes)
    for each in (plain[0], talk):
        each.press()
        each.release(1.0)
        each.wait(5)
    assert keystrokes.asked == [("Hi.", pytest.approx(0.3))]
    assert player.played[0] == b"clicked:" + plain[2].played[0]
    assert drained(talk)[0].envelope == drained(plain[0])[0].envelope
