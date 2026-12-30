import subprocess

import pytest

from torgo_gateway import answering
from torgo_gateway.answering import AnswerFailed, Brain, Exchange, Memory, command, homelab_config, prompt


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


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_memory_keeps_the_last_few_turns():
    memory = Memory(turns=2, clock=Clock())
    for number in range(3):
        memory.remember(f"q{number}", f"a{number}")
    assert [exchange.question for exchange in memory.recent()] == ["q1", "q2"]


def test_memory_forgets_after_its_minutes():
    clock = Clock()
    memory = Memory(minutes=5, clock=clock)
    memory.remember("which host?", "brick2000")
    clock.now += 4 * 60
    assert len(memory.recent()) == 1
    clock.now += 2 * 60
    assert memory.recent() == []


def test_the_prompt_is_the_bare_question_with_nothing_earlier():
    assert prompt("hi", []) == "hi"


def test_the_prompt_puts_earlier_exchanges_first():
    asked = prompt("can you do that?", [Exchange("CPU on brick2000?", "I can't see live figures.", 0.0)])
    assert asked.splitlines() == [
        "Earlier in this conversation:",
        "Asked: CPU on brick2000?",
        "You said: I can't see live figures.",
        "",
        "Now asked: can you do that?",
    ]


def test_a_follow_up_carries_the_last_exchange(monkeypatch):
    asked = []

    def run(argv, **kwargs):
        asked.append(argv[-1])
        return finished(stdout="Fine.")

    monkeypatch.setattr(answering.subprocess, "run", run)
    brain = Brain()
    brain.answer("what is brick2000?")
    brain.answer("is it busy?")
    assert asked[0] == "what is brick2000?"
    assert "Asked: what is brick2000?" in asked[1]
    assert asked[1].endswith("Now asked: is it busy?")


def test_a_failed_answer_is_not_remembered(monkeypatch):
    monkeypatch.setattr(answering.subprocess, "run", lambda *args, **kwargs: finished(1, stderr="boom"))
    brain = Brain()
    with pytest.raises(AnswerFailed):
        brain.answer("tallest?")
    assert brain.memory.recent() == []


def test_without_settings_there_is_no_homelab():
    assert homelab_config({}) is None
    assert homelab_config({"GITHUB_OWNER": "someone"}) is None
    argv = command("hi", model="haiku", persona="be brief")
    assert "--mcp-config" not in argv
    assert "no tools" in argv[argv.index("--system-prompt") + 1]


def test_the_homelab_server_is_the_only_thing_allowed():
    config = homelab_config({"PROMETHEUS_URL": "http://prometheus", "GITHUB_TOKEN": "the-token"})
    argv = command("hi", model="haiku", persona="be brief", homelab=config)
    assert argv[argv.index("--tools") + 1] == ""
    assert argv[argv.index("--allowedTools") + 1] == "mcp__homelab"
    assert argv[argv.index("--allowedTools") + 2].startswith("--")
    assert "--strict-mcp-config" in argv
    assert argv[-1] == "hi"


def test_secrets_stay_off_the_command_line():
    config = homelab_config({"GITHUB_TOKEN": "the-token"})
    assert "the-token" not in config
    assert "${GITHUB_TOKEN}" in config
