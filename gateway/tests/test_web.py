import base64
import json

import pytest

from torgo_gateway.answering import AnswerFailed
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


def ask(ears=None, brain=None, body=b"RIFF"):
    app = create_app(ears or FakeEars(), brain or FakeBrain(), FakeVoice())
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


def test_health():
    app = create_app(FakeEars(), FakeBrain(), FakeVoice())
    assert app.test_client().get("/healthz").get_data(as_text=True) == "ok"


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
