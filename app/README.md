# Console, made for the Brick

One program for the sound, the buttons and the screen. It replaced the old Console (the Move's screens shown on the Brick) on
December 30, 2026.

Start: Ports menu > Console. MENU quits. Songs, presets and settings: `/userdata/console-brick/app/data`.

Files: `main.py` (buttons, screen, the loop), `sound.py` (the engine, play / stop, saving, insert effects), `song.py` (the
timeline), a file per page, `draw.py` (letters and drawing), `radioapp.py` (Radio), `updater.py` (Update Console). The sound
engine is `pi-app` beside it. `pictures.tgz` has the instruments' and effects' pictures (from `console/move/instimg`, `fximg`).
A new file here has to be added to the list in `brick/update.sh`.

The controls are in `brick/README.md`.

A Launchpad (Mini MK3, X, Pro MK3, and the older Mini / S) or any MIDI keyboard goes in the Brick's TOP port (`pads.py`). It plays the
instrument you are on and records with Select + X. Launchpad: synths in their scale, a row up is a fourth, roots yellow; drums the
bottom left 4 x 4. Its square buttons: the arrows are the d-pad;
Session, Drums, Keys, User go to the instrument, the song, the mixer, the tape, and pressed again round that section's pages; "Stop Solo Mute" is shift. Shift + up / down: an
octave; + left / right: L2 / R2; + Keys: metronome; + User: undo. Down the right side:
play / stop, record (into the pattern; on the tape page, onto the tape), then A, B, X, Y, Select as on the Brick. The top two rows are the page's settings: a pad picks one, up / down
change it (more than 16: right, past the last one, brings the next 16). On the sequencer's piano roll the top two rows are 16 steps with every
note together and the two under them the same 16 of the lane the cursor is on (faint where empty). A tap on an empty step puts a
note there (top rows: the notes held on the pads, or the one last played); a step with a note sounds while held (drums: once, when
stopped), and a quick tap takes it off (top rows: all of that step's notes). Held, up / down is the velocity and left / right the
chance; shift + left / right is another drum or note. Lanes of different lengths each end where they do, and the top rows then
show no playhead. Shift + Session on the sequencer page opens
its menu, and again goes round it; any pad or A chooses (A only, when notes would be erased).
PLAYHEADS: top row 1-4 pick a playhead, 5-8 turn them on / off; second row the picked one's settings (the arrows: pick, change; right goes on
to the next eight). A playhead's pad held + the lowest and highest note or drum: what it reads. Shift: the steps, as many rows as the pattern
needs: a tap is a step of the drum or note last played, two held are the first and last step it reads.
ENDLESS: choosing it starts adding notes, record turns that off and on; the top 2 to 4 rows are the line: tap a place to go on from there. With one plugged in the sequencer's top menu has ENDLESS (`endlessview.py`):
A adds notes / done, X rest, Y longer, B takes one off; while it plays, a synth's pads move the line.

Not carried over: the Sampler's TRIM page (its settings are on SAMPLE); punch FX and the pad settings page.
