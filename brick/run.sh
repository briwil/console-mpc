#!/bin/sh
# Starts Console on the Brick. The MENU button quits.
B=/userdata/console-brick
export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/var/run}
export CONSOLE_HOME=$B CONSOLE_DATA=$B/data CONSOLE_PIDFILE=/tmp/console.pid CONSOLE_PLATFORM=move
export CONSOLE_LIBJACK=$B/brick/libjack_brick.so PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1
find $B/pi-app $B/mpc -name "*.so" -exec touch -d "2035-01-01 00:00" {} +        # (newer than the code, so nothing tries to rebuild them)
rm -f /tmp/console-native.rgb /tmp/console-move.bin /tmp/console-pagemode /tmp/console-wide /tmp/console.pid
killall -STOP emulationstation
APP=""
done_() { [ -n "$APP" ] && kill $APP 2>/dev/null; sleep 2; [ -n "$APP" ] && kill -9 $APP 2>/dev/null; killall -CONT emulationstation; }
trap done_ EXIT
trap 'exit 0' INT TERM HUP
PYTHONPATH=/userdata/console-libs python3 $B/brick/start.py > $B/app.log 2>&1 &
APP=$!
PYTHONPATH=/userdata/console-libs python3 $B/brick/viewer.py $APP
tail -n 25 $B/app.log
