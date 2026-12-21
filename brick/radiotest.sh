#!/bin/sh
# Radio test: finds a popular station, tries to hear it through the Brick's speaker for 8 seconds, then records 5 seconds to a file.
# Nothing is installed or changed. Run it while Console is open.
echo "--- station"
U=$(curl -s -m 15 'https://de1.api.radio-browser.info/json/stations/search?limit=1&order=clickcount&reverse=true&hidebroken=true&codec=MP3' | python3 -c 'import sys,json; d=json.load(sys.stdin)[0]; print(d["url_resolved"])')
echo "$U"
echo "--- sound devices"
aplay -l 2>&1 | head -6
echo "--- play 8 s (do you hear it?)"
ffmpeg -loglevel error -t 8 -i "$U" -f alsa default 2>&1 | tail -3
echo "play exit: $?"
echo "--- record 5 s"
ffmpeg -loglevel error -y -t 5 -i "$U" -ac 2 -ar 44100 /tmp/radiotest.wav 2>&1 | tail -3
ls -l /tmp/radiotest.wav
echo "--- done"
