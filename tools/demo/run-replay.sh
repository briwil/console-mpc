#!/bin/sh
# Plays a demo recording's run again on the MPC, press for press, to record its sound again (tools/demo/replay.py does the work
# on the MPC, which the update copies across). When it is done, the new sound, lined up for the first recording's video, and the
# sync check are copied to the Desktop.
#   sh run-replay.sh                              the newest demo recording that has no sound
#   sh run-replay.sh 2026-12-07_143836_demo       that one
# Leave the Sample alone while it runs: every press comes from the first recording.
KEY=${MPC_CLIENT_KEY:-$HOME/.ssh/mpc_sample_client_ed25519}
SSH="ssh -p 2222 -i $KEY root@192.168.155.1"
C=/data/UserData/console
$SSH -t "cd $C/demo && $C/python/bin/python3 replay.py $*" || exit 1
D=$($SSH "ls -dt /media/*/ConsoleRecordings/*_replay $C/recordings/*_replay 2>/dev/null | head -n 1")
[ -n "$D" ] || { echo "no replay recording found"; exit 1; }
N=$(basename "$D")
mkdir -p "$HOME/Desktop/$N"
scp -O -P 2222 -i "$KEY" "root@192.168.155.1:$D/replay-check.txt" "root@192.168.155.1:$D/audio-for-video.wav" "$HOME/Desktop/$N/" \
  && echo "" && echo "Copied to your Desktop: $N (audio-for-video.wav and replay-check.txt)"
