#!/usr/bin/env bash
# Install or update torgo's face daemon on torgo. Run from the repo's clone
# at ~/torgo, after a `git pull`:
#   sudo bash ~/torgo/device/install.sh
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
install -m 0644 "$here/systemd/torgo-face.service" /etc/systemd/system/torgo-face.service
systemctl daemon-reload
systemctl enable torgo-face.service
systemctl restart torgo-face.service
systemctl --no-pager --lines=5 status torgo-face.service
