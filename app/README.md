# Console, made for the Brick

One program for the sound, the buttons and the screen. It sits beside the old Console until it can do everything the old one
does; then the old one (and the Move and MPC screen code) is taken off.

Start: Ports menu > Console New. MENU quits. It works on copies of your songs (`/userdata/console-brick/app/data`): the project
the old Console had open last is copied in, and copied again whenever the old Console has changed it (which replaces changes
made here to that copy).

Files: `main.py` (buttons, screen, the loop), `sound.py` (the engine, play / stop, saving, insert effects), `song.py` (the
timeline), `songpage.py`, `bounce.py`, `draw.py`, `volume.py`. The sound engine and its fixes are still read from `pi-app`,
`mpc` and `brick` on the device; they move in here before the old app goes.

## Checklist

Every line of `brick/README.md`'s controls table and its sections has to work here before the switch.

- [x] Song page (timeline, SONG, LOOP, BOUNCE), Start to play, MENU to quit, volume bar
- [x] Sequencer (piano roll, playheads) and automation; the instrument boxes (opening one); L2 / R2 sections, L1 / R1 pages
- [x] Instrument list (choose, change, remove, show / hide) the sound page (all settings), synth presets, the envelope page, LFOs, insert effects, sends and the arpeggiator, the Sampler's picker and SAMPLE page
- [x] Face buttons as keys, record into the pattern (Select + X), locks while recording

Not carried over (the old Brick app had no button that reached them): punch FX, ENDLESS, the pad settings page.
- [x] Mixer, reverb, delay, song inserts
- [x] Tape (including inputs, recording)
- [x] Project menu (projects, names, export, settings, Link, update, missing samples)
- [x] Freeze log (app/lag.txt), the radio and MrSample's song screen (FROM RADIO / FROM SONG)
