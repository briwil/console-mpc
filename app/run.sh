#!/bin/sh
# Starts the new Console (made for the Brick). MENU quits. It keeps its own copies of your songs in app/data.
B=/userdata/console-brick
export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/var/run}
export CONSOLE_HOME=$B CONSOLE_APP_HOME=$B/app CONSOLE_PIDFILE=/tmp/console.pid
export CONSOLE_LIBJACK=$B/brick/libjack_brick.so PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1
mkdir -p $B/app/data
find $B/pi-app $B/mpc -name "*.so" -exec touch -d "2035-01-01 00:00" {} +      # (newer than the code, so nothing tries to rebuild them)
[ -n "$BRICK_FROM_MENU" ] || killall -STOP emulationstation
speaker() { amixer -c 0 cset name='HpSpeaker Switch' on >/dev/null 2>&1; }
speaker
GOV=/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor
WAS=$(cat $GOV 2>/dev/null)
governor() { for g in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do echo "$1" > $g 2>/dev/null; done; }
governor performance
APP=""; KEEP=""
done_() {
  [ -z "$APP" ] || kill $APP 2>/dev/null
  [ -z "$KEEP" ] || kill $KEEP 2>/dev/null
  speaker
  [ -z "$WAS" ] || governor "$WAS"
  sync
  [ -n "$BRICK_FROM_MENU" ] || killall -CONT emulationstation
}
trap done_ EXIT
trap 'exit 0' INT TERM HUP
PYTHONPATH=/userdata/console-libs python3 $B/app/main.py > $B/app/app.log 2>&1 &
APP=$!
(while kill -0 $APP 2>/dev/null; do speaker; sleep 2; done) &
KEEP=$!
wait $APP
tail -n 25 $B/app/app.log
