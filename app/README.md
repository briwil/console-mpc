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

Compared side by side with the old app, screen by screen, with the same button presses (December 29).
Changed since: METRONOME and COUNT IN really click (`click.py`, `brick/jack_brick.c`); INPUT is OFF / USB, sound from a USB
interface (`usbin.py`); the map plays between all four sections (`mapview.py`, NO ANIMATION turns it off).

A Launchpad (Mini MK3, X, Pro MK3, and the older Mini / S) or any MIDI keyboard goes in the Brick's TOP port (`pads.py`). It plays the
instrument you are on and records with Select + X. Launchpad: synths in their scale, a row up is a fourth, roots yellow; drums the
bottom left 4 x 4. Its square buttons: the arrows are the d-pad;
Session, Drums, Keys, User go to the sound page, the sequencer, the mixer, the tape; "Stop Solo Mute" is shift. Shift + up / down: an
octave; + left / right: L2 / R2; + Keys: metronome; + User: undo. Down the right side:
play / stop, record (into the pattern; on the tape page, onto the tape), then A, B, X, Y, Select as on the Brick. With one plugged in the sequencer's top menu has ENDLESS (`endlessview.py`):
A adds notes / done, X rest, Y longer, B takes one off; while it plays, a synth's pads move the line.

Not carried over: the Sampler's TRIM page (its settings are on SAMPLE); punch FX and the pad settings page.
- [x] Mixer, reverb, delay, song inserts
- [x] Tape (including inputs, recording)
- [x] Project menu (projects, names, export, settings, Link, update, missing samples)
- [x] Freeze log (app/lag.txt), the radio and MrSample's song screen (FROM RADIO / FROM SONG)
