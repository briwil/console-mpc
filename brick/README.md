# Console on the TrimUI Brick Hammer (first test build)

Runs on Knulli. Needs numpy unpacked in `/userdata/console-libs` (the Brick has no pip).

- Install (about 80 MB): `curl -fsSL https://raw.githubusercontent.com/briwil/console-mpc/main/brick/install.sh | sh`
- Update the Brick files only: `curl -fsSL https://raw.githubusercontent.com/briwil/console-mpc/main/brick/update.sh | sh`
- Start: the Ports menu (Console), or `sh /userdata/console-brick/brick/run.sh` over ssh.

## Controls

| Button | Does |
|---|---|
| R1 | instruments, then sound, then sequencer |
| L1 / L2 / R2 | tape / mixer and effects / song |
| Select + A | change or remove the picked instrument |
| A / B | choose / back |
| Start | play, stop |
| Y | project menu |
| Select | shift |
| Menu | save and quit |

D-pad: on the instrument list it moves around the grid. On a drum sound page left/right picks a setting and
up/down changes it. On the sequencer left/right picks the step, up/down picks the drum, A turns the step on or off.

## If it locks up

Starting another program from inside Console hung the Brick, so `start.py` blocks that (no compiling, no export).
`check.sh` runs Console for 30 seconds without the screen and keeps `check.log` and `trace.log`.
