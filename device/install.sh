#!/usr/bin/env bash
# Install or update torgo's face daemon on torgo. Run from the repo's clone
# at ~/torgo, after a `git pull`:
#   sudo bash ~/torgo/device/install.sh
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
install -m 0644 "$here/systemd/torgo-face.service" /etc/systemd/system/torgo-face.service
# The PiSugar 3 shares I2C bus 1 with the Whisplay's codec: the codec goes
# first at boot. The bus itself runs at 50 kHz (dtparam=i2c_arm_baudrate=50000
# in /boot/firmware/config.txt): 100 kHz corrupts it with both boards on,
# 10 kHz loses the PiSugar.
install -m 0755 "$here/sbin/whisplay-codec-first" /usr/local/sbin/whisplay-codec-first
install -d /etc/systemd/system/pisugar-server.service.d
install -m 0644 "$here/systemd/pisugar-server.service.d/whisplay-codec-first.conf" \
    /etc/systemd/system/pisugar-server.service.d/whisplay-codec-first.conf
config=/boot/firmware/config.txt
grep -q '^dtparam=i2c_arm_baudrate=50000' "$config" || {
    sed -i '/^dtparam=i2c_arm_baudrate=/d' "$config"
    echo 'dtparam=i2c_arm_baudrate=50000' >> "$config"
    echo "set I2C bus 1 to 50 kHz: reboot to apply"
}
# The clock: the PiSugar's RTC sets the time at boot, NTP keeps the RTC right.
install -m 0755 "$here/sbin/torgo-clock" /usr/local/sbin/torgo-clock
for unit in torgo-clock-from-rtc.service torgo-clock-to-rtc.service torgo-clock-to-rtc.timer; do
    install -m 0644 "$here/systemd/$unit" "/etc/systemd/system/$unit"
done
# The power menu on the bubble: torgo-face may power off and restart.
install -m 0644 "$here/polkit/50-torgo-power.rules" /etc/polkit-1/rules.d/50-torgo-power.rules
systemctl daemon-reload
systemctl enable torgo-clock-from-rtc.service torgo-clock-to-rtc.timer
systemctl enable torgo-face.service
systemctl restart torgo-face.service
systemctl --no-pager --lines=5 status torgo-face.service
