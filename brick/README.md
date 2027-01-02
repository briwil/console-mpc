# Console on the TrimUI Brick Hammer

The app is in `../app` (see its README). This folder has the installer, the updater script, the sound driver (`jack_brick.c`) and the FLAC reader;
`relink.py`, `envpage.py`, `samplerx.py`, `trimsave.py` and `songs.py` are only here for the MPC build.

Runs on Knulli. Needs numpy unpacked in `/userdata/console-libs` (the Brick has no pip).

- Install (about 80 MB): `curl -fsSL https://raw.githubusercontent.com/briwil/console-mpc/main/brick/install.sh | sh`
- Update: `curl -fsSL https://raw.githubusercontent.com/briwil/console-mpc/main/brick/update.sh | sh`
- Start: the Ports menu (Console), or `sh /userdata/console-brick/app/run.sh` over ssh.

## Controls

| Button | Does |
|---|---|
| L2 / R2 | section: Instrument, Song, Mixer, Tape |
| Instrument list: patterns | each box shows its instrument's pattern. L1 / R1: all on the same one (the picked one's first, then the previous / next); hold X + up / down: only the picked one's |
| Instrument list: A | opens the slot (or chooses in a picker) when you let go; hold A for CHANGE INSTRUMENT / REMOVE |
| Choosing an instrument | DRUMS or SYNTH first (up / down, A), then its row, left / right round and round; up / down or B goes back to the two boxes. EDIT, the last in each row, shows or hides that row's instruments |
| MrSample: push a FLAC in its sample list | the song screen: the cover, A play / pause, left / right 2 seconds, up / down 10, L1 / R1 15; X sets the in point, Y the out point, START asks for a name (the song and the times, to change; START again saves) and saves the piece as a WAV in `/userdata/console-samples/From songs`, loaded into MrSample; B leaves (the saved piece, or the old sample, stays loaded) |
| Sampler: SAMPLE page (between the sound page and the envelope) | the 16 boxes and the drum's waveform, in two sections: X goes between them. Boxes: left / right pick the drum (on through both rows), up / down the other row, A the sample picker. Waveform: A picks the IN or the OUT point, left / right moves it, up / down zooms in and out; Y hears the drum, Select + Y puts the whole sample back, Select + X turns NORMALIZE on or off (the loudest point of the part between IN and OUT is brought up to nearly full; the file is not changed). The drum plays only the part between IN and OUT; the points are kept for the file (`/userdata/console-trims.json`). The sound page no longer has its small waveform |
| Sampler: envelope page | the boxes, then ATTACK and DECAY (up / down between them as on the sound page, left / right picks one, hold A + up / down changes it). ATTACK is a fade in of up to half a second, per drum, saved with the kit |
| Sampler: push the wheel / Select + A on a drum, then FROM SONG | the same song screen for the drum (the row fills the sample you were last on: SAMPLE 1 / 2 ...). The Sampler can't play a FLAC, so the song plays in 12 second windows (a short gap between them) and a saved piece can be 12 seconds at most. START asks for a name, then saves the piece as a WAV in `From songs` and puts it in that drum's sample; you stay on the same drum for more pieces. The drum's START is 0 while the screen is up |
| Sampler sound page | 2 rows of 8 boxes, one per drum (outlined: has a sample; white frame: the one you are on). The selector starts on the boxes; up / down move it through the boxes and the settings, left / right along a row. A on a box: that drum's sample picker. On a setting, hold A + up / down changes it. X jumps between the boxes and the setting you were on. Select + A: the picker from anywhere; Select + left / right: next drum. (Plain A and X play no pad here) |
| L1 / R1 | page within the section (instrument: sound pages, sequencer, automation, LFO, insert and send pages, arpeggiator, pads; tape: tape, zoomed, inputs) |
| Select + A | change or remove the picked instrument |
| Sound pages: Y / B / A / X | play four drums, or steps 1-4 of the scale (on a sampler A still chooses the sample) |
| Sound pages: hold one of those + left / right | give that button the next drum, or the next note of the scale (synths: up / down jumps 4 notes) |
| Mixer, reverb, delay, song inserts | d-pad: left / right picks, up / down changes (mixer: Select + up / down pans) |
| L3 (away from the tape) | back to the instrument list |
| Sound pages: Select + X | record what you play into the pattern |
| A / B | choose / back to the instrument list |
| Start | play, stop |
| Tape: left / right, up / down | move the tape head, pick a track |
| Tape: A / B / X / Y | splice (again on a join: rejoin) / copy / cut / drop; hold B or X and press left / right for several pieces |
| Tape: Select + A | head back to the beginning |
| Tape: Select + left / right | move the head one bar |
| Tape: Select + L1 / R1 | set the in / out point at the head |
| Tape: Select + L2 | clear the in and out points |
| Tape: Select + up / down | finer / coarser grid (1/4 to 1/32) |
| Tape: Select + X / Start | loop on/off / record |
| L3 on the tape | arm / disarm the picked track (none armed: the picked one records) |
| R3 | project menu |
| R3 menu: EXPORT PROJECT / IMPORT PROJECT | the open project as one .zip, its samples included, in `/userdata/exports` / a .zip like that, or a project's folder, as a new project |
| Tape inputs page | A swaps mono / stereo; hold A + up / down changes an input |
| Sequencer: hold A on a note + d-pad | move it (dropping it on a note replaces that one) |
| Sequencer: hold X on a note + left / right | change its length (synths) |
| Sequencer: the SPEED box at the top (up past the top row, or X, then left): hold A + d-pad | the pattern slower / faster, 1/16X to 2X (1X: a step is 1/16) |
| Sequencer: Select + left / right | previous / next pattern |
| Sequencer: Select + up | copy the pattern into the next empty one |
| Automation: A on the + below the rows | add a setting (left / right picks the drum) |
| Automation: A on a step | put a value there, or take it off |
| Automation: hold A + up / down | change the value |
| Automation: hold A + left / right | carry the value across steps |
| Automation: A on - / + | that row shorter / longer (with Select: every row) |
| Automation: Select + X, twice | remove the row |
| Envelope page (just before the sequencer) | left / right picks attack, decay, sustain or release; up / down changes it (Select + left / right: the next drum) |
| Sequencer, automation and tape: Select + L3 / Select + R3 | undo / redo |
| Sampler sound page: A | pick a sample (A opens / takes, B goes back). `.wav` files go in `/userdata/music` or `/userdata/console-samples` |
| Typing a name | A types, B deletes, X space, L1 / R1 move, Start OK |
| Synth presets page: left / right | previous / next preset (with Select: the bank) |
| Mixer: A | mute / unmute the picked instrument |
| Arpeggiator: Select + left / right | pick a rhythm step |
| Arpeggiator: Select + up / down | that step: rest, note, accent |
| Project menu: EXPORT SONG | write stems and a mix of the tape to `exports`, at the top of the card |

While Console is open the processor runs at full speed, which uses more battery.
| Song page | a timeline: a row per instrument, a box per pattern. D-pad: a grid step / a row; L1 / R1: a measure (held: on and on). A puts a box or takes it off; A held + d-pad moves it; X held + left / right: its length; B held + up / down: its pattern; Y held + left / right zooms a little, + up / down a lot (1 to 64 measures on the screen); Y and B held + d-pad: a frame round several boxes, then B copies them, X lifts them, A never mind; Y pressed shortly drops them at the cursor, over what is there. Select + A held, left / right: where to cut a box in two. Select + up / down: the grid (the tape's; it stands in the last line but one). Up past the top row: SONG, LOOP, BOUNCE. Songs made with the old rows open as boxes |
| Select | shift |
| Menu | save and quit |

D-pad: on the instrument list it moves around the grid. On a drum sound page left/right picks a setting and
up/down changes it. The sequencer is a piano roll
(a row per drum, or per note): the d-pad moves round it and A turns a step on or off. Each row has its own length:
A on the - or + (side by side before step 1) makes it shorter or longer; Select + A there sets every row to that length.
On a note: hold A and press left/right to make it longer or shorter (synths; drum hits have no length). Hold B and
press up/down for its velocity (how full the box is), left/right for its chance. A on a note takes it off.

## If it locks up

Starting another program from inside Console hung the Brick, so `app/sound.py` blocks that (no compiling, and exports are WAV only).
Its messages are in `/userdata/console-brick/app/app.log`, freezes in `app/lag.txt`.

**Updating:** project menu (R3) > UPDATE CONSOLE, pressed twice: Console saves, updates and reopens. "Update Console" in the Ports menu still works. Both need Wi-Fi.

**Key and scale:** project menu > SETTINGS > KEY / SCALE, for the synth you're on.

**Ableton Link:** project menu > SETTINGS > SYNC > LINK, on the same Wi-Fi as the other devices.

## Samples that go missing

Beside each project, `samples.json` keeps the file names of the SAMPLER's sounds. Opening a project finds them by name
(copy the whole project folder to another device and it still works). If some are nowhere in the sample folders,
Console asks for a folder: A opens one or searches it, B goes up (at the top: skip for now).

## Deleting a sample
In the Sampler's sample picker: highlight a sample, hold Select and press X. A moves it to a `_deleted` folder inside its sample folder (you can put it back by hand, or empty the folder yourself), B never mind.

## Saving a trim
On the SAMPLE page, X goes boxes, waveform, SAVE. A on SAVE asks; A again writes the part between IN and OUT (and NORMALIZE, if it is on) over the file itself. There is no backup, B never mind.
