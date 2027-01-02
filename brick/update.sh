#!/bin/sh
# Fetches the newest Console for the Brick and puts it in the Ports menu.  sh update.sh [commit]
# (Settings, songs and samples are left alone.)
set -e
B=/userdata/console-brick
T=/tmp/console-brick-update
RAW=https://raw.githubusercontent.com/briwil/console-mpc/${1:-main}
rm -rf $T; mkdir -p $T/app $T/pi $T/ports
get() { curl -fsSL --connect-timeout 10 --retry 2 --max-time 60 "$RAW/$1" -o "$2"; }
if pgrep -f "$B/brick/start.py" >/dev/null 2>&1 || pgrep -f "$B/app/main.py" >/dev/null 2>&1; then
  echo "Console is open: close it first (MENU), or use UPDATE CONSOLE in its menu."
  exit 1
fi

# ---- everything is fetched before anything is changed
for f in Silkscreen-Regular.ttf about.py autopage.py bounce.py canvas.py carry.py catchlink.py click.py draw.py endless.py endlessview.py envview.py freerec.py freshempty.py gridpage.py hints.py insertsafe.py knobpage.py lag.py listpage.py main.py mapview.py memtrim.py menuview.py mixpage.py pads.py pianopage.py pictures.py popups.py preset-names.json presetview.py projects.py radio-view.jpg radio.py radioapp.py radiod.py record.py redo.py relink.py run.sh safesave.py samplebrowse.py samplecache.py samplepage.py sequence.py song.py songpage.py songs.py songview.py sound.py soundview.py stopwatch.py tapedefaults.py tapedraw.py tapemem.py tapeview.py trimsave.py updater.py usbin.py volume.py wavepage.py; do
  echo "getting $f"
  get app/$f $T/app/$f
done
for f in jack_brick.so libflacslice.so; do
  echo "getting $f"
  get brick/$f $T/app/$f
done
mv $T/app/jack_brick.so $T/app/libjack_brick.so
get brick/run.sh $T/run.sh
get brick/tapescam.so $T/tapescam.so                # (with quieter noise: tapescam-noise.patch)
# (the parts of the sound engine that change now and then)
for f in autom.py curves.py notes.py sequencer.py effects.py; do
  echo "getting $f"
  get console/pi-app/$f $T/pi/$f
done
echo "getting pictures.tgz"                      # (the instruments' and effects')
get app/pictures.tgz $T/pictures.tgz
tar --no-same-owner -xzf $T/pictures.tgz -C $T/app
# (the sound core: BOUNCE on the song page needs the newest one)
echo "getting the sound core"
curl -fsSL --connect-timeout 10 --retry 2 --max-time 90 https://github.com/briwil/console-mpc/releases/download/bridge-latest/mpc-bridge.tgz -o $T/bridge.tgz \
  && tar --no-same-owner -xzf $T/bridge.tgz -C $T mpc/libconsolecore.so || true
echo "getting the menu pictures"
for n in console radio; do get brick/thumbs/$n.png $T/ports/$n.png || true; done

# ---- in it goes
echo "copying the files"
mkdir -p $B/app/data
cp -R $T/app/. $B/app/
cp $T/pi/*.py $B/pi-app/
M=$B/pi-app/schwung/modules/tapescam
[ ! -d $M ] || { cp $T/tapescam.so $M/tapescam.so.new && mv $M/tapescam.so.new $M/tapescam.so; }
if [ -f $T/mpc/libconsolecore.so ]; then
  cp $T/mpc/libconsolecore.so $B/pi-app/core/libconsolecore.so.new && mv $B/pi-app/core/libconsolecore.so.new $B/pi-app/core/libconsolecore.so
  touch -d "2035-01-01 00:00" $B/pi-app/core/libconsolecore.so
fi

# ---- the old Console (it lived in brick, move and mpc, its songs in data) goes. Songs, song timelines and presets this one hasn't
# got come along first; where both have one of the same name, this one's stays.
D=$B/app/data
if [ -d $B/data ]; then
  echo "taking the old Console off"
  mkdir -p $D/projects $D/songmode $D/kits
  for p in $B/data/projects/*; do
    [ -d "$p" ] || continue
    n=$(basename "$p")
    [ -e "$D/projects/$n" ] && continue
    mv "$p" "$D/projects/$n"
    [ ! -f "$B/data/songmode/$n.json" ] || mv "$B/data/songmode/$n.json" "$D/songmode/$n.json"
  done
  if [ -d $B/data/kits ]; then
    (cd $B/data/kits && find . -name "*.json") | while read -r f; do
      [ -e "$D/kits/$f" ] || { mkdir -p "$D/kits/$(dirname "$f")"; mv "$B/data/kits/$f" "$D/kits/$f"; }
    done
  fi
  for f in settings.json sample-folders.txt; do
    if [ -f $B/data/$f ] && [ ! -e $D/$f ]; then mv $B/data/$f $D/$f; fi
  done
  rm -f $D/hidden-projects.json $D/projects/*.from $D/songmode/*.from $D/kits.from $B/app/insert-fx.json.from
  rm -rf $B/data
fi
rm -rf $B/move $B/mpc $B/tools $B/radio-view.jpg $B/viewer.log $B/app.log $B/lag.txt $B/quit-time.txt $B/insert-fx.json
rm -rf $B/brick; mkdir -p $B/brick; cp $T/run.sh $B/brick/run.sh        # (the old Console looks for this once after updating; app/run.sh removes it)

# ---- the Ports menu
P=/userdata/roms/ports
if [ -d $P ]; then
  printf '#!/bin/sh\nBRICK_FROM_MENU=1 sh %s/app/run.sh\n' $B > $P/Console.sh
  printf '#!/bin/sh\nXDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/var/run} python3 %s/app/updater.py\n' $B > "$P/Update Console.sh"
  printf '#!/bin/sh\nXDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/var/run} python3 %s/app/radioapp.py\n' $B > $P/Radio.sh
  rm -f "$P/Console New.sh"
  for n in console radio; do
    mkdir -p $P/$n
    [ ! -f $T/ports/$n.png ] || cp $T/ports/$n.png $P/$n/cover.png
  done
  if [ -f $P/gamelist.xml ]; then
    python3 - "$P/gamelist.xml" <<'PYEOF' || true
import sys
from xml.etree import ElementTree as ET
path = sys.argv[1]
tree = ET.parse(path)
root = tree.getroot()
for game in root.findall("game"):
    if (game.findtext("path") or "") == "./Console New.sh":
        root.remove(game)
for sh, name, folder, desc in (("./Console.sh", "Console", "console", "A DIY music instrument OS: drums, synths, a sequencer, a tape and effects."),
                               ("./Radio.sh", "Radio", "radio", "Internet radio: browse stations by genre and country, and play them live.")):
    game = next((g for g in root.findall("game") if (g.findtext("path") or "") == sh), None)
    if game is None:
        game = ET.SubElement(root, "game")
        ET.SubElement(game, "path").text = sh
    for tag, text in (("name", name), ("desc", desc), ("image", "./%s/cover.png" % folder)):
        el = game.find(tag)
        if el is None:
            el = ET.SubElement(game, tag)
        el.text = text
try:
    ET.indent(tree, space="\t")
except AttributeError:
    pass
tree.write(path, encoding="utf-8", xml_declaration=True)
PYEOF
  fi
  echo "Console, Radio and Update Console are in the Ports menu."
fi
echo "finishing"
rm -rf $T
sync &                                       # (the card writes it out in its own time: the update does not wait for it)
echo "Updated."
