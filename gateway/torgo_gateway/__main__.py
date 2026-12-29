"""Run the gateway: `python -m torgo_gateway`.

Settings come from the environment:
  CLAUDE_CODE_OAUTH_TOKEN  the subscription token (`claude setup-token`), read by the CLI
  MODEL_DIR       where Whisper's model and Piper's voice are kept (default /models)
  DATA_DIR        where the context from the web page is kept (default /data)
  WHISPER_MODEL   (default small.en)
  VOICE           Piper's voice (default en_GB-cori-high)
  CLAUDE_MODEL    (default haiku)
  PORT            (default 8080)
  PROMETHEUS_URL, LOKI_URL, NOTES_DIR, GITHUB_TOKEN, GITHUB_OWNER
                  what Claude can look up (homelab/__main__.py); none by default
  TORGO_LOG_EXCHANGES  "true" logs every question and answer (off by default;
                  on for a while to review torgo's answers)
"""

import os
from pathlib import Path

import brick_observe
import brick_observe.flask

brick_observe.init("torgo-gateway")

from .answering import Brain, homelab_config  # noqa: E402
from .context import ContextStore  # noqa: E402
from .models import ensure_voice  # noqa: E402
from .hearing import Ears  # noqa: E402
from .speaking import Voice  # noqa: E402
from .web import forget, create_app  # noqa: E402

log = brick_observe.get_logger(__name__)


def _log_exchange(**fields: object) -> None:
    log.info("exchange", **fields)


def main() -> None:
    model_dir = Path(os.environ.get("MODEL_DIR", "/models"))
    voice_name = os.environ.get("VOICE", "en_GB-cori-high")
    voices_dir = model_dir / "voices"
    ensure_voice(voices_dir, voice_name)
    ears = Ears(str(model_dir / "whisper"), os.environ.get("WHISPER_MODEL", "small.en"))
    voice = Voice(str(voices_dir), voice_name)
    context = ContextStore(Path(os.environ.get("DATA_DIR", "/data")) / "context.md")
    brain = Brain(
        model=os.environ.get("CLAUDE_MODEL", "haiku"),
        context=context.file,
        homelab=homelab_config(os.environ),
    )
    port = int(os.environ.get("PORT", "8080"))
    log.info("listening on port %d", port)
    record = forget
    if os.environ.get("TORGO_LOG_EXCHANGES", "").lower() == "true":
        log.info("logging every exchange")
        record = _log_exchange
    app = create_app(ears, brain, voice, context, record)
    brick_observe.flask.instrument(app)
    app.run(host="0.0.0.0", port=port, threaded=True)


if __name__ == "__main__":
    main()
