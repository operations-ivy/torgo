import base64
import json

import pytest

from torgo_gateway.answering import AnswerFailed
from torgo_gateway.context import LARGEST, ContextStore
from torgo_gateway.hearing import BadAudio
from torgo_gateway.speaking import Speech
from torgo_gateway.web import MISSED, create_app


class FakeEars:
    def __init__(self, heard: str = "what's the tallest mountain?") -> None:
        self.heard = heard

    def hear(self, wav_bytes: bytes) -> str:
        if wav_bytes == b"bad":
            raise BadAudio("not a WAV file")
        return self.heard


class FakeBrain:
    def __init__(self, answer_text: str = "Everest. Obviously.") -> None:
        self.answer_text = answer_text

    def answer(self, question: str) -> str:
        return self.answer_text


class FailingBrain:
    def __init__(self, error: AnswerFailed) -> None:
        self.error = error

    def answer(self, question: str) -> str:
        raise self.error


class FakeVoice:
    def say(self, sentence: str) -> Speech:
        return Speech(sentence, sentence.encode(), 10 * len(sentence))


@pytest.fixture
def store(tmp_path):
    return ContextStore(tmp_path / "context.md")


@pytest.fixture
def client(store):
    return create_app(FakeEars(), FakeBrain(), FakeVoice(), store).test_client()


def ask(store, *, ears=None, brain=None, body=b"RIFF", record=None):
    app = create_app(ears or FakeEars(), brain or FakeBrain(), FakeVoice(), store, record or (lambda **fields: None))
    response = app.test_client().post("/ask", data=body)
    return response.status_code, [json.loads(line) for line in response.get_data(as_text=True).splitlines()]


def test_the_reply_streams_by_sentence(store):
    status, lines = ask(store)
    assert status == 200
    assert lines[0] == {"heard": "what's the tallest mountain?"}
    assert [line["say"] for line in lines[1:-1]] == ["Everest.", "Obviously."]
    assert base64.b64decode(lines[1]["audio"]) == b"Everest."
    assert lines[1]["ms"] == 80
    assert lines[-1] == {"done": True}


def test_silence_gets_told_it_wasnt_caught(store):
    status, lines = ask(store, ears=FakeEars(heard=""))
    assert status == 200
    heard, missed, done = lines
    assert heard == {"heard": ""}
    assert missed["say"] == MISSED
    assert missed["missed"] is True
    assert base64.b64decode(missed["audio"]) == MISSED.encode()
    assert done == {"done": True}


def test_bad_audio_is_refused(store):
    status, lines = ask(store, body=b"bad")
    assert status == 400
    assert "error" in lines[0]


def test_a_failed_answer_ends_with_an_error(store):
    status, lines = ask(store, brain=FailingBrain(AnswerFailed("no answer in 45 s")))
    assert status == 200  # the reply had started: the error is its last line
    assert lines[0]["heard"]
    assert lines[-1] == {"error": "no answer in 45 s"}


def test_health(client):
    assert client.get("/health").get_data(as_text=True) == "ok"


def test_the_page_is_served(client):
    page = client.get("/")
    assert page.status_code == 200
    assert b"torgo's context" in page.data


def test_the_context_is_saved_read_and_cleared(client, store):
    web = client
    assert web.get("/context").get_json()["text"] == ""
    saved = web.put("/context", json={"text": "  You're a master at dominoes.\r\n"}).get_json()
    assert saved["text"] == "You're a master at dominoes."
    assert saved["updated"]
    assert store.file().read_text() == "You're a master at dominoes.\n"
    assert web.get("/context").get_json()["text"] == "You're a master at dominoes."
    web.put("/context", json={"text": ""})
    assert store.file() is None


def test_a_context_too_long_is_refused(client, store):
    response = client.put("/context", json={"text": "x" * (LARGEST + 1)})
    assert response.status_code == 413
    assert store.file() is None


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"words": "hi"}, id="no text"),
        pytest.param({"text": 3}, id="text not a string"),
        pytest.param(None, id="no body"),
    ],
)
def test_a_malformed_context_is_refused(client, body):
    assert client.put("/context", json=body).status_code == 400


class Exchanges:
    """A recorder that keeps what it's given, for the tests to read."""

    def __init__(self) -> None:
        self.kept: list[dict[str, object]] = []

    def __call__(self, **fields: object) -> None:
        self.kept.append(fields)


def test_an_exchange_is_recorded_with_its_answer(store):
    exchanges = Exchanges()
    ask(store, body=b"R" * 64000, record=exchanges)
    (exchange,) = exchanges.kept
    assert exchange["heard"] == "what's the tallest mountain?"
    assert exchange["answer"] == "Everest. Obviously."
    assert exchange["recording_s"] == 2.0
    assert {"hear_ms", "answer_ms"} <= exchange.keys()


def test_a_failed_answer_is_recorded_with_its_error(store):
    class FailingBrain:
        def answer(self, question: str) -> str:
            raise AnswerFailed("no answer in 45 s")

    exchanges = Exchanges()
    ask(store, brain=FailingBrain(), record=exchanges)
    (exchange,) = exchanges.kept
    assert exchange["error"] == "no answer in 45 s"
    assert "answer" not in exchange


def test_a_missed_recording_is_recorded(store):
    exchanges = Exchanges()
    ask(store, ears=FakeEars(heard=""), record=exchanges)
    assert exchanges.kept[0]["missed"] is True


def test_bad_audio_is_recorded(store):
    exchanges = Exchanges()
    ask(store, body=b"bad", record=exchanges)
    assert exchanges.kept[0]["error"] == "not a WAV file"
