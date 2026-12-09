#!/bin/sh
# Builds Console's own sound modules (modal, reso, chipfm, catch, sculpt) into <outdir>/lib<id>.so.
# Usage: native/build.sh <c++ compiler> <outdir> [extra flags]      (CI: aarch64-linux-gnu-g++, with -static-libstdc++ -static-libgcc)
set -e
CXX=${1:?compiler}; OUT=${2:?outdir}; shift 2
cd "$(dirname "$0")"
M=mutable
FLAGS="-std=c++17 -O2 -w -DTEST -I$M -shared -fPIC -fvisibility=hidden $*"
STM="$M/stmlib/dsp/*.cc $M/stmlib/utils/*.cc"
mkdir -p "$OUT"
$CXX $FLAGS modal/modal.cc $STM $M/elements/resources.cc $M/elements/dsp/*.cc -o "$OUT/libmodal.so"
$CXX $FLAGS reso/reso.cc $STM $M/rings/resources.cc $M/rings/dsp/*.cc -o "$OUT/libreso.so"
Y=ymfm
$CXX -std=c++17 -O2 -w -I$Y -shared -fPIC -fvisibility=hidden "$@" chipfm/chipfm.cc $Y/ymfm_opn.cpp $Y/ymfm_opl.cpp $Y/ymfm_adpcm.cpp $Y/ymfm_ssg.cpp $Y/ymfm_pcm.cpp -o "$OUT/libchipfm.so"
$CXX -std=c++17 -O2 -w -pthread -shared -fPIC -fvisibility=hidden "$@" catch/catch.cc -o "$OUT/libcatch.so"
$CXX $FLAGS -pthread sculpt/sculpt.cc $STM $M/clouds/resources.cc $M/clouds/dsp/*.cc $M/clouds/dsp/pvoc/*.cc -o "$OUT/libsculpt.so"
