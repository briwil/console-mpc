#!/bin/sh
# Puts Console on the Brick in /userdata/console-brick (songs, in app/data, are never touched).
set -e
B=/userdata/console-brick
R=https://github.com/briwil/console-mpc
T=$B/.dl
rm -rf $T; mkdir -p $T/src
echo "1/4 code";   curl -fsSL $R/archive/refs/heads/main.tar.gz -o $T/src.tgz; tar --no-same-owner -xzf $T/src.tgz -C $T/src
S=$(echo $T/src/*)
echo "2/4 bridge"; curl -fsSL $R/releases/download/bridge-latest/mpc-bridge.tgz -o $T/bridge.tgz
echo "3/4 sounds (75 MB)"; curl -fsSL $R/releases/download/libs-latest/move-libs.tgz -o $T/libs.tgz
echo "4/4 unpacking"
mkdir -p $B/pi-app
cp -R $S/console/pi-app/. $B/pi-app/
find $B/pi-app -name "*.so" -delete
tar --no-same-owner -xzf $T/libs.tgz -C $B/pi-app --exclude='*/roms'     # (a shortcut in there, which the Brick's card format can't hold)
tar --no-same-owner -xzf $T/bridge.tgz -C $T
cp $T/mpc/libconsolecore.so $B/pi-app/core/
cp $T/mpc/libschwunghost.so $B/pi-app/schwung/
cp $T/mpc/libsampler.so $B/pi-app/drums/sampler/
for m in cyc snap duo; do [ -d $B/pi-app/drums/$m ] && cp $T/mpc/lib$m.so $B/pi-app/drums/$m/; done
find $B/pi-app -name "*.so" -exec touch -d "2035-01-01 00:00" {} +
cp $S/brick/update.sh /tmp/console-update.sh
rm -rf $T
sh /tmp/console-update.sh                       # the app itself, and the Ports menu
echo "Installed (restart the Brick, or update the game list, to see it)."
