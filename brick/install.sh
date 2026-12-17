#!/bin/sh
# Puts Console on the Brick in /userdata/console-brick (songs in its data folder are never touched).
set -e
B=/userdata/console-brick
R=https://github.com/briwil/console-mpc
T=$B/.dl
rm -rf $T; mkdir -p $T/src $B/console-src $B/data $B/brick
echo "1/4 code";   curl -fsSL $R/archive/refs/heads/main.tar.gz -o $T/src.tgz; tar --no-same-owner -xzf $T/src.tgz -C $T/src
S=$(echo $T/src/*)
echo "2/4 bridge"; curl -fsSL $R/releases/download/bridge-latest/mpc-bridge.tgz -o $T/bridge.tgz
echo "3/4 sounds (75 MB)"; curl -fsSL $R/releases/download/libs-latest/move-libs.tgz -o $T/libs.tgz
echo "4/4 unpacking"
mkdir -p $B/pi-app $B/move $B/tools/sim/stubs
cp -R $S/console/pi-app/. $B/pi-app/
cp -R $S/console/move/. $B/move/
cp -R $S/console/tools/sim/stubs/. $B/tools/sim/stubs/
find $B/pi-app -name "*.so" -delete
tar --no-same-owner -xzf $T/libs.tgz -C $B/pi-app --exclude='*/roms'     # (a shortcut in there, which the Brick's card format can't hold)
tar --no-same-owner -xzf $T/bridge.tgz -C $B
cp $B/mpc/libconsolecore.so $B/pi-app/core/
cp $B/mpc/libschwunghost.so $B/pi-app/schwung/
cp $B/mpc/libsampler.so $B/pi-app/drums/sampler/
for m in cyc snap duo; do [ -d $B/pi-app/drums/$m ] && cp $B/mpc/lib$m.so $B/pi-app/drums/$m/; done
cp $S/brick/jack_brick.so $B/brick/libjack_brick.so
cp $S/brick/*.py $S/brick/*.sh $B/brick/
find $B/pi-app $B/mpc -name "*.so" -exec touch -d "2035-01-01 00:00" {} +
rm -rf $T $B/console-src
sync
if [ -d /userdata/roms/ports ]; then
  printf '#!/bin/sh\nBRICK_FROM_MENU=1 sh %s/brick/run.sh\n' $B > /userdata/roms/ports/Console.sh
  echo "Added Console to the Ports menu (restart the Brick, or update the game list, to see it)."
fi
echo "Installed."
