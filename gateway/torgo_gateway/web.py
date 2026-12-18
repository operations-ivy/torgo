"""The HTTP side: torgo posts its recording, the reply streams back by sentence.

POST /ask with the WAV as the body. The response is one JSON object a line:
  {"heard": "what Whisper heard"}
  {"say": "a sentence", "audio": "<base64 WAV>", "ms": 1830}   (one a sentence)
  {"done": true}
or, if something fails part way, {"error": "what went wrong"} as the last line.
torgo plays each sentence's audio as it arrives and sends its text to the bubble.
"""

import base64
import json
from collections.abc import Iterator
from typing import Protocol

from flask import Flask, Response, request

from .answering import AnswerFailed
from .hearing import BadAudio
from .speaking import Speech, sentences

LARGEST_RECORDING = 4 * 1024 * 1024  # about two minutes at 16 kHz mono


class Ears(Protocol):
    def hear(self, wav_bytes: bytes) -> str: ...


class Brain(Protocol):
    def answer(self, question: str) -> str: ...


class Voice(Protocol):
    def say(self, sentence: str) -> Speech: ...


def _line(message: dict) -> str:
    return json.dumps(message) + "\n"


def reply(question: str, brain: Brain, voice: Voice) -> Iterator[str]:
    """The answer, one line a sentence, each spoken before the next is made."""
    try:
        answer = brain.answer(question)
    except AnswerFailed as error:
        yield _line({"error": str(error)})
        return
    for sentence in sentences(answer):
        speech = voice.say(sentence)
        yield _line({"say": speech.text, "audio": base64.b64encode(speech.wav).decode(), "ms": speech.milliseconds})
    yield _line({"done": True})


def create_app(ears: Ears, brain: Brain, voice: Voice) -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = LARGEST_RECORDING

    @app.get("/healthz")
    def healthz() -> str:
        return "ok"

    @app.post("/ask")
    def ask() -> Response:
        try:
            heard = ears.hear(request.get_data())
        except BadAudio as error:
            return Response(_line({"error": str(error)}), status=400, mimetype="application/x-ndjson")
        if not heard:
            return Response(_line({"heard": ""}) + _line({"done": True}), mimetype="application/x-ndjson")

        def stream() -> Iterator[str]:
            yield _line({"heard": heard})
            yield from reply(heard, brain, voice)

        return Response(stream(), mimetype="application/x-ndjson")

    return app
