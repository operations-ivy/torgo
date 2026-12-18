"""The context: one text file fed to Claude with every question, set from the web page.

It's appended to torgo's persona (`--append-system-prompt-file`), so it can
make torgo an expert in something, give it facts to work from, or change how
it talks. It's read on every question, so a new one counts from the next
question on.
"""

import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

LARGEST = 256 * 1024  # bytes: longer contexts slow every answer down


class TooLong(ValueError):
    """The context is over LARGEST bytes."""


@dataclass(frozen=True)
class Context:
    text: str
    updated: datetime | None


class ContextStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def read(self) -> Context:
        try:
            text = self.path.read_text(encoding="utf-8").strip()
            updated = datetime.fromtimestamp(self.path.stat().st_mtime, timezone.utc)
        except FileNotFoundError:
            return Context("", None)
        return Context(text, updated)

    def write(self, text: str) -> Context:
        """Save the context (empty clears it), replacing the old one in one step."""
        text = text.replace("\r\n", "\n").strip()
        if len(text.encode("utf-8")) > LARGEST:
            raise TooLong(f"the context is over {LARGEST // 1024} KB")
        if not text:
            self.path.unlink(missing_ok=True)
            return Context("", None)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        partial = self.path.with_suffix(".partial")
        partial.write_text(text + "\n", encoding="utf-8")
        os.replace(partial, self.path)
        return self.read()

    def file(self) -> Path | None:
        """The file to hand Claude, or None when there's no context."""
        return self.path if self.path.exists() else None
