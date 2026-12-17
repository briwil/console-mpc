#!/bin/sh
# Finds out where Console gets stuck: runs it for at most 30 seconds without its screen, at low priority,
# stops it early if memory runs low, and keeps a log that survives a forced restart.
B=${B:-/userdata/console-brick}
L=$B/check.log
cd $B || exit 1
export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/var/run} CONSOLE_HOME=$B CONSOLE_DATA=$B/data CONSOLE_PLATFORM=move
export CONSOLE_PIDFILE=/tmp/console-check.pid CONSOLE_LIBJACK=$B/brick/libjack_brick.so
rm -f /tmp/console-check.pid
say() { echo "$@" | tee -a $L; sync; }
: > $L
say "start"
PYTHONPATH=${LIBS:-/userdata/console-libs} nice -n 10 python3 -u -c 'import faulthandler,runpy
faulthandler.dump_traceback_later(20)
runpy.run_path("mpc/mpc_app.py", run_name="__main__")' >> $L 2>&1 &
P=$!
i=0
while [ $i -lt 30 ] && kill -0 $P 2>/dev/null; do
  sleep 1; i=$((i+1))
  free_mb=$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)
  say "-- ${i}s free ${free_mb}MB $(grep -E 'VmRSS|Threads' /proc/$P/status 2>/dev/null | tr -s '\t\n' '  ')"
  [ $((i % 10)) = 5 ] && { top -b -n 1 -H 2>/dev/null | head -n 16 >> $L; sync; }
  [ "$free_mb" -lt 200 ] && { say "memory low: stopping"; break; }
done
kill -9 $P 2>/dev/null
say "end"
