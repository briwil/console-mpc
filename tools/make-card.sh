#!/bin/sh
# Builds the SD card zip: the folders "autorun" and "Console" to unzip onto the root of the card.
# usage: [PLUGINS=<console-plugins.tgz>] tools/make-card.sh <console folder of this repo> <libs.tgz> <bridge.tgz> <python.tgz> <out folder> [version]
#   libs.tgz    the synths / drum machines   ("libs-latest" release of briwil/console-mpc)
#   bridge.tgz  the MPC bridge + launcher     ("bridge-latest" release of briwil/console-mpc: mpc-bridge.tgz)
#   python.tgz  Python + numpy for the MPC    ("runtime-latest" release of briwil/console-mpc: mpc-python.tgz)
# Writes <out>/card/{autorun,Console}, and <out>/Console-MPC.zip.  The version defaults to "<bridge BUILD> | move <sha>".
set -eu
HERE=$(cd "$(dirname "$0")/.." && pwd)
CM=$1; LIBS=$2; BRIDGE=$3; PY=$4; OUT=$5; VER=${6:-}
# the firmware's fixed string that autorun.check is made with (the same one launcher/install-boot.sh uses)
SECRET=f7bed1c9-7e90-4731-9194-c996666b4331
OUT=$(mkdir -p "$OUT" && cd "$OUT" && pwd)
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
CARD=$OUT/card
rm -rf "$CARD" "$OUT/Console-MPC.zip"
mkdir -p "$CARD/autorun" "$CARD/Console/payload" "$T/console/tools/sim"

cp -R "$CM/pi-app" "$CM/move" "$T/console/"
[ -d "$CM/tools/sim/stubs" ] && cp -R "$CM/tools/sim/stubs" "$T/console/tools/sim/"
tar xzf "$LIBS" -C "$T/console/pi-app"
rm -rf "$T/console/move/manual" "$T/console/move/anim"
tar xzf "$BRIDGE" -C "$T/console"                       # -> console/mpc/ (bridge, launcher scripts, native screens)
[ -f "$T/console/mpc/boot.sh" ] || { echo "the bridge archive has no mpc/boot.sh"; exit 1; }
[ -f "$T/console/mpc/libconsolecore.so" ] && cp "$T/console/mpc/libconsolecore.so" "$T/console/pi-app/core/libconsolecore.so"        # (our sound core and module host: they hand the audio input to the GUITAR instrument)
[ -f "$T/console/mpc/libschwunghost.so" ] && cp "$T/console/mpc/libschwunghost.so" "$T/console/pi-app/schwung/libschwunghost.so"
[ -f "$T/console/mpc/libsampler.so" ] && cp "$T/console/mpc/libsampler.so" "$T/console/pi-app/drums/sampler/libsampler.so"        # (the Sampler: it reports the sample RANDOM played last)
[ -f "$T/console/mpc/libcyc.so" ] && cp "$T/console/mpc/libcyc.so" "$T/console/pi-app/drums/cyc/libcyc.so"        # (CYC)
[ -f "$T/console/mpc/libsnap.so" ] && cp "$T/console/mpc/libsnap.so" "$T/console/pi-app/drums/snap/libsnap.so"        # (SNAP)
[ -f "$T/console/mpc/libduo.so" ] && cp "$T/console/mpc/libduo.so" "$T/console/pi-app/drums/duo/libduo.so"        # (DUO)
for m in modal reso chipfm catch sculpt; do [ -f "$T/console/mpc/lib$m.so" ] && cp "$T/console/mpc/lib$m.so" "$T/console/pi-app/schwung/modules/$m/dsp.so"; done     # (MODAL, RESO, CHIPFM, CATCH)
[ -f "$T/console/mpc/vst2fx.so" ] && { cp "$T/console/mpc/vst2fx.so" "$T/console/pi-app/schwung/modules/stompbox/vst2fx.so"; cp "$T/console/mpc/vst2fx.so" "$T/console/pi-app/schwung/modules/guitar/dsp.so"; }     # (the VST2 plugin host: STOMPBOX in the insert list, and the GUITAR instrument)
if [ -f "$T/console/mpc/vst2fx.so" ]; then             # every plug-in module gets the host (an effect: vst2fx.so; an instrument: dsp.so)
  for m in "$T"/console/pi-app/schwung/modules/*/; do
    [ -f "$m/plugin.txt" ] || continue
    if grep -q audio_fx "$m/module.json" 2>/dev/null; then cp "$T/console/mpc/vst2fx.so" "$m/vst2fx.so"; else cp "$T/console/mpc/vst2fx.so" "$m/dsp.so"; fi
  done
fi
find "$T" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true
find "$T" -name '._*' -delete 2>/dev/null || true
if [ -z "$VER" ]; then
  SHA=$(cat "$CM/SOURCE_COMMIT" 2>/dev/null || echo "?")
  CSHA=$(git -C "$HERE" rev-parse --short HEAD 2>/dev/null || echo "?")
  VER="v$(cat "$HERE/VERSION" 2>/dev/null || echo 0) | $(cat "$T/console/mpc/BUILD" 2>/dev/null || date -u +%F) | console $SHA | card $CSHA"        # (changes with every card build: the Sample installs it)
fi
COPYFILE_DISABLE=1 tar czf "$CARD/Console/payload/console.tgz" -C "$T" console
cp "$PY" "$CARD/Console/payload/python.tgz"
sha256sum "$PY" | cut -c1-16 > "$CARD/Console/payload/PYTHON_VERSION"
# the plug-ins (our own copy: the "plugins-latest" release of this repo), installed into console/plugins by install.sh
if [ -n "${PLUGINS:-}" ] && [ -f "$PLUGINS" ]; then
  cp "$PLUGINS" "$CARD/Console/payload/plugins.tgz"
  sha256sum "$PLUGINS" | cut -c1-16 > "$CARD/Console/payload/PLUGINS_VERSION"
fi
( cd "$CARD/Console/payload" && sha256sum console.tgz python.tgz $([ -f plugins.tgz ] && echo plugins.tgz) > SHA256SUMS )
printf '%s\n' "$VER" > "$CARD/Console/VERSION"
cp "$HERE/card/Console/install.sh" "$HERE/card/Console/README.txt" "$CARD/Console/"
[ -f "$HERE/launcher/install-screens.raw" ] && cp "$HERE/launcher/install-screens.raw" "$CARD/Console/"   # the progress pictures (tools/make-install-screens.py)
mkdir -p "$CARD/Console/licenses"                      # the licences travel with the files (GPL v3 + the third-party notices)
cp "$HERE/LICENSE" "$CARD/Console/licenses/LICENSE-console-mpc.txt"
[ -f "$CM/LICENSE" ] && cp "$CM/LICENSE" "$CARD/Console/licenses/LICENSE-console.txt"
[ -f "$CM/THIRD-PARTY-NOTICES.md" ] && cp "$CM/THIRD-PARTY-NOTICES.md" "$CARD/Console/licenses/THIRD-PARTY-NOTICES.md"
find "$T/console/pi-app" \( -name 'LICENSE*' -o -name 'COPYING*' -o -name 'NOTICE*' \) -type f 2>/dev/null | head -n 100 | while read -r f; do
  n=$(echo "${f#"$T"/console/pi-app/}" | tr '/' '_'); cp "$f" "$CARD/Console/licenses/$n" 2>/dev/null || true
done
cp "$HERE/card/autorun/"* "$CARD/autorun/"
chmod +x "$CARD/Console/install.sh" "$CARD/autorun/"*.sh
{ cat "$CARD/autorun/autorun.json" "$CARD/autorun/autorun.sh"; printf '%s' "$SECRET"; } | sha256sum | cut -d' ' -f1 | tr -d '\n' > "$CARD/autorun/autorun.check"
( cd "$CARD" && zip -qr -X "$OUT/Console-MPC.zip" autorun Console )
echo "version: $VER"
ls -l "$OUT/Console-MPC.zip"
