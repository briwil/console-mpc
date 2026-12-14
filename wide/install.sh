#!/bin/bash
# Console's wide screen on a Raspberry Pi (Raspberry Pi OS Lite, Bookworm or newer), with the Waveshare 7.9" screen.
# Run it on the Pi (it needs the internet once, for the download):
#   curl -fsSL https://raw.githubusercontent.com/briwil/console-mpc/main/wide/install.sh | sudo bash
# Running it again updates it. What it does:
#   - installs Pillow and numpy (the drawing), and the wide screen's program into /opt/console-wide
#   - a network on the USB cable to the Sample (the Sample hands the Pi its address, and is itself 192.168.155.1)
#   - starts the wide screen at power-on (the service console-wide)
#   - the clock's settings page, http://<the Pi>:8080 (the service console-clockweb)
#   - a quiet start: no text or logos on the screen while the Pi starts (the originals are kept as
#     cmdline.txt.before-console and config.txt.before-console in /boot/firmware)
#   - Bluetooth MIDI keyboards for the Sample (the service console-btmidi, installed but OFF: it took the Pi off the Wi-Fi)
#   - Ableton Link for the Sample, over the Pi's Wi-Fi: builds Ableton's Link once (a few minutes), and the service console-link
set -e
if [ "$(id -u)" != 0 ]; then echo "Run it with sudo (see the top of this file)."; exit 1; fi
DEST=/opt/console-wide
echo "== Installing what it needs (a few minutes the first time)"
apt-get update -qq
apt-get install -y -qq python3-pil python3-numpy python3-qrcode curl g++ git bluez python3-dbus python3-gi >/dev/null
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
    ipv4.method auto ipv4.never-default yes ipv6.method disabled \
    connection.autoconnect yes connection.autoconnect-priority 50 >/dev/null
else
  echo "   (no NetworkManager: let the Sample's USB network get its address automatically (DHCP))"
fi
[ -f /etc/default/console-wide ] || cat > /etc/default/console-wide <<'CONF'
# The wide screen's settings (then: sudo systemctl restart console-wide)
# Turn the picture: 0 = as the screen says, 90 or 270 = a quarter turn (if it shows sideways or upside down)
CONSOLE_WIDE_ROTATE=0
CONF
LINKLIB=/opt/console-link/liblink-3.1.3.so
if [ ! -f "$LINKLIB" ]; then
  echo "== Building Ableton Link (once: a few minutes)"
  L=$(mktemp -d)
  git clone -q --depth 1 --branch Link-3.1.3 --recursive https://github.com/Ableton/link.git "$L/link"
  mkdir -p /opt/console-link
  g++ -std=c++14 -O2 -shared -fPIC -w -DLINK_PLATFORM_UNIX=1 -DLINK_PLATFORM_LINUX=1 -I"$L/link/include" \
    -I"$L/link/modules/asio-standalone/asio/include" -I"$L/link/extensions/abl_link/include" \
    "$L/link/extensions/abl_link/src/abl_link.cpp" -o "$LINKLIB.new" -lpthread
  mv "$LINKLIB.new" "$LINKLIB"
  rm -rf "$L"
fi
cat > /etc/systemd/system/console-link.service <<UNIT
[Unit]
Description=Ableton Link for the MPC Sample (over the Pi's Wi-Fi)
After=network.target

[Service]
Environment=PYTHONUNBUFFERED=1
Environment=CONSOLE_LINK_LIB=$LINKLIB
ExecStart=/usr/bin/python3 /opt/console-wide/linkd.py
Restart=always
RestartSec=2

[Install]
WantedBy=multi-user.target
UNIT
rfkill unblock bluetooth 2>/dev/null || true
systemctl enable --now bluetooth >/dev/null 2>&1 || true
cat > /etc/systemd/system/console-btmidi.service <<'UNIT'
[Unit]
Description=Bluetooth MIDI keyboards for the MPC Sample
After=bluetooth.service network.target
Wants=bluetooth.service

[Service]
Environment=PYTHONUNBUFFERED=1
ExecStart=/usr/bin/python3 /opt/console-wide/btmidi.py
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
UNIT
mkdir -p /var/lib/console-wide/fonts                     # the clock's settings and uploaded fonts (kept through updates)
cat > /etc/systemd/system/console-clockweb.service <<'UNIT'
[Unit]
Description=The wide screen clock's settings page (port 8080)
After=network.target

[Service]
Environment=PYTHONUNBUFFERED=1
ExecStart=/usr/bin/python3 /opt/console-wide/clockweb.py
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
UNIT
cat > /etc/systemd/system/console-wide.service <<'UNIT'
[Unit]
Description=Console wide screen
After=systemd-user-sessions.service network.target

[Service]
EnvironmentFile=-/etc/default/console-wide
Environment=PYTHONUNBUFFERED=1
ExecStart=/usr/bin/python3 /opt/console-wide/wide.py
Restart=always
RestartSec=2

[Install]
WantedBy=multi-user.target
UNIT
echo "== A quiet start (no text on the screen while the Pi starts up)"
BOOT=/boot/firmware; [ -f $BOOT/cmdline.txt ] || BOOT=/boot
if [ -f $BOOT/cmdline.txt ]; then
  cp -n $BOOT/cmdline.txt $BOOT/cmdline.txt.before-console 2>/dev/null || true
  C=$(head -n 1 $BOOT/cmdline.txt | sed 's/console=tty1/console=tty3/')
  for w in quiet loglevel=3 logo.nologo vt.global_cursor_default=0; do
    case " $C " in *" $w "*) ;; *) C="$C $w";; esac
  done
  echo "$C" > $BOOT/cmdline.txt
fi
if [ -f $BOOT/config.txt ] && ! grep -q '^disable_splash=1' $BOOT/config.txt; then
  cp -n $BOOT/config.txt $BOOT/config.txt.before-console 2>/dev/null || true
  echo "disable_splash=1" >> $BOOT/config.txt
fi
systemctl enable getty@tty1 >/dev/null 2>&1 || true      # (the login prompt stays: the way in with a keyboard, if the Wi-Fi is lost)
mkdir -p /etc/NetworkManager/conf.d                      # Wi-Fi power saving off: a Pi with it on can stop answering on the Wi-Fi
printf '[connection]\nwifi.powersave = 2\n' > /etc/NetworkManager/conf.d/console-wifi-powersave.conf
systemctl daemon-reload
systemctl enable console-wide console-link console-clockweb >/dev/null 2>&1
systemctl restart console-wide console-link console-clockweb
# Bluetooth MIDI stays off: its looking for keyboards (the Pi's Bluetooth and Wi-Fi share one radio) took the Pi off the
# Wi-Fi. Until that's fixed: on only by hand (sudo systemctl enable --now console-btmidi).
systemctl disable --now console-btmidi >/dev/null 2>&1 || true
echo "== Done. The screen shows CONSOLE; plug the Sample's USB-C into a USB port on the Pi."
