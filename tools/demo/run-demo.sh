#!/bin/sh
# Plays the Console video demo on the MPC, recording it (screen, sound, controls, lights, and when each scene starts).
# From your Mac, with the USB cable in and Console up to date (the update copies the runner across):
#   sh run-demo.sh                 the whole video, recorded (about 16 minutes)
#   sh run-demo.sh --upto 6        scenes 1-6 from a new song, not recorded: to check them
#   sh run-demo.sh --from 6        scenes 6 on, recorded, from the song as it is
#   sh run-demo.sh --dump          what Console is showing right now (for me to read)
# Ctrl+C stops it (the recording so far is kept). Starts Console first if it isn't running.
set -eu
KEY=${MPC_CLIENT_KEY:-$HOME/.ssh/mpc_sample_client_ed25519}
HOST=root@192.168.155.1
C=/data/UserData/console
mpc() { ssh -p 2222 -i "$KEY" "$HOST" "$@"; }

mpc true || { echo "Can't reach the MPC. Is the cable in, the SD card in, and the MPC fully started?"; exit 1; }
mpc "[ -f $C/demo/player.py ]" || { echo "The demo runner isn't on the MPC yet: run the update first."; exit 1; }
# (Console may be starting already, e.g. right after an update: the launcher runs before app.py does, so look for both)
if [ "$(mpc "ps | grep -c -e '[a]pp.py' -e '[m]pc-console.sh'")" = 0 ]; then
  echo "Starting Console..."
  mpc "rm -f $C/STOP; nohup sh $C/mpc/mpc-console.sh >/dev/null 2>&1 </dev/null &"
fi
i=0
while [ "$(mpc "[ -f /tmp/console-native.rgb ] && echo y || echo n")" != y ] && [ $i -lt 90 ]; do
  [ $i = 0 ] && echo "Waiting for Console to be up..."
  sleep 2; i=$((i+2))
done
sleep 3
echo "Running the demo (Ctrl+C stops it)..."
ssh -t -p 2222 -i "$KEY" "$HOST" "cd $C/demo && $C/python/bin/python3 player.py $*"
echo
echo "To copy the recordings to your Desktop:"
echo "  ssh -p 2222 -i $KEY $HOST 'tar -C /media/sample -cf - ConsoleRecordings' | tar -C ~/Desktop -xf -"
