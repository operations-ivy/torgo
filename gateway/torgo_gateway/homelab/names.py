"""Names as they're said: "sprawl worker two", "brick 420" or "bricktop" to a host.

Questions arrive through Whisper, so a name may have spaces, spelled-out
numbers or a near miss. Old host names still count: people keep saying them,
and some metrics still carry them.
"""

import re
from collections.abc import Iterable
from difflib import get_close_matches

# Every host torgo may be asked about, with the names it had before.
HOSTS: dict[str, tuple[str, ...]] = {
    "sprawl-control-1": ("brickronomicon",),
    "sprawl-worker-1": ("brick666",),
    "sprawl-worker-2": ("brick420",),
    "sprawl-worker-3": ("bricktop",),
    "brick2000": (),
    "ono-sendai-1": ("brick9000", "ono-sendai"),
    "straylight-1": ("brick1982", "straylight"),
    "brick69": (),
    "lidlesseye": (),
    "torgo": (),
}

_NUMBERS = {
    word: str(number)
    for number, word in enumerate("zero one two three four five six seven eight nine".split())
}
_CLOSE = 0.8


def slug(said: str) -> str:
    """Lower case, digits for number words, nothing but letters and digits."""
    words = re.findall(r"[a-z]+|\d+", said.lower())
    return "".join(_NUMBERS.get(word, word) for word in words)


def _digits(text: str) -> str:
    return "".join(filter(str.isdigit, text))


def closest(said: str, names: Iterable[str]) -> str | None:
    """The name that was meant, or None. A near miss must have the same number in it."""
    wanted = slug(said)
    by_slug = {slug(name): name for name in names}
    if wanted in by_slug:
        return by_slug[wanted]
    alike = [candidate for candidate in by_slug if _digits(candidate) == _digits(wanted)]
    near = get_close_matches(wanted, alike, n=1, cutoff=_CLOSE)
    return by_slug[near[0]] if near else None


def host(said: str) -> str | None:
    """A host's current name, from any name it has or had."""
    current = {name: name for name in HOSTS}
    current |= {old: name for name, olds in HOSTS.items() for old in olds}
    # "worker 2" and "control 1" are clear enough without "sprawl".
    current |= {name.removeprefix("sprawl-"): name for name in HOSTS}
    found = closest(said, current)
    return current[found] if found else None
