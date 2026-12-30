"""The homelab: an MCP server for torgo's questions about it.

`python -m torgo_gateway.homelab` speaks MCP on stdin and stdout; the claude
CLI starts it for each question (answering.py). Hosts and services come from
Prometheus, logs from Loki, the notes from a clone of homelab-context, and
issues from GitHub. There's no SSH, no Kubernetes API and no free-form query:
the only thing it can change is GitHub issues (open, comment, update).
"""
