#!/bin/sh
# Finds out where Console gets stuck: runs it for at most 30 seconds without its screen, at low priority,
# stops it early if memory runs low, and keeps a log that survives a forced restart.
B=${B:-/userdata/console-brick}
L=$B/check.log
cd $B || exit 1
export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/var/run} CONSOLE_HOME=$B CONSOLE_DATA=$B/data CONSOLE_PLATFORM=move
export OPENBLAS_NUM_THREADS=1 CONSOLE_PIDFILE=/tmp/console-check.pid CONSOLE_LIBJACK=$B/brick/libjack_brick.so
rm -f /tmp/console-check.pid
find $B/pi-app $B/mpc -name "*.so" -exec touch -d "2035-01-01 00:00" {} +
say() { echo "$@" | tee -a $L; sync; }
: > $L
say "start"
PYTHONPATH=${LIBS:-/userdata/console-libs} nice -n 10 python3 -u $B/brick/trace.py >> $L 2>&1 &
P=$!
i=0
while [ $i -lt 30 ] && kill -0 $P 2>/dev/null; do
  sleep 1; i=$((i+1))
  dmesg 2>/dev/null | tail -n 30 > $B/dmesg.txt
  free_mb=$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)
  say "-- ${i}s free ${free_mb}MB $(grep -E 'VmRSS|Threads' /proc/$P/status 2>/dev/null | tr -s '\t\n' '  ')"
  [ $((i % 10)) = 5 ] && { top -b -n 1 -H 2>/dev/null | head -n 16 >> $L; sync; }
  [ "$free_mb" -lt 200 ] && { say "memory low: stopping"; break; }
done
kill -9 $P 2>/dev/null
say "end"
