"""Loki: recent log lines of a node's journal or a service's pods."""

import json
import re
import time
from dataclasses import dataclass

import httpx

from .prometheus import Unavailable
from .wording import ago

MOST_LINES = 15
LONGEST_LINE = 240


@dataclass(frozen=True)
class Source:
    """Which logs: a node's journal, a namespace (and the pods of one workload), or all."""

    host: str = ""
    namespace: str = ""
    workload: str = ""

    def matchers(self) -> list[str]:
        if self.host:
            return [f"host={_quoted(self.host)}"]
        if self.namespace:
            pods = [f"pod=~{_quoted(_literal(self.workload) + '-.+')}"] if self.workload else []
            return [f"namespace={_quoted(self.namespace)}", *pods]
        return ['job=~".+"']


def _quoted(text: str) -> str:
    # LogQL's strings are Go's, which read JSON's escapes.
    return json.dumps(text)


def _literal(text: str) -> str:
    """The text as a regular expression; Go's refuses the escaped space re.escape makes."""
    return re.escape(text).replace("\\ ", " ")


def logql(source: Source, *, contains: str = "", level: str = "") -> str:
    matchers = source.matchers()
    if level:
        matchers.append(f"level={_quoted(level)}")
    query = "{" + ", ".join(matchers) + "}"
    if contains:
        query += f" |~ {_quoted('(?i)' + _literal(contains))}"
    return query


class Loki:
    def __init__(self, client: httpx.Client) -> None:
        self._client = client

    def lines(self, query: str, minutes: int) -> list[str]:
        """The newest lines first, each with its age and where it's from."""
        now = time.time()
        params = {
            "query": query,
            "start": str(int((now - minutes * 60) * 1e9)),
            "end": str(int(now * 1e9)),
            "limit": str(MOST_LINES),
            "direction": "backward",
        }
        try:
            response = self._client.get("/loki/api/v1/query_range", params=params)
            response.raise_for_status()
            streams = response.json()["data"]["result"]
        except (httpx.HTTPError, ValueError) as error:
            raise Unavailable(f"Loki didn't answer: {error}") from error
        entries = [
            (int(nanoseconds), _origin(stream["stream"]), text)
            for stream in streams
            for nanoseconds, text in stream["values"]
        ]
        entries.sort(key=lambda entry: entry[0], reverse=True)
        return [
            f"{ago(now - nanoseconds / 1e9)}, {origin}: {text.strip()[:LONGEST_LINE]}"
            for nanoseconds, origin, text in entries[:MOST_LINES]
        ]


def _origin(labels: dict[str, str]) -> str:
    if "host" in labels:
        return f"{labels['host']} {labels.get('unit', '')}".strip()
    return labels.get("pod") or labels.get("namespace", "?")
