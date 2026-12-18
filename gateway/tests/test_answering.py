import subprocess

import pytest

from torgo_gateway import answering
from torgo_gateway.answering import AnswerFailed, Brain, command


def test_the_command_has_no_tools_settings_or_sessions():
    argv = command("hi", model="haiku", persona="be brief")
    assert argv[:2] == ["claude", "-p"]
    assert argv[argv.index("--tools") + 1] == ""
    assert argv[argv.index("--setting-sources") + 1] == ""
    assert "--strict-mcp-config" in argv
    assert "--no-session-persistence" in argv
    assert argv[argv.index("--model") + 1] == "haiku"
    assert argv[-1] == "hi"


def test_a_context_goes_in_as_a_file(tmp_path):
    context = tmp_path / "context.md"
    argv = command("hi", model="haiku", persona="be brief", context=context)
    assert argv[argv.index("--append-system-prompt-file") + 1] == str(context)
    assert argv[-1] == "hi"
    assert "--append-system-prompt-file" not in command("hi", model="haiku", persona="be brief")


def finished(returncode=0, stdout="", stderr=""):
    return subprocess.CompletedProcess([], returncode, stdout, stderr)


def test_the_answer_is_stripped(monkeypatch):
    monkeypatch.setattr(answering.subprocess, "run", lambda *args, **kwargs: finished(stdout="  Everest.\n"))
    assert Brain().answer("tallest?") == "Everest."


def test_a_failed_run_says_why(monkeypatch):
    monkeypatch.setattr(answering.subprocess, "run", lambda *args, **kwargs: finished(1, stderr="Invalid token\n"))
    with pytest.raises(AnswerFailed, match="Invalid token"):
        Brain().answer("tallest?")


def test_a_timeout_is_a_failure(monkeypatch):
    def slow(*args, **kwargs):
        raise subprocess.TimeoutExpired("claude", 45)

    monkeypatch.setattr(answering.subprocess, "run", slow)
    with pytest.raises(AnswerFailed, match="no answer"):
        Brain().answer("tallest?")
