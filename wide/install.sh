#!/bin/bash
# Console's wide screen on a Raspberry Pi (Raspberry Pi OS Lite, Bookworm or newer), with the Waveshare 7.9" screen.
# Run it on the Pi (it needs the internet once, for the download):
#   curl -fsSL https://raw.githubusercontent.com/briwil/console-mpc/main/wide/install.sh | sudo bash
# Running it again updates it. What it does:
#   - installs pygame and Pillow (the drawing), and the wide screen's program into /opt/console-wide
#   - a network on the USB cable to the Sample (the Pi is 192.168.155.200 there; the Sample is 192.168.155.1)
#   - starts the wide screen at power-on (the service console-wide)
set -e
if [ "$(id -u)" != 0 ]; then echo "Run it with sudo (see the top of this file)."; exit 1; fi
DEST=/opt/console-wide
echo "== Installing what it needs (a few minutes the first time)"
apt-get update -qq
apt-get install -y -qq python3-pygame python3-pil curl >/dev/null
echo "== Downloading the wide screen"
T=$(mktemp -d)
curl -fsSL https://github.com/briwil/console-mpc/archive/refs/heads/main.tar.gz | tar -xz -C "$T" --wildcards '*/wide/*'
rm -rf "$DEST.new" && mkdir -p "$DEST.new"
cp -R "$T"/*/wide/. "$DEST.new/"
rm -rf "$DEST" && mv "$DEST.new" "$DEST"
rm -rf "$T"
echo "== The network to the Sample (on the USB cable)"
if command -v nmcli >/dev/null; then
  nmcli connection delete console-sample >/dev/null 2>&1 || true
  nmcli connection add type ethernet con-name console-sample ifname '*' \
    match.driver "cdc_ether,rndis_host,cdc_ncm,cdc_eem" \
    ipv4.method manual ipv4.addresses 192.168.155.200/24 ipv4.never-default yes ipv6.method disabled \
    connection.autoconnect yes connection.autoconnect-priority 50 >/dev/null
else
  echo "   (no NetworkManager: give the Sample's USB network the address 192.168.155.200/24 yourself)"
fi
[ -f /etc/default/console-wide ] || cat > /etc/default/console-wide <<'CONF'
# The wide screen's settings (then: sudo systemctl restart console-wide)
# Turn the picture: 0 = as the screen says, 90 or 270 = a quarter turn (if it shows sideways or upside down)
CONSOLE_WIDE_ROTATE=0
CONF
cat > /etc/systemd/system/console-wide.service <<'UNIT'
[Unit]
Description=Console wide screen
After=systemd-user-sessions.service network.target

[Service]
EnvironmentFile=-/etc/default/console-wide
Environment=SDL_VIDEODRIVER=kmsdrm PYTHONUNBUFFERED=1
ExecStart=/usr/bin/python3 /opt/console-wide/wide.py
Restart=always
RestartSec=2

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable console-wide >/dev/null 2>&1
systemctl restart console-wide
echo "== Done. The screen shows CONSOLE; plug the Sample's USB-C into a USB port on the Pi."
