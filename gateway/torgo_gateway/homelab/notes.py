"""The notes: homelab-context's Markdown files, searched and read by section."""

import math
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from . import names

PASSAGE = 1500  # characters: a passage is whole lines up to about this many
LONGEST_READ = 9000
_HEADING = re.compile(r"^#{1,4} +(.+?) *$")
_WORD = re.compile(r"[a-z0-9]+")
# Said in every question, and in most notes.
_COMMON = frozenset(
    "a about an and any are at be can did do does for from has have how i in is it its of on or "
    "s tell that the there this to was we what when where which who why will with you".split()
)

# A host's older names, by any name it has or had.
_OLD_NAMES = {names.slug(called): olds for name, olds in names.HOSTS.items() for called in (name, *olds)}


class NoSuchNote(LookupError):
    """No file or section by that name."""


@dataclass(frozen=True)
class Passage:
    file: str
    heading: str
    text: str

    @cached_property
    def counts(self) -> Counter[str]:
        return Counter(_WORD.findall(self.text.lower()))

    @cached_property
    def title_words(self) -> frozenset[str]:
        return frozenset(_WORD.findall(f"{self.file} {self.heading}".lower()))

    def __str__(self) -> str:
        return f"[{self.file}, \"{self.heading}\"]\n{self.text}"


def _sections(text: str) -> Iterator[tuple[str, list[str]]]:
    """Each heading with the lines up to the next one; code blocks' # lines aren't headings."""
    heading, lines, fenced = "(top)", [], False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        found = None if fenced else _HEADING.match(line)
        if found:
            yield heading, lines
            heading, lines = found[1], []
        else:
            lines.append(line)
    yield heading, lines


def _passages(file: str, text: str) -> Iterator[Passage]:
    for heading, lines in _sections(text):
        held: list[str] = []
        size = 0
        for line in lines:
            if held and size + len(line) > PASSAGE:
                yield Passage(file, heading, "\n".join(held))
                held, size = [], 0
            held.append(line)
            size += len(line) + 1
        if any(line.strip() for line in held):
            yield Passage(file, heading, "\n".join(held))


def _wanted(query: str) -> set[str]:
    """The words to look for, with a host's other names: older notes use those."""
    words = _WORD.findall(query.lower())
    wanted = set(words) - _COMMON
    for size in (3, 2, 1):
        for start in range(len(words) - size + 1):
            said = names.slug(" ".join(words[start : start + size]))
            wanted.update(old for old in _OLD_NAMES.get(said, ()) if "-" not in old)
    return wanted


class Notes:
    def __init__(self, root: Path) -> None:
        self._root = root

    def files(self) -> dict[str, Path]:
        """Every Markdown file by its path in the repo; hidden folders are skipped."""
        # git-sync swaps a link to each new checkout: follow it once, here.
        root = self._root.resolve()
        found = {}
        for path in sorted(root.rglob("*.md")):
            relative = path.relative_to(root)
            inside = path.resolve().is_relative_to(root)
            if inside and not any(part.startswith(".") for part in relative.parts):
                found[str(relative)] = path
        if not found:
            raise NoSuchNote("the notes aren't there (homelab-context hasn't been cloned)")
        return found

    def search(self, query: str, most: int = 4) -> list[Passage]:
        """The passages that say the most about the query's rarest words."""
        wanted = _wanted(query)
        passages = [
            passage
            for file, path in self.files().items()
            for passage in _passages(file, path.read_text(encoding="utf-8"))
        ]
        rarity = {}
        for word in wanted:
            holding = sum(word in passage.counts or word in passage.title_words for passage in passages)
            if holding:
                rarity[word] = math.log(1 + len(passages) / holding)

        def score(passage: Passage) -> float:
            total = 0.0
            for word, weight in rarity.items():
                count = passage.counts[word]
                total += weight * (count / (count + 1) + (word in passage.title_words))
            # The monthly archives are history: what's current comes first.
            return total * (0.6 if passage.file.startswith("docs/status/") else 1)

        ranked = sorted(((score(passage), passage) for passage in passages), key=lambda pair: -pair[0])
        return [passage for points, passage in ranked[:most] if points > 0]

    def read(self, file: str, section: str = "") -> str:
        """One section of a file; with none named, the whole file, or its sections if it's long."""
        files = self.files()
        known = {Path(name).stem: name for name in files} | {name: name for name in files}
        name = known.get(file) or known.get(file.removesuffix(".md"))
        if name is None:
            raise NoSuchNote(f"no note called {file}; there are: {', '.join(files)}")
        text = files[name].read_text(encoding="utf-8")
        sections = [(heading, "\n".join(lines).strip()) for heading, lines in _sections(text)]
        headings = [heading for heading, body in sections if body]
        if not section:
            return text if len(text) <= LONGEST_READ else f"{name} has these sections: {'; '.join(headings)}"
        heading = names.closest(section, headings) or next(
            (one for one in headings if names.slug(section) in names.slug(one)), None
        )
        if heading is None:
            raise NoSuchNote(f"no section {section} in {name}; there are: {'; '.join(headings)}")
        body = next(body for one, body in sections if one == heading and body)
        cut = "\n(cut short: search_notes finds the rest)" if len(body) > LONGEST_READ else ""
        return f"[{name}, \"{heading}\"]\n{body[:LONGEST_READ]}{cut}"
