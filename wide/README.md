# Console's wide screen

A Raspberry Pi 5 with the Waveshare 7.9" screen (1280 x 400) shows Console from the MPC Sample, wider: the tape,
the tape zoom, the sound pages, the instruments, the song, the mixer, FX and inserts, LFOs, automation and the two
sequencers have pages of their own; every other page is the Sample's screen made bigger, with the tape beside it. Tap the screen to keep it on the tape (TAPE LOCK); tap again to follow the
Sample again.

## Setting up the Pi (once)

1. With Raspberry Pi Imager, write **Raspberry Pi OS Lite (64-bit)** to the SD card. In its settings, set a user
   name and password, your Wi-Fi, and turn on SSH.
2. Put the card in the Pi, connect the screen (HDMI and its USB cable) and power the Pi with its own 27 W supply.
3. From your Mac: `ssh <user>@<the Pi's name>.local`, then:

       curl -fsSL https://raw.githubusercontent.com/briwil/console-mpc/main/wide/install.sh | sudo bash

4. The screen shows CONSOLE and "PLUG IN THE SAMPLE". Plug the Sample's USB-C into one of the Pi's USB ports.

The same command updates it later. If the picture is sideways or upside down: `sudo nano /etc/default/console-wide`,
set `CONSOLE_WIDE_ROTATE=90` (or 270), then `sudo systemctl restart console-wide`.

## The clock

Without the Sample plugged in, the screen is a clock. Its settings page is at http://consolepi.local:8080 (or the Pi's
address, :8080) on the home Wi-Fi: colours for the time, the date and the background, the sizes, and the fonts (upload a
.ttf or .otf; the time, the date, the headline and its source each have their own). The settings and fonts live in /var/lib/console-wide, kept through updates.

News: every minute (by default) the clock slides over to three headlines for 20 seconds, each under its source, then
slides back; the next three are different. The feeds (NPR, BBC, the LA Times and Hacker News to start) are fetched
every 15 minutes; on the same page: news on or off, the two timings, and the feeds (NAME | address, one a line).

Tap a headline to read it on the screen: a QR code at the top opens it on your phone, a swipe up or down scrolls it,
a tap closes it (it closes on its own after 3 minutes untouched). Every third time, the headlines go back to the clock
by way of a QR code to the settings page. If taps land in the wrong place: /tmp/console-touch.txt on the Pi shows
the first touches; `CONSOLE_WIDE_TOUCH=0/90/180/270` (and `CONSOLE_WIDE_TOUCH_FLIP=x` or `y`) in
/etc/default/console-wide turns them.

## Ableton Link

The Pi also gives the Sample Ableton Link, over the Pi's Wi-Fi: on the Sample, SETTINGS > SYNC > LINK. Tempo, bars and
start / stop are then shared with Ableton Live, phone apps and anything else with Link on the same Wi-Fi, as on the Move.
The installer builds Ableton's Link on the Pi once (a few minutes) and runs it as the service console-link
(linkd.py). It tells the Sample where Link's timeline is about 100 times a second over the cable; the Sample
(mpcui/pilink.py) works the beat out for its own clock. Without the Pi plugged in, LINK on the Sample leads alone.

## Bluetooth MIDI

**Off for now.** Its looking for keyboards took the Pi off the Wi-Fi (the Pi's Bluetooth and Wi-Fi share one radio), so the
installer leaves it switched off until that's fixed.

The Pi connects Bluetooth MIDI keyboards and controllers for the Sample: switch one on (in its Bluetooth or pairing mode,
if it has one) and within half a minute it plays the instrument you're on, as a keyboard on the Sample's MIDI IN port
does (a synth: the notes as played; a drum machine: notes 36-51 are drums 1-16; SEQ RECORD records them). It reconnects by
itself. The service console-btmidi (btmidi.py) reads the keyboard through BlueZ and sends plain MIDI to the Sample over
the cable (UDP port 8739, read by the bridge). While nothing is connected it looks for 8 seconds in every 30, so the
Wi-Fi (and Link) is left alone. To see what it's doing: `journalctl -u console-btmidi -f`.

## Power

The Pi powers the Sample over the same cable (and the screen too). With the official 27 W supply the Pi gives its USB
ports up to 1.6 A in all; the Sample may charge slowly or only hold its level while you play.

## How it works

The Sample (mpcui/widescreen.py) answers on its USB network, 192.168.155.1 port 8737: `/wide` (what's going on, as
JSON) and `/frame` (its screen). This program (wide.py) asks about 15 times a second and draws with Pillow straight
into the screen's framebuffer. `python3 wide.py --test out.png` draws every page from made-up data, without a screen.
