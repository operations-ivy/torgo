"""The HTTP side: torgo posts its recording, the reply streams back by sentence.

POST /ask with the WAV as the body. The response is one JSON object a line:
  {"heard": "what Whisper heard"}
  {"say": "a sentence", "audio": "<base64 WAV>", "ms": 1830}   (one a sentence)
  {"done": true}
When it hears nothing, it says so: {"heard": ""}, one "say" line for MISSED
marked "missed": true, then {"done": true}.
Or, if something fails part way, {"error": "what went wrong"} as the last line.
torgo plays each sentence's audio as it arrives and sends its text to the bubble.

GET / is a page for setting the context fed to Claude with every question:
type it or load a file, then save. GET and PUT /context are its API (JSON,
{"text": ...}); an empty text clears it.
"""

import base64
import json
from collections.abc import Iterator
from typing import Protocol

from flask import Flask, Response, jsonify, request

from .answering import AnswerFailed
from .context import LARGEST, Context, ContextStore, TooLong
from .hearing import BadAudio
from .speaking import Speech, sentences

LARGEST_RECORDING = 4 * 1024 * 1024  # about two minutes at 16 kHz mono
# What torgo says when Whisper hears nothing in the recording.
MISSED = "Didn't catch that."


class Ears(Protocol):
    def hear(self, wav_bytes: bytes) -> str: ...


class Brain(Protocol):
    def answer(self, question: str) -> str: ...


class Voice(Protocol):
    def say(self, sentence: str) -> Speech: ...


def _line(message: dict[str, object]) -> str:
    return json.dumps(message) + "\n"


def reply(question: str, brain: Brain, voice: Voice) -> Iterator[str]:
    """The answer, one line a sentence, each spoken before the next is made."""
    try:
        answer = brain.answer(question)
    except AnswerFailed as error:
        yield _line({"error": str(error)})
        return
    for sentence in sentences(answer):
        yield _line(_spoken(voice.say(sentence)))
    yield _line({"done": True})


def missed(voice: Voice) -> Iterator[str]:
    """Nothing was heard: say so, marked as such."""
    yield _line({"heard": ""})
    yield _line({**_spoken(voice.say(MISSED)), "missed": True})
    yield _line({"done": True})


def _spoken(speech: Speech) -> dict[str, object]:
    return {"say": speech.text, "audio": base64.b64encode(speech.wav).decode(), "ms": speech.milliseconds}


def _error(message: str, status: int) -> tuple[Response, int]:
    return jsonify({"error": message}), status


def _described(context: Context) -> dict[str, object]:
    return {
        "text": context.text,
        "bytes": len(context.text.encode("utf-8")),
        "updated": context.updated.isoformat() if context.updated else None,
        "largest": LARGEST,
    }


def create_app(ears: Ears, brain: Brain, voice: Voice, context: ContextStore) -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = LARGEST_RECORDING

    @app.get("/")
    def page() -> Response:
        return app.send_static_file("index.html")

    @app.get("/context")
    def get_context() -> Response:
        return jsonify(_described(context.read()))

    @app.put("/context")
    def put_context() -> tuple[Response, int] | Response:
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or not isinstance(body.get("text"), str):
            return _error('send {"text": "..."}', 400)
        try:
            saved = context.write(body["text"])
        except TooLong as error:
            return _error(str(error), 413)
        return jsonify(_described(saved))

    @app.get("/health")
    def health() -> str:
        return "ok"

    @app.post("/ask")
    def ask() -> Response:
        try:
            heard = ears.hear(request.get_data())
        except BadAudio as error:
            return Response(_line({"error": str(error)}), status=400, mimetype="application/x-ndjson")
        if not heard:
            return Response(missed(voice), mimetype="application/x-ndjson")

        def stream() -> Iterator[str]:
            yield _line({"heard": heard})
            yield from reply(heard, brain, voice)

        return Response(stream(), mimetype="application/x-ndjson")

    return app
