#!/bin/sh
# On the MPC: the speed test (tools/bench/bench.py) with Console's own Python.
#   ssh -t -p 2222 -i ~/.ssh/mpc_sample_client_ed25519 root@192.168.155.1 'sh /data/UserData/console/bench/run.sh'
C=/data/UserData/console
cd "$C/bench" && exec "$C/python/bin/python3" bench.py "$@"
