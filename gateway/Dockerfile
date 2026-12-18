# torgo's gateway: Whisper, Claude (the claude CLI) and Piper.
#
# Built and pushed by brick-cicd-config's build-image Jenkins job (a
# reproducible rootless BuildKit build, amd64 only: it runs on bricktop
# alone): IMAGE=whitepatrick/torgo-gateway, REF=<full commit>, TAG=<version>,
# with gateway/ as the context.
#
# The base image is pinned by digest and the dependencies come from
# poetry.lock. Bump the base deliberately, with the digest from:
#   docker buildx imagetools inspect python:3.11-slim-bookworm
ARG PYTHON=python:3.11-slim-bookworm@sha256:a36c24f9cbdf4fd0f52d67f0823eeac19c2028c637cecc392d97f980d4fec56b

# Poetry installs the locked dependencies into /venv; only /venv is kept.
FROM ${PYTHON} AS deps
ARG POETRY_VERSION=2.1.2
ENV PIP_DEFAULT_TIMEOUT=120 POETRY_NO_INTERACTION=1 VIRTUAL_ENV=/venv PATH=/venv/bin:$PATH
# One package at a time: the parallel installer races on the umask (wigle-sync).
ENV POETRY_INSTALLER_PARALLEL=false
RUN pip install --no-cache-dir "poetry==${POETRY_VERSION}"
WORKDIR /code
COPY pyproject.toml poetry.lock /code/
# Poetry leaves its clone of a git dependency in /venv/src, whose .git/index
# changes every build (and so the digest); the package itself is in site-packages.
RUN python -m venv --without-pip /venv && poetry install --no-root --only main && rm -rf /venv/src

# The claude CLI: one exact version, checked against the SHA-256 in that
# version's manifest.json (downloads.claude.ai/claude-code-releases/<version>/).
# Bump both together.
FROM ${PYTHON} AS cli
ARG CLAUDE_VERSION=2.1.351
ARG CLAUDE_SHA256=cfd667c3c11e5d8678bc2230a69553bd3941332fb163b201dca7187584440850
RUN python - <<EOF
import hashlib, os, urllib.request
url = "https://downloads.claude.ai/claude-code-releases/${CLAUDE_VERSION}/linux-x64/claude"
urllib.request.urlretrieve(url, "/claude")
digest = hashlib.sha256(open("/claude", "rb").read()).hexdigest()
if digest != "${CLAUDE_SHA256}":
    raise SystemExit(f"claude ${CLAUDE_VERSION}: SHA-256 {digest}, expected ${CLAUDE_SHA256}")
os.chmod("/claude", 0o755)
EOF

FROM ${PYTHON}
COPY --from=deps /venv /venv
COPY --from=cli /claude /usr/local/bin/claude
# Read-only root filesystem in the cluster, so no .pyc files. The CLI keeps
# its state in HOME, an emptyDir in the pod; it never updates itself, and
# sends nothing beyond the questions.
ENV VIRTUAL_ENV=/venv PATH=/venv/bin:$PATH PYTHONPATH=/code PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    HOME=/tmp DISABLE_AUTOUPDATER=1 CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1
WORKDIR /code
COPY torgo_gateway/ /code/torgo_gateway/

USER 1000:1000
EXPOSE 8080
ENTRYPOINT ["python", "-m", "torgo_gateway"]
