"""Run the server on stdin and stdout: `python -m torgo_gateway.homelab`.

Settings come from the environment; a part without its setting is left out:
  PROMETHEUS_URL  hosts, services and alerts
  LOKI_URL        logs (needs PROMETHEUS_URL, for the services' names)
  NOTES_DIR       a clone of homelab-context
  GITHUB_TOKEN    issues: a fine-grained token (Issues: read and write)
  GITHUB_OWNER    whose repos (the issue tools need both)
"""

import os
from collections.abc import Mapping
from pathlib import Path

import httpx
from mcp.server.mcpserver import MCPServer

from .github import GitHub
from .loki import Loki
from .notes import Notes
from .prometheus import Prometheus
from .server import build

TIMEOUT = 8.0  # seconds: the whole answer has 45


def from_environment(environ: Mapping[str, str]) -> MCPServer:
    """The server, with the parts whose settings are there."""

    def client(setting: str) -> httpx.Client | None:
        url = environ.get(setting)
        return httpx.Client(base_url=url, timeout=TIMEOUT) if url else None

    prometheus, loki = client("PROMETHEUS_URL"), client("LOKI_URL")
    notes = environ.get("NOTES_DIR")
    token, owner = environ.get("GITHUB_TOKEN"), environ.get("GITHUB_OWNER")
    github = None
    if token and owner:
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
        github = GitHub(
            httpx.Client(base_url="https://api.github.com", headers=headers, timeout=TIMEOUT), owner
        )
    return build(
        prometheus=Prometheus(prometheus) if prometheus else None,
        loki=Loki(loki) if loki else None,
        notes=Notes(Path(notes)) if notes else None,
        github=github,
    )


def main() -> None:
    from_environment(os.environ).run()


if __name__ == "__main__":
    main()
