import base64
import json
from pathlib import Path

import pytest

from torgo_gateway.answering import AnswerFailed
from torgo_gateway.context import LARGEST, ContextStore
from torgo_gateway.hearing import BadAudio
from torgo_gateway.speaking import Speech, sentences
from torgo_gateway.web import create_app


class FakeEars:
    def __init__(self, heard="what's the tallest mountain?"):
        self.heard = heard

    def hear(self, wav_bytes):
        if wav_bytes == b"bad":
            raise BadAudio("not a WAV file")
        return self.heard


class FakeBrain:
    def __init__(self, answer="Everest. Obviously."):
        self.reply = answer

    def answer(self, question):
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


class FakeVoice:
    def say(self, sentence):
        return Speech(sentence, sentence.encode(), 10 * len(sentence))


@pytest.fixture
def store(tmp_path):
    return ContextStore(tmp_path / "context.md")


def ask(ears=None, brain=None, body=b"RIFF", store=None):
    app = create_app(ears or FakeEars(), brain or FakeBrain(), FakeVoice(), store or ContextStore(Path("/nonexistent/context.md")))
    response = app.test_client().post("/ask", data=body)
    return response.status_code, [json.loads(line) for line in response.get_data(as_text=True).splitlines()]


def test_the_reply_streams_by_sentence():
    status, lines = ask()
    assert status == 200
    assert lines[0] == {"heard": "what's the tallest mountain?"}
    assert [line["say"] for line in lines[1:-1]] == ["Everest.", "Obviously."]
    assert base64.b64decode(lines[1]["audio"]) == b"Everest."
    assert lines[1]["ms"] == 80
    assert lines[-1] == {"done": True}


def test_silence_gets_no_answer():
    status, lines = ask(ears=FakeEars(heard=""))
    assert lines == [{"heard": ""}, {"done": True}]


def test_bad_audio_is_refused():
    status, lines = ask(body=b"bad")
    assert status == 400
    assert "error" in lines[0]


def test_a_failed_answer_ends_with_an_error():
    status, lines = ask(brain=FakeBrain(AnswerFailed("no answer in 45 s")))
    assert lines[0]["heard"]
    assert lines[-1] == {"error": "no answer in 45 s"}


def client(store):
    return create_app(FakeEars(), FakeBrain(), FakeVoice(), store).test_client()


def test_health(store):
    assert client(store).get("/healthz").get_data(as_text=True) == "ok"


def test_the_page_is_served(store):
    page = client(store).get("/")
    assert page.status_code == 200
    assert b"torgo's context" in page.data


def test_the_context_is_saved_read_and_cleared(store):
    web = client(store)
    assert web.get("/context").get_json()["text"] == ""
    saved = web.put("/context", json={"text": "  You're a master at dominoes.\r\n"}).get_json()
    assert saved["text"] == "You're a master at dominoes."
    assert saved["updated"]
    assert store.file().read_text() == "You're a master at dominoes.\n"
    assert web.get("/context").get_json()["text"] == "You're a master at dominoes."
    web.put("/context", json={"text": ""})
    assert store.file() is None


def test_a_context_too_long_is_refused(store):
    response = client(store).put("/context", json={"text": "x" * (LARGEST + 1)})
    assert response.status_code == 413
    assert store.file() is None


@pytest.mark.parametrize("body", [{"words": "hi"}, {"text": 3}, None])
def test_a_malformed_context_is_refused(store, body):
    assert client(store).put("/context", json=body).status_code == 400


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Everest. Obviously.", ["Everest.", "Obviously."]),
        ('He said "no." Then left!', ['He said "no."', "Then left!"]),
        ("It's 8.8 kilometres tall", ["It's 8.8 kilometres tall"]),
        ("  ", []),
    ],
)
def test_sentences(text, expected):
    assert sentences(text) == expected
