#!/bin/sh
# Loads the drum synth in small steps to find which one hangs. The log (ladder.log) survives a forced restart.
B=${B:-/userdata/console-brick}
L=$B/ladder.log
cd $B/pi-app || exit 1
export CONSOLE_HOME=$B CONSOLE_DATA=$B/data CONSOLE_PLATFORM=move OPENBLAS_NUM_THREADS=1
export PYTHONPATH=${LIBS:-/userdata/console-libs}
: > $L
step() {
  echo "== $1" | tee -a $L; sync; sleep 2
  if timeout -s KILL 30 python3 -u -c "$2" >> $L 2>&1; then echo "   ok" | tee -a $L; else echo "   FAILED" | tee -a $L; fi
  sync
}
step "1 numpy" 'import numpy'
step "2 drum library alone" 'import ctypes; ctypes.CDLL("./drums/libdrums.so")'
step "3 numpy, then drum library" 'import numpy, ctypes; ctypes.CDLL("./drums/libdrums.so")'
touch drums/*.so
step "4 drum module" 'import drums; print(drums.AVAILABLE)'
echo "done" | tee -a $L; sync
