#!/bin/sh
# Starts Console on the Brick. The MENU button quits.
B=/userdata/console-brick
export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/var/run}
export CONSOLE_HOME=$B CONSOLE_DATA=$B/data CONSOLE_PIDFILE=/tmp/console.pid CONSOLE_PLATFORM=move
export CONSOLE_LIBJACK=$B/brick/libjack_brick.so PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1
find $B/pi-app $B/mpc -name "*.so" -exec touch -d "2035-01-01 00:00" {} +        # (newer than the code, so nothing tries to rebuild them)
rm -f /tmp/console-native.rgb /tmp/console-move.bin /tmp/console-pagemode /tmp/console-wide /tmp/console.pid /tmp/console-arp.json /tmp/console-auto.json /tmp/console-seq.json /tmp/console-knobs /tmp/console-inputs.json /tmp/console-song.json /tmp/console-update-wanted /tmp/console-list.json /tmp/console-inst /tmp/console-env.json /tmp/console-sound.json /tmp/console-strip.json /tmp/console-params.json /tmp/console-presets.json /tmp/console-make.json /tmp/console-name.json /tmp/console-browse.json
# from the Brick's own menu (Ports), the menu is already out of the way; over ssh it has to be paused
[ -n "$BRICK_FROM_MENU" ] || killall -STOP emulationstation
# the speaker's switch has been found off (no sound anywhere on the Brick): keep it on while Console runs
speaker() { amixer -c 0 cset name='HpSpeaker Switch' on >/dev/null 2>&1; }
speaker
# the processor at full speed while Console is open (the screen keeps up better; uses more battery), then as it was
GOV=/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor
WAS=$(cat $GOV 2>/dev/null)
governor() { for g in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do echo "$1" > $g 2>/dev/null; done; }
governor performance
APP=""
done_() {
  T0=$(date +%s)
  if [ -n "$APP" ]; then
    kill $APP 2>/dev/null                      # asks Console to save and quit
    i=0; while kill -0 $APP 2>/dev/null && [ $i -lt 15 ]; do sleep 1; i=$((i+1)); done
    T1=$(date +%s)
    kill -9 $APP 2>/dev/null
  fi
  [ -z "$RADIOD" ] || kill $RADIOD 2>/dev/null
  speaker
  [ -z "$WAS" ] || governor "$WAS"
  sync
  [ -n "$BRICK_FROM_MENU" ] || killall -CONT emulationstation
  # how long the quit took, in seconds: Console to save and stop, then the rest (for whoever looks)
  echo "console stopped after $((${T1:-$T0} - T0)) s, all done after $(($(date +%s) - T0)) s" > $B/quit-time.txt 2>/dev/null
}
trap done_ EXIT
trap 'exit 0' INT TERM HUP
: > $B/lag.txt 2>/dev/null                    # (the freezes of this run: lag.py)
python3 $B/brick/radiod.py > /tmp/console-radiod.log 2>&1 &         # (the radio's helper: Console can't start programs itself)
RADIOD=$!
PYTHONPATH=/userdata/console-libs python3 $B/brick/start.py > $B/app.log 2>&1 &
APP=$!
(while kill -0 $APP 2>/dev/null; do speaker; sleep 2; done) &   # and keep it on: something switches it off again
PYTHONPATH=/userdata/console-libs python3 $B/brick/viewer.py $APP
tail -n 25 $B/app.log
# UPDATE CONSOLE in the project menu: Console is closed first, then the new files fetched, then it opens again.
# (all in one { }: the update replaces this very file while it is running)
{
  if [ -e /tmp/console-update-wanted ]; then
    done_; APP=""; trap - EXIT
    CONSOLE_REOPEN=1 python3 $B/brick/updater.py
    exec sh $B/brick/run.sh
  fi
  exit 0
}
