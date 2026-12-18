"""The answer: Claude Code in print mode on the owner's subscription.

`claude -p` with Haiku, every built-in tool off, no settings files, no MCP
servers and no saved sessions: it can only talk. The token comes from
CLAUDE_CODE_OAUTH_TOKEN (`claude setup-token`), which the CLI reads itself.
The context from the web page, if any, is appended to the persona.
"""

import subprocess
from collections.abc import Callable
from pathlib import Path

PERSONA = (
    "You are torgo, a small pocket gadget with a pixel face and dark round shades. "
    "You have some attitude: dry, a little sardonic, never mean, and brief. "
    "Your answer is spoken aloud and shown in a small speech bubble, so answer in "
    "one to three short sentences of plain speech: no lists, no markdown, no emoji, "
    "and spell out symbols and units as they're said."
)


class AnswerFailed(RuntimeError):
    """Claude didn't answer: a timeout, a refused token, a missing CLI."""


def command(question: str, *, model: str, persona: str, context: Path | None = None) -> list[str]:
    argv = [
        "claude",
        "-p",
        "--model", model,
        "--tools", "",
        "--setting-sources", "",
        "--strict-mcp-config",
        "--no-session-persistence",
        "--system-prompt", persona,
    ]
    if context is not None:
        # A file, not an argument: one argument can't be over 128 KB.
        argv += ["--append-system-prompt-file", str(context)]
    return [*argv, question]


def _no_context() -> Path | None:
    return None


class Brain:
    def __init__(
        self,
        *,
        model: str = "haiku",
        persona: str = PERSONA,
        timeout: float = 45.0,
        context: Callable[[], Path | None] = _no_context,
    ) -> None:
        self.model = model
        self.persona = persona
        self.timeout = timeout
        self.context = context

    def answer(self, question: str) -> str:
        try:
            finished = subprocess.run(
                command(question, model=self.model, persona=self.persona, context=self.context()),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=self.timeout,
                check=False,
            )
        except FileNotFoundError as error:
            raise AnswerFailed("the claude CLI isn't installed") from error
        except subprocess.TimeoutExpired as error:
            raise AnswerFailed(f"no answer in {self.timeout:.0f} s") from error
        if finished.returncode != 0:
            lines = (finished.stderr or finished.stdout).strip().splitlines()
            detail = lines[-1] if lines else "no output"
            raise AnswerFailed(f"claude exited {finished.returncode}: {detail}")
        return finished.stdout.strip()
