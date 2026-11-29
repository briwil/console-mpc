#!/bin/sh
# Plays the Console video demo on the MPC (the work is done by run.sh on the MPC, which the update copies across).
#   sh run-demo.sh --upto 3   (see tools/demo/player.py for the options)
KEY=${MPC_CLIENT_KEY:-$HOME/.ssh/mpc_sample_client_ed25519}
exec ssh -t -p 2222 -i "$KEY" root@192.168.155.1 "sh /data/UserData/console/demo/run.sh $*"
