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

## Power

The Pi powers the Sample over the same cable (and the screen too). With the official 27 W supply the Pi gives its USB
ports up to 1.6 A in all; the Sample may charge slowly or only hold its level while you play.

## How it works

The Sample (mpcui/widescreen.py) answers on its USB network, 192.168.155.1 port 8737: `/wide` (what's going on, as
JSON) and `/frame` (its screen). This program (wide.py) asks about 15 times a second and draws with Pillow straight
into the screen's framebuffer. `python3 wide.py --test out.png` draws every page from made-up data, without a screen.
