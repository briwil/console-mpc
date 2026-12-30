#!/bin/sh
# Updates only Console's Brick files (about 100 KB) and adds it to the Ports menu.  sh update.sh [commit]
set -e
B=/userdata/console-brick
T=/tmp/console-brick-update
RAW=https://raw.githubusercontent.com/briwil/console-mpc/${1:-main}/brick
rm -rf $T; mkdir -p $T
for f in start.py viewer.py rollview.py roll.py trace.py updater.py nav.py envpage.py soundlist.py popups.py relink.py songs.py radio.py radiod.py radioapp.py wavepage.py bounce.py timeline.py lag.py samplecache.py volume.py trimsave.py lists.py run.sh check.sh update.sh jack_brick.so libflacslice.so; do
  echo "getting $f"
  curl -fsSL --connect-timeout 10 --retry 2 --max-time 40 $RAW/$f -o $T/$f
done
# (shared code the Brick files lean on lives in Console's own pi-app folder: the update brings that one too)
echo "getting autom.py"
curl -fsSL --connect-timeout 10 --retry 2 --max-time 40 https://raw.githubusercontent.com/briwil/console-mpc/${1:-main}/console/pi-app/autom.py -o $T/autom.py.new
cp $T/*.py $T/*.sh $B/brick/
cp $T/autom.py.new $B/pi-app/autom.py
echo "getting curves.py"
curl -fsSL --connect-timeout 10 --retry 2 --max-time 40 https://raw.githubusercontent.com/briwil/console-mpc/${1:-main}/console/pi-app/curves.py -o $T/curves.py.new
cp $T/curves.py.new $B/pi-app/curves.py
echo "getting notes.py"
curl -fsSL --connect-timeout 10 --retry 2 --max-time 40 https://raw.githubusercontent.com/briwil/console-mpc/${1:-main}/console/pi-app/notes.py -o $T/notes.py.new
cp $T/notes.py.new $B/pi-app/notes.py
echo "getting sequencer.py"
curl -fsSL --connect-timeout 10 --retry 2 --max-time 40 https://raw.githubusercontent.com/briwil/console-mpc/${1:-main}/console/pi-app/sequencer.py -o $T/sequencer.py.new
cp $T/sequencer.py.new $B/pi-app/sequencer.py
echo "getting effects.py"
curl -fsSL --connect-timeout 10 --retry 2 --max-time 40 https://raw.githubusercontent.com/briwil/console-mpc/${1:-main}/console/pi-app/effects.py -o $T/effects.py.new
cp $T/effects.py.new $B/pi-app/effects.py
# (the sound-page style, with the thin box round each setting: wherever the Brick keeps Console's soundpage.py)
echo "getting soundpage.py"
curl -fsSL --connect-timeout 10 --retry 2 --max-time 40 https://raw.githubusercontent.com/briwil/console-mpc/${1:-main}/mpcui/soundpage.py -o $T/soundpage.py.new
echo "looking for soundpage.py"
for f in $(find $B/mpc -name soundpage.py 2>/dev/null); do cp $T/soundpage.py.new $f; done
# (Console's own font, kept beside the Brick's files so the screens never lose it)
echo "getting Silkscreen font"
curl -fsSL --connect-timeout 10 --retry 2 --max-time 40 https://raw.githubusercontent.com/briwil/console-mpc/${1:-main}/mpcui/fonts/Silkscreen-Regular.ttf -o $T/Silkscreen-Regular.ttf && cp $T/Silkscreen-Regular.ttf $B/brick/Silkscreen-Regular.ttf
# (the tape page's drawing, grid lines and all: wherever the Brick keeps Console's tapepage.py)
echo "getting tapepage.py"
curl -fsSL --connect-timeout 10 --retry 2 --max-time 40 https://raw.githubusercontent.com/briwil/console-mpc/${1:-main}/mpcui/tapepage.py -o $T/tapepage.py.new
echo "looking for tapepage.py"
for f in $(find $B/mpc -name tapepage.py 2>/dev/null); do cp $T/tapepage.py.new $f; done
# (the sound core: BOUNCE on the song page needs the newest one)
echo "getting the sound core"
if curl -fsSL --connect-timeout 10 --retry 2 --max-time 90 https://github.com/briwil/console-mpc/releases/download/bridge-latest/mpc-bridge.tgz -o $T/bridge.tgz \
   && tar --no-same-owner -xzf $T/bridge.tgz -C $T mpc/libconsolecore.so; then
  cp $T/mpc/libconsolecore.so $B/pi-app/core/libconsolecore.so.new && mv $B/pi-app/core/libconsolecore.so.new $B/pi-app/core/libconsolecore.so
  touch -d "2035-01-01 00:00" $B/pi-app/core/libconsolecore.so
fi
echo "copying the last files"
cp $T/jack_brick.so $B/brick/libjack_brick.so
cp $T/libflacslice.so $B/brick/libflacslice.so
# (the radio picture the Radio app shows: kept beside Console's files)
echo "getting the radio picture"
curl -fsSL --connect-timeout 10 --retry 2 --max-time 40 $RAW/radio-view.jpg -o $T/radio-view.jpg && cp $T/radio-view.jpg $B/radio-view.jpg || true
# (the menu's pictures for Console and Radio: the Ports list shows them as it does Doom's)
echo "getting the menu pictures"
P=/userdata/roms/ports
for n in console radio; do
  mkdir -p $P/$n
  curl -fsSL --connect-timeout 10 --retry 2 --max-time 40 $RAW/thumbs/$n.png -o $T/$n.png && cp $T/$n.png $P/$n/cover.png || true
done
if [ -f $P/gamelist.xml ]; then
  python3 - "$P/gamelist.xml" <<'PYEOF' || true
import sys
from xml.etree import ElementTree as ET
path = sys.argv[1]
tree = ET.parse(path)
root = tree.getroot()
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
if [ -d /userdata/roms/ports ]; then
  printf '#!/bin/sh\nBRICK_FROM_MENU=1 sh %s/brick/run.sh\n' $B > /userdata/roms/ports/Console.sh
  printf '#!/bin/sh\nXDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/var/run} python3 %s/brick/updater.py\n' $B > "/userdata/roms/ports/Update Console.sh"
  printf '#!/bin/sh\nXDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/var/run} python3 %s/brick/radioapp.py\n' $B > /userdata/roms/ports/Radio.sh
  echo "Console, Radio and Update Console are in the Ports menu."
fi
# (the new Console, made only for the Brick: beside the old one, its own songs in app/data)
mkdir -p $B/app
for f in main.py sound.py song.py songpage.py bounce.py draw.py volume.py sequence.py pianopage.py autopage.py listpage.py soundview.py envview.py presetview.py gridpage.py samplebrowse.py samplepage.py mixpage.py canvas.py tapedraw.py tapeview.py redo.py relink.py tapemem.py safesave.py projects.py menuview.py pictures.py songview.py lag.py record.py knobpage.py click.py pads.py endlessview.py usbin.py mapview.py run.sh; do
  echo "getting app/$f"
  curl -fsSL --connect-timeout 10 --retry 2 --max-time 40 https://raw.githubusercontent.com/briwil/console-mpc/${1:-main}/app/$f -o $T/app-$f
done
for f in main.py sound.py song.py songpage.py bounce.py draw.py volume.py sequence.py pianopage.py autopage.py listpage.py soundview.py envview.py presetview.py gridpage.py samplebrowse.py samplepage.py mixpage.py canvas.py tapedraw.py tapeview.py redo.py relink.py tapemem.py safesave.py projects.py menuview.py pictures.py songview.py lag.py record.py knobpage.py click.py pads.py endlessview.py usbin.py mapview.py run.sh; do cp $T/app-$f $B/app/$f; done
cp $T/Silkscreen-Regular.ttf $B/app/Silkscreen-Regular.ttf 2>/dev/null || true
if [ -d /userdata/roms/ports ]; then
  printf '#!/bin/sh\nBRICK_FROM_MENU=1 sh %s/app/run.sh\n' $B > "/userdata/roms/ports/Console New.sh"
fi
echo "finishing"
rm -rf $T
sync &                                       # (the card writes it out in its own time: the update does not wait for it)
echo "Updated."
