"""Times in words, as an answer that's spoken needs them."""

_UNITS = (("day", 86400), ("hour", 3600), ("minute", 60))


def duration(seconds: float) -> str:
    for unit, length in _UNITS:
        if seconds >= length:
            count = int(seconds // length)
            return f"{count} {unit}{'' if count == 1 else 's'}"
    return "under a minute"


def ago(seconds: float) -> str:
    return f"{duration(seconds)} ago"
