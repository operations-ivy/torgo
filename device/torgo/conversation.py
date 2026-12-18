"""torgo's half of a conversation: record while the button is held, send the
recording to the gateway, play the answer a sentence at a time.

The daemon calls `press()` and `release()` from its frame loop and must not
wait, so the work runs on threads; what the face should do comes back on
`events`: `Speaking` as each sentence starts to play, then `Finished`, or
`Failed`; `Missed` when the gateway heard nothing and says so. A press
while torgo is still answering cuts the answer off, and nothing from the old
answer reaches `events` after that.

Only the standard library and ALSA's `arecord` and `aplay`, so it runs on
Raspberry Pi OS's own Python.
"""

import array
import base64
import io
import itertools
import json
import logging
import math
import queue
import subprocess
import threading
import urllib.request
import wave
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Protocol

log = logging.getLogger("torgo")

# What the gateway hears: 16 kHz, mono, 16-bit, as it was built for.
SAMPLE_RATE = 16000
SAMPLE_WIDTH = 2
# A press shorter than this is a bump, not a question; nothing is sent.
# Anything longer goes, and if nothing was said the gateway says so.
SHORTEST_PRESS = 0.15
# The mouth follows the voice's loudness in steps this long, in seconds.
ENVELOPE_STEP = 0.1


@dataclass(frozen=True)
class Speaking:
    """A sentence starts to play: its words, and its loudness each step (0 to 1)."""

    text: str
    envelope: tuple[float, ...]


@dataclass(frozen=True)
class Missed:
    """The gateway heard nothing; its "didn't catch that" starts to play."""

    text: str
    envelope: tuple[float, ...]


@dataclass(frozen=True)
class Finished:
    """torgo is done: the answer has played, or there was nothing to send."""


@dataclass(frozen=True)
class Failed:
    reason: str


Event = Speaking | Missed | Finished | Failed


class GatewayError(Exception):
    """The gateway answered, but with an error."""


def as_wav(pcm: bytes, rate: int = SAMPLE_RATE) -> bytes:
    """Raw 16-bit mono samples as a WAV file."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(SAMPLE_WIDTH)
        wav_file.setframerate(rate)
        wav_file.writeframes(pcm)
    return buffer.getvalue()


def envelope(wav: bytes, step: float = ENVELOPE_STEP) -> tuple[float, ...]:
    """How loud a 16-bit mono WAV is each `step` seconds, scaled so its loudest
    step is 1. Silence stays 0."""
    with wave.open(io.BytesIO(wav), "rb") as wav_file:
        if wav_file.getsampwidth() != SAMPLE_WIDTH or wav_file.getnchannels() != 1:
            raise ValueError("expected 16-bit mono audio")
        per_step = max(1, round(wav_file.getframerate() * step))
        samples = array.array("h", wav_file.readframes(wav_file.getnframes()))
    loudness = [
        math.sqrt(sum(sample * sample for sample in chunk) / len(chunk))
        for chunk in itertools.batched(samples, per_step)
    ]
    loudest = max(loudness, default=0.0)
    if not loudest:
        return tuple(0.0 for _ in loudness)
    return tuple(value / loudest for value in loudness)


class Recorder:
    """The mic, through `arecord`, from `start()` until `stop()`."""

    def __init__(self, device: str) -> None:
        self._device = device
        self._process: subprocess.Popen[bytes] | None = None
        self._reader: threading.Thread | None = None
        self._pcm = b""

    def start(self) -> None:
        if self._process:
            self.stop()
        self._pcm = b""
        self._process = subprocess.Popen(
            ["arecord", "-q", "-D", self._device, "-f", "S16_LE", "-r", str(SAMPLE_RATE), "-c", "1", "-t", "raw"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        # Read as it records: a pipe holds about two seconds before arecord stalls.
        self._reader = threading.Thread(target=self._read, args=(self._process,), daemon=True)
        self._reader.start()

    def stop(self) -> bytes:
        """Stop recording; the recording as a WAV."""
        if not self._process:
            return as_wav(b"")
        # Stopping arecord mid-read makes it complain ("Interrupted system
        # call"): that's us, not news. If it had already quit, it's real.
        quit_early = self._process.poll() is not None
        self._process.terminate()
        self._process.wait()
        if self._reader:
            self._reader.join()
        complaint = b""
        if self._process.stderr:
            complaint = self._process.stderr.read().strip()
            self._process.stderr.close()
        if quit_early and complaint:
            log.warning("arecord: %s", complaint.decode(errors="replace"))
        self._process = None
        self._reader = None
        return as_wav(self._pcm)

    def _read(self, process: subprocess.Popen[bytes]) -> None:
        if process.stdout:
            with process.stdout:
                self._pcm = process.stdout.read()


class Player:
    """The speaker, through `aplay`. `stop()` cuts off what's playing, from any thread."""

    def __init__(self, device: str) -> None:
        self._device = device
        self._lock = threading.Lock()
        self._process: subprocess.Popen[bytes] | None = None

    def play(self, wav: bytes, cancelled: threading.Event) -> None:
        with self._lock:
            if cancelled.is_set():
                return
            process = self._process = subprocess.Popen(
                ["aplay", "-q", "-D", self._device, "-"], stdin=subprocess.PIPE
            )
        try:
            process.communicate(wav)
        except BrokenPipeError:
            pass  # stopped while it was still being fed
        finally:
            with self._lock:
                self._process = None

    def stop(self) -> None:
        with self._lock:
            if self._process:
                self._process.terminate()


class Gateway:
    """The gateway on bricktop: a recording in, the answer's lines out."""

    def __init__(self, url: str, timeout: float = 60.0) -> None:
        self._url = url.rstrip("/")
        self._timeout = timeout

    def ask(self, wav: bytes) -> Iterator[dict]:
        request = urllib.request.Request(f"{self._url}/ask", data=wav, headers={"Content-Type": "audio/wav"})
        with urllib.request.urlopen(request, timeout=self._timeout) as response:
            for line in response:
                if line.strip():
                    yield json.loads(line)


class Microphone(Protocol):
    def start(self) -> None: ...
    def stop(self) -> bytes: ...


class Speaker(Protocol):
    def play(self, wav: bytes, cancelled: threading.Event) -> None: ...
    def stop(self) -> None: ...


class Asker(Protocol):
    def ask(self, wav: bytes) -> Iterator[dict]: ...


class Dresser(Protocol):
    def add(self, wav: bytes, text: str, seconds: float) -> bytes: ...


class Conversation:
    """One question at a time: the button's press and release in, the face's news out on `events`.

    `keystrokes`, if given, adds to each sentence's audio before it plays
    (`keystrokes.py`: clicks in time with the speech bubble's typing)."""

    def __init__(
        self, recorder: Microphone, gateway: Asker, player: Speaker, keystrokes: Dresser | None = None
    ) -> None:
        self._recorder = recorder
        self._gateway = gateway
        self._player = player
        self._keystrokes = keystrokes
        self.events: queue.SimpleQueue[Event] = queue.SimpleQueue()
        # Held while an event is sent or an answer is cut off, so that
        # nothing from a cut-off answer slips onto `events` afterwards.
        self._lock = threading.Lock()
        self._cancelled = threading.Event()
        self._worker: threading.Thread | None = None

    def press(self) -> None:
        """The button is down: cut off any answer and start recording."""
        with self._lock:
            self._cancelled.set()
        self._player.stop()
        self._recorder.start()

    def release(self, held_for: float) -> None:
        """The button is up after `held_for` seconds: send what was said."""
        recording = self._recorder.stop()
        cancelled = threading.Event()
        with self._lock:
            self._cancelled = cancelled
        if held_for < SHORTEST_PRESS:
            self._send(Finished(), cancelled)
            return
        self._worker = threading.Thread(target=self._answer, args=(recording, cancelled), daemon=True)
        self._worker.start()

    def wait(self, timeout: float | None = None) -> None:
        """For tests and shutdown: until the current answer is done."""
        if self._worker:
            self._worker.join(timeout)

    def _answer(self, recording: bytes, cancelled: threading.Event) -> None:
        try:
            for message in self._gateway.ask(recording):
                if cancelled.is_set():
                    return
                if "heard" in message:
                    log.info("heard: %s", message["heard"])
                elif "say" in message:
                    wav = base64.b64decode(message["audio"])
                    loudness = envelope(wav)
                    if self._keystrokes is not None:
                        # Before the event goes, so the bubble's typing and the clicks
                        # start together; the mouth follows the voice alone, measured first.
                        wav = self._keystrokes.add(wav, message["say"], len(loudness) * ENVELOPE_STEP)
                    if message.get("missed"):
                        event = Missed(message["say"], loudness)
                    else:
                        event = Speaking(message["say"], loudness)
                    self._send(event, cancelled)
                    log.info("say: %s", message["say"])
                    self._player.play(wav, cancelled)
                elif "error" in message:
                    raise GatewayError(message["error"])
                elif message.get("done"):
                    break
        except (OSError, ValueError, KeyError, GatewayError) as error:
            # OSError: the network (URLError, timeouts) and aplay. ValueError: a line
            # that isn't JSON or audio that isn't base64. KeyError: a line missing a field.
            log.warning("no answer: %s", error)
            self._send(Failed(str(error)), cancelled)
            return
        self._send(Finished(), cancelled)

    def _send(self, event: Event, cancelled: threading.Event) -> None:
        with self._lock:
            if not cancelled.is_set():
                self.events.put(event)
