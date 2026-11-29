#!/bin/sh
# On the MPC: start Console if it isn't running (or starting), wait for it, then run the demo player.
#   ssh -t -p 2222 -i ~/.ssh/mpc_sample_client_ed25519 root@192.168.155.1 'sh /data/UserData/console/demo/run.sh --upto 3'
C=/data/UserData/console
if [ "$(ps | grep -c -e '[a]pp.py' -e '[m]pc-console.sh')" = 0 ]; then
  echo "Starting Console..."
  rm -f "$C/STOP"
  nohup sh "$C/mpc/mpc-console.sh" >/dev/null 2>&1 </dev/null &
else
  echo "Console is running."
fi
cd "$C/demo" && exec "$C/python/bin/python3" player.py "$@"
