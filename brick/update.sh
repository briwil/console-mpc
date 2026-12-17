#!/bin/sh
# Updates only Console's Brick files (a few seconds, no big download) and adds it to the Ports menu.
set -e
B=/userdata/console-brick
T=/tmp/console-brick-update
rm -rf $T; mkdir -p $T
curl -fsSL https://github.com/briwil/console-mpc/archive/refs/heads/main.tar.gz -o $T/src.tgz
tar --no-same-owner -xzf $T/src.tgz -C $T
cp $T/*/brick/*.py $T/*/brick/*.sh $B/brick/
cp $T/*/brick/jack_brick.so $B/brick/libjack_brick.so
if [ -d /userdata/roms/ports ]; then
  printf '#!/bin/sh\nBRICK_FROM_MENU=1 sh %s/brick/run.sh\n' $B > /userdata/roms/ports/Console.sh
  echo "Console is in the Ports menu."
fi
rm -rf $T; sync
echo "Updated."
