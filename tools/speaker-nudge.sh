#!/bin/sh
# Turns the MPC Sample's built-in speaker switch off and on again (Console keeps running), from your Mac:
#   sh speaker-nudge.sh          off, a second and a half, on
#   sh speaker-nudge.sh off      or: on
KEY=${MPC_CLIENT_KEY:-$HOME/.ssh/mpc_sample_client_ed25519}
C=/data/UserData/console
HERE=$(cd "$(dirname "$0")" && pwd)
[ -f "$HERE/speaker-nudge.py" ] || { echo "speaker-nudge.py should be next to this script."; exit 1; }
ssh -p 2222 -i "$KEY" -o ConnectTimeout=8 root@192.168.155.1 "$C/python/bin/python3 -u - ${1:-cycle}" < "$HERE/speaker-nudge.py"
