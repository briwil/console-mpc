#!/bin/sh
# Rescue for the wide screen's Pi when it is off the Wi-Fi: put on the Pi's SD card (the bootfs drive) and run once at the
# next start (by cloud-init's runcmd in user-data, or a systemd.run line in cmdline.txt). It writes a report to console-report.txt on the card, turns off the Bluetooth MIDI
# service and Wi-Fi power saving, brings the login prompt back on the screen, takes its line out of cmdline.txt and restarts.
B=/boot/firmware
[ -f $B/cmdline.txt ] || B=/boot
O=$B/console-report.txt
{
  echo "== $(date)"
  echo "== the last start: Wi-Fi and Bluetooth"
  journalctl -b -1 --no-pager -u NetworkManager -u wpa_supplicant -u bluetooth -u console-btmidi 2>&1 | tail -n 250
  echo "== the last start: the Wi-Fi chip"
  journalctl -b -1 -k --no-pager 2>&1 | grep -i -E "brcm|wlan|cfg80211|bluetooth|hci|usb0" | tail -n 80
  echo "== this start: Wi-Fi now"
  nmcli radio 2>&1; nmcli device status 2>&1; ip -brief addr 2>&1
  journalctl -b 0 --no-pager -u NetworkManager -u wpa_supplicant 2>&1 | tail -n 120
  echo "== the network connections (no passwords)"
  ls -l /etc/NetworkManager/system-connections/ 2>&1
  for f in /etc/NetworkManager/system-connections/*; do
    echo "-- $f"; grep -E "^\[|^id=|^type=|^ssid=|^autoconnect|^interface-name|^never-default|^method|^band" "$f"
  done
  echo "== services"
  for s in NetworkManager bluetooth console-wide console-link console-btmidi getty@tty1; do
    echo "$s: $(systemctl is-enabled $s 2>&1)"
  done
  echo "== rfkill"; rfkill list 2>&1
  echo "== start-up settings"; cat $B/cmdline.txt; tail -n 15 $B/config.txt
} > $O 2>&1
systemctl disable console-btmidi >/dev/null 2>&1
systemctl enable getty@tty1 >/dev/null 2>&1
mkdir -p /etc/NetworkManager/conf.d
printf '[connection]\nwifi.powersave = 2\n' > /etc/NetworkManager/conf.d/console-wifi-powersave.conf
echo "== done: Bluetooth MIDI off, Wi-Fi power saving off, the login prompt back" >> $O
systemctl stop console-btmidi >/dev/null 2>&1
nmcli radio wifi on >/dev/null 2>&1
systemctl restart NetworkManager >/dev/null 2>&1
sleep 20
{ echo "== after the repair"; nmcli device status 2>&1; ip -brief addr 2>&1; } >> $O
sed -i 's| systemd\.run="[^"]*"||; s| systemd\.run=[^ ]*||; s| systemd\.run_success_action=[^ ]*||; s| systemd\.run_failure_action=[^ ]*||' $B/cmdline.txt
sync
exit 0
