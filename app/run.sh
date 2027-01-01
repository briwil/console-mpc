#!/bin/sh
# Starts Console on the Brick. MENU quits. The songs are in app/data.
B=/userdata/console-brick
export CONSOLE_T0=$(cut -d' ' -f1 /proc/uptime)   # (stopwatch.py)
export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/var/run}
export CONSOLE_HOME=$B CONSOLE_APP_HOME=$B/app CONSOLE_PIDFILE=/tmp/console.pid
export CONSOLE_LIBJACK=$B/app/libjack_brick.so PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1
mkdir -p $B/app/data
rm -rf $B/brick                                  # (what an update from the old Console left behind)
find $B/pi-app -name "*.so" -exec touch -d "2035-01-01 00:00" {} +      # (newer than the code, so nothing tries to rebuild them)
rm -f /tmp/console-update-wanted
[ -n "$BRICK_FROM_MENU" ] || killall -STOP emulationstation
speaker() { amixer -c 0 cset name='HpSpeaker Switch' on >/dev/null 2>&1; }
speaker
GOV=/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor
WAS=$(cat $GOV 2>/dev/null)
governor() { for g in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do echo "$1" > $g 2>/dev/null; done; }
governor performance
APP=""; KEEP=""; RADIOD=""
done_() {
  [ -z "$APP" ] || kill $APP 2>/dev/null
  [ -z "$KEEP" ] || kill $KEEP 2>/dev/null
  [ -z "$RADIOD" ] || kill $RADIOD 2>/dev/null
  speaker
  [ -z "$WAS" ] || governor "$WAS"
  sync
  [ -n "$BRICK_FROM_MENU" ] || killall -CONT emulationstation
}
trap done_ EXIT
trap 'exit 0' INT TERM HUP
python3 $B/app/radiod.py > /tmp/console-radiod.log 2>&1 &         # (the radio's helper: Console can't start programs itself)
RADIOD=$!
PYTHONPATH=/userdata/console-libs python3 $B/app/main.py > $B/app/app.log 2>&1 &
APP=$!
(while kill -0 $APP 2>/dev/null; do speaker; sleep 2; done) &
KEEP=$!
wait $APP
tail -n 25 $B/app/app.log
# UPDATE CONSOLE in the menu: the app has closed; fetch the new files, then open it again.
# (all in one { }: the update replaces this very file while it is running)
{
  if [ -e /tmp/console-update-wanted ]; then
    rm -f /tmp/console-update-wanted
    done_; APP=""; KEEP=""; trap - EXIT
    CONSOLE_REOPEN=1 python3 $B/app/updater.py
    exec sh $B/app/run.sh
  fi
  exit 0
}
