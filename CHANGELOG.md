## Unreleased

- New: SAVE on the Sampler's SAMPLE page. X now goes boxes, waveform, SAVE; A on SAVE asks, A again writes the part between IN and OUT (with NORMALIZE, if on) over the file itself (no backup). Same file type, channels and rate; 16 bit stays 16, bigger is written at 24 bit. The IN / OUT points are cleared as the file is now just that part.
- New: delete a sample from the Brick's sample picker. Highlight it, hold Select and press X; A moves the file into a _deleted folder inside its sample folder (never erased), B never mind. Drums that used it are emptied and the other samples' numbers are put right. Files in _deleted are not listed. (A Sampler drum's picker only; not MrSample's.)
- New: NORMALIZE for a Sampler sample. Brick: Select + X on the SAMPLE page (kept for the file, with its IN and OUT). MPC Sample: knob 4 on the TRIM page (per drum, saved with the kit). It brings the loudest point of the part between IN and OUT up to nearly full; the file is not changed.
- New (MPC Sample): the song screen (no cover art). A FLAC pushed in MrSample's sample list, or FROM SONG in the Sampler's, opens it: wheel 2 s, K1 10 s, wheel push or PLAY plays, pads 1 / 2 set the in / out point, pad 3 saves the piece as a WAV in From songs after you name it (wheel letters, push: next, K1: move, K2: rub out, PLAY: save). In the Sampler it plays in 12 second windows and a piece is 12 seconds at most.
- New (Brick): the pieces cut from songs are named by you (the keyboard opens, with the song and the times to change).
- New (MPC Sample): each Sampler drum has a TRIM page after its sound page: ATTACK (a fade in, up to half a second), and an IN and OUT point (knobs 1-3). The drum plays only the part between IN and OUT. They are saved with the kit.
- New (Brick): the Sampler's SAMPLE page, with the 16 boxes and the waveform, and an IN and OUT point for each sample. The envelope page has the boxes too, and an ATTACK next to DECAY. FROM SONG in the sample list opens the song screen for a drum.
- New: missing samples are found again. A project remembers the SAMPLER's files by name, so it still plays the right sounds after files are added or moved, or on the other device. Files that are nowhere in the usual folders: it asks which folder to look in.

## 0.0.36

- New: Ableton Link, through the wide screen's Pi (its Wi-Fi). SETTINGS > SYNC > LINK: tempo, bars and start / stop shared with Ableton Live, phone apps and anything else with Link on the same Wi-Fi, as on the Move. Without the Pi plugged in, LINK leads alone.
- New: Bluetooth MIDI keyboards, through the wide screen's Pi. Switch one on and the Pi connects it by itself; it plays the instrument you're on, as a keyboard on the MIDI IN port does.
- New: a short press of the power button opens the leave menu (BACK TO MPC OS / SHUT DOWN / CANCEL), as Shift + STOP does.
- The sequencer pages keep their settings and step numbers on the screen while playing.
- A smoother screen: a frame takes about a fifth of the time it did (boxes are drawn in C; the demo runner's helper no longer slows every frame).
- SCREEN REC records the sound before the volume knob: a recording is never quieter, or silent, because the knob was down. The demo runner stops at once if its recording has no sound.
- The wide screen's Pi starts up quietly: no text, logos or login prompt on the screen.

## 0.0.35

- New: the WIDE SCREEN. A Raspberry Pi 5 with a Waveshare 7.9" 1280 x 400 touch screen, plugged into the Sample's USB-C, shows Console wider, in the Sample's colours. It has its own layout for the tape, the tape zoom, the sound pages (the turned setting grows where it is; pictures for SCULPT, CATCH, MrSample and the Sampler), the instruments, the song, the mixer, FX and inserts, LFOs, automation, and the drum and synth sequencers. Every other page is the Sample's screen made bigger, with the tape beside it. Tap the screen to keep it on the tape (TAPE LOCK); tap again to follow the Sample. Set it up with the one command in wide/README.md; the same command updates it.
- The Sample keeps its state for the wide screen ready on its own thread, and checks the instruments installed once a minute instead of 576 times a second (it slowed Console down while the wide screen was on).

## 0.0.34

- The tape goes round: playing on past the end of the tape (5 minutes) starts again from the beginning, so the instruments never stop. Recording still stops at the end. PLAY at the very end of the tape plays from the start.
- SCULPT: the SPACE page draws the pads' envelope (ATTACK, a held pad, RELEASE) over the reverb's tail.

## 0.0.33

- New instrument CATCH: sixteen pads that sample the audio input (listed with the synths). Hold an empty pad to record (under a quarter of a second is not kept); let go and it plays. ERASE + pad (or Shift + pad) clears a pad and its settings. Each pad has START, END, MODE (ONE SHOT, GATE, LOOP), LEVEL, ATTACK, RELEASE, PITCH and NORM (as loud as its loudest point allows); the waveform shows the trim and the envelope, and zooms in while START or END turns. INPUT and BACKING (SILENT, METRONOME or PATTERNS while a pad records) are at the top right: pads 15 and 16 in KNOB FX. The right-hand pads play the picked pad in the PADS page's KEY and SCALE. The takes are saved in the project's folder.
- New instrument SCULPT: an S-4-style sound sculptor on Mutable Instruments Clouds (MIT). SOURCE: a SAMPLE from the library (push the wheel), RECORD (hold a pad: the input is caught), LIVE (the input as it comes in) or a CATCH pad. Pages: SAMPLE (position, size, pitch, density, texture, spread, feedback, mix; MODE granular, stretch, looping or spectral), FILTER (cutoff, resonance, TUNED resonators on the note, type; drive, crush, comp), SPACE (reverb, decay, tone, width; attack, release, pan, volume), MACRO and FREEZE, and four modulators (wave, random, follow, ADSR) that can move any of 20 settings, drawn as moving lines. One SCULPT per project.
- MIDI IN: a keyboard on the Sample's MIDI IN (TRS) plays the instrument you're on: a synth's notes as played (recorded from the sound page with SEQ RECORD), a drum machine's drums on notes 36-51.
- KNOB FX on a sound page: pads 9-16 play (CATCH: pads 15 and 16 are INPUT and BACKING), and K1-K3 do nothing.
- Shift + K1-K3 on a sound page set knobs 5-7 again (the pots' position went to knobs 1-3). K1-K3 on a list with three or more choices reach every choice.
- Every synth's REVERB and DELAY sends are kept when a project is opened (they came back at 0).
- The cut scene between MAKE, MIX and TAPE is twice as fast. No message after starting an unnamed new project.
- Fix: settings of the Schwung instruments could be read wrongly when the screen asked at the same moment (one shared answer buffer).
- Updating from a Mac no longer needs Console quit first: it saves and closes, and starts again afterwards. A speed test for developers (tools/bench).

## 0.0.32

- New drum machines: CYC (16 pads on the Cyc engines: kick, snare, metal, perc, tone, chord, vintage snare, clap, two pads each) and SNAP (16 pads on Peaks' drum voices). Both have picker pictures.
- New synths: MODAL (modal engine of Mutable Instruments Elements), RESO (resonator engine of Rings) and CHIPFM (Genesis YM2612 and AdLib OPL3 FM, on ymfm). Mutable code is MIT, ymfm is BSD-3 (see THIRD-PARTY-NOTICES).
- ENDLESS: its settings (rate, direction, swing, style, hold, gate) are per pattern (older projects give every pattern the old settings). RATE steps slowest to fastest. STYLE stops at OFF and STUTTER instead of looping. PLUS / MINUS change the pads' octave (outside note entry). While entering, the wheel moves a cursor along the line and steps go in at it.
- ENDLESS KNOB FX: holding a pad makes its setting grow at once, as on the other pages; only its six pads light (pads 4 and 8 stay dark).
- Headphones: after they were unplugged the built-in speaker could stay silent, and plugging them back in could play both. Console now watches the jack: unplugged turns the speaker switch off and on again, plugged in turns the speaker off (log: console/speaker-fix.txt).

## 0.0.31

- Home view: the 8 instruments as green blocks (volume fill, playing, mute, STEP / ENDLESS, the picked one framed), instruments 1-4 on top and 5-8 below. Pages slide in.
- Stage bar along the top: MAKE, MIX and TAPE (the stage lit), then the page's name, the pad mode or a message; on the tape it shows what is recording, bar.beat and LOOP. Console opens straight on its first page (no welcome screen).
- Page changes play a short cut scene on a map of Console (B1 / B2 / B3 move between MAKE, MIX and TAPE); any control cuts it short. New SETTINGS > NO ANIMATION turns it off (off by default).
- ENDLESS: an OP-1 Endless-style sequencer for each instrument (synths and drum machines), picked in ARP 2 / PADS. Saved with the project. KNOB FX works on its page.
- SAMPLE RECORD records onto the tape from any page; SEQ RECORD still records into the pattern.
- A new song's tape starts with every track stereo, each taking the instrument with the same number (changeable as before).
- Buttons as printed: ERASE on the tape erases (Shift: cut), PAD FX opens the instrument's insert FX (Shift: PADS), 16 LEVELS = velocity pads (Shift: undo).
- Fix: saving a new song's tape stopped Console (the stereo tracks had no right side). They get one now, and saving no longer fails on a missing one.
- Video demo runner (tools/demo) and an After Effects captions script in tools/screenrec-convert.py, for making overview videos from the screen recorder.

## 0.0.30

- Fix: 0.0.29 didn't start (Console went back to the MPC OS after the start-up animation): the sound bridge was built in a way the Sample couldn't load.

## 0.0.29

- Screen recorder: also records every pad and button light. The After Effects script adds PAD n COLOR (looking like the real LED), PAD n LIT and a LIT slider for each button.
- After Effects script: every control always gets a slider (untouched ones stay at 0), so expressions work with any recording.
- PAD n PRESSURE follows the whole press: the hit's strength, higher while squeezed, 0 when let go.

## 0.0.28

- Screen recorder: hold Shift in SETTINGS to show SCREEN REC. It records the screen, the sound and every control you touch to the card (ConsoleRecordings). tools/screenrec-convert.py on a Mac turns a recording into a PNG sequence, matching audio and an After Effects script with a slider for every control.
- Shift + STOP on the welcome screen now shows the leave menu (it was hidden behind it).
- While the leave menu is up, the wheel only moves the menu (it also moved the sequencer's box behind it).

## 0.0.27

- Started from SampleBoot, Console now starts at once (it waited for the stock app, which SampleBoot has already stopped, and never got going).

## 0.0.26

- Start-up: Console no longer asks Console or MPC. It starts once the control panel is ready (SampleBoot is where you choose a system).
- Shift + STOP opens a leave menu: BACK TO MPC OS, SHUT DOWN or CANCEL. Turn the wheel, push to choose. Console saves first.

## 0.0.25

- Sampler page: a small waveform of the drum's sample above the settings (BLEND with two samples: the first; RANDOM on: the sample that played last).
- The Sampler's sound library is now built for the MPC and shipped (it reports which sample RANDOM played).

## 0.0.24

- TAPESCAM: Wobble is gentler at the bottom (squared on its way in: the module jumped to 5% depth at the first percent). The number shown, and the top, are unchanged.

## 0.0.23

- Number knobs: the first click of a turn changes the value at once (a short turn used to do nothing; the next one did). Lists and modes keep their click count.

# Changelog

Each version is a release on the [Releases](https://github.com/briwil/console-mpc/releases) page with `Console-MPC.zip` attached.
To update, drag the new `autorun` and `Console` folders from the zip onto the SD card and choose Replace.

## 0.0.22

- **Pots follow their position.** K1-K3 and the FADER now set a value from where the pot is, end to end (a full turn used to count only about 30 clicks): ARP 2 GLIDE and BEND, the REVERB / DELAY sends (tracks 1, 2, 3 and 8), the instrument's SENDS page, INSERT and song-insert settings, the sound pages' FADER, and on both sequencers the step settings (VELOCITY, LENGTH, MULTIPLY, NUDGE, PULSE, HOLD ... and a component's own chance) and the step locks. A short list (a five-name mode) gets an equal part of the travel for each name. K1's position is now sent on every page (bridge).
- **CHANCE, second chance:** with a fraction (1:2, 2:2 ...) K2 sets the second percentage from the pot's position, 0-100 %, end to end.
- Still by clicks (not changed): the ARP page 1 lists, PUNCH FX, the LFO pages and the song page.

## 0.0.21

- **CHANCE, second chance:** when a step's chance is a fraction (1:2, 2:3 ...), K2 adds a second chance, a percentage (1% a click, clockwise = more): it plays on its turn round the lane, and then only that often. Taking K1 back to a percentage puts the second chance aside; picking a fraction again brings it back. Drum and synth sequencers.
- **Step settings (drum and synth sequencers):** a pad's setting shows while it is held (the wheel and K1 change it); let go and all the settings show again. A quick tap on a setting's pad switches it off; held a while, or turned, it keeps its value. (The drum sequencer had none of this before.)
- **Volume knob:** its full travel is 0-100% again (it stopped at 50%).
- **Mixer:** pan works (it never left the centre), muting no longer makes the box grow, K1-K3 and the FADER do nothing unless a KNOB FX pad is held (then K1 is that instrument's volume and K2 its pan, the big wheel still volume, Shift + wheel pan), and the FX pages no longer show PADS / SEQ / STEP SETTINGS when the pad mode changes.
- The step-settings grid no longer crashes the screen if the step is let go while it is drawn.

## 0.0.20

- **GUITAR** has its picture in the instrument picker: a 1/4 inch plug about to go into an amp's input.

## 0.0.19

- **The plug-ins are included.** The VST2 instruments and effects Console hosts are now installed with it, from the SD card and by the update, with nothing to copy: MODEL-72, PROFIT-5, JN-106, STURM-TP, CLEMENTINE, OXZYGEN, the OP-1 Suite, STOMPBOX (and GUITAR), VHS VIBES and BORIS. Console keeps its own copy of them. (Before this, a fresh install from the SD card had none of them.) MONOMODULE is not included: it needs Elektron's firmware file.
- **VITALEON:** the Vitaleon wavetable synth (Vital 1.0.6's engine) as an instrument, with 48 knobs over six pages and its own picture. Its factory sounds are not included: put its `Content` folder in `ConsoleData/plugins/vitaleon` to have them.

## 0.0.18

- **KNOB FX:** a pad is only lit (and only works) when the page has a setting for it, on every page: sound pages, SENDS, LFO, INSERT, REVERB / DELAY, the sequencer knob pages, the mixer (a pad per loaded instrument) and PUNCH FX (four pads; TIME SCALE is now knob 4). The ARP pop-up leaves pad 8 off (ARP 2: only pads 1-2); the PADS pop-up starts KNOB FX by itself with only its own pads lit, and pads 9-16 play notes.
- **Synth sequencer:** the big wheel moves a white box along the steps (also with steps selected), a push puts a note down or selects the step. A step setting's pad shows its setting while held (the wheel and K1 change it); let go and all the settings show again. The settings grid clears the bent bars.
- **MrSample:** loop starts off; the sample's name is the page title (push the wheel to pick one), its first page is SAMPLE with the waveform drawn in the big black place (no PRESETS page).
- **Shortcuts:** Shift + B1 / hold B1 = SETTINGS, Shift + B2 / hold B2 = Project menu, Shift + B3 / hold B3 = CHANGE / REMOVE for the instrument; B1 / B2 / B3 close an open menu.
- **Start-up:** the loading animation is only the green bent bars; the welcome screen's bars are exactly the animation's last frame and its button groups line up.

## 0.0.17

- **Start-up animation and welcome screen:** the animation is now only the green bent bars (no CONSOLE, bar or STARTING text), moved down to where the welcome screen has them, and the welcome screen's bars are exactly the animation's last frame (same thickness, curve and place).

## 0.0.16

- **Welcome screen:** the button groups line up with the buttons, the two bent bars are the instruments page's (same colours, thickness and curve), BTN 1 / 2 / 3 are centred in their boxes, and WELCOME TO CONSOLE sits a little higher and further left.

## 0.0.15

- **B1 / B2 / B3 shortcuts (every page):** Shift + B1, or holding B1, opens SETTINGS; Shift + B2 / hold B2 opens the Project menu (NEW, SAVE, LOAD, SETTINGS); Shift + B3 / hold B3 opens CHANGE / REMOVE for the instrument under the cursor. Pressing B1, B2 or B3 with one of these menus open closes it. Quit stays on Shift + STOP.

## 0.0.14

- **Tape page:** the wheel push splices (like CHOP); Shift + push sends the playhead to the start (or the loop's in point). STOP when already stopped does the same. K1 and the fader set the selected track's volume by position (0-100 %), K2 its pan.
- **Zoomed tape page:** a new layout: the track number, the reels (smaller), the time under them and the recording across the bottom as a coloured waveform with a ruler above. The wheel push splices there too.
- **Faster screen** on the tape pages: the waveforms and the reels are drawn on whole arrays.
- **Start-up screen** shows at once when Console starts (no flash of the last page).
- Fix: the count-in and the metronome click follow the volume knob and the metronome volume (they played at full level, and never fell below 40 %).

## 0.0.13

- **Tape page:** a recording is a filled box in its colour with the waveform in black, so each one reads clearly.

## 0.0.12

- **Tape page:** each recording gets its own muted colour (a splice's right half turns a new one), so the sections tell apart at a glance. The zoomed track's strip uses the same colours.

## 0.0.11

- **Song page:** SEQ opens the sequencer and SAMPLE page 1 of the instrument the white box is on. LOOP loops the song (off by default; shown in the title). In KNOB FX, pad 12 (orange) held + the wheel changes how many times a row PLAYS (the number grows while held), and only as many blue pads as the song has instruments light up. The shown row follows the playing row. An instrument a row doesn't name is silent in it.
- **Song end and STOP:** with loop off the song ends exactly at the end of its last row (no extra notes) and does not touch the tape: the tape keeps playing / recording (for the tails) until STOP. STOP cuts every note at once, including an arp running over a long note. STOP when already stopped sends the playhead to the start, or the loop's in point.
- **Tape page:** all 8 tracks on screen again, each with a small waveform instead of a bar, in subtle dark-grey boxes. K1 and the fader set the selected track's volume by position (0-100 %), K2 its pan (left end L100, middle centre, right end R100). Shift + wheel changes the grid.
- **Zoomed tape page:** about ten times less drawing time (the reels), and they turn half as far per beat.
- **Start-up screen** after each start: it stays until left button 1, 2 or 3 is pressed.
- **Wheel and knobs:** one click of the wheel is 1 % on number settings, K1 / K2 / K3 are pots on sound pages (their position is the value, end to end), K2 / K3 pick the tape inputs evenly. Every knob was checked for 1 click = 1 %.
- **Sequencer bars** on the synth sequencer scale with each note's velocity. A one-second pop-up names the pad mode (PADS / KNOB FX / SEQ / STEP SETTINGS).
- Fix: crackle in song mode (the sound of the instruments was switching between two paths every frame).
- Fix: updating (the update script checks the exact version, retries, and prints what it installed).

## 0.0.10

- **AUTOMATION page:** a list of the settings that have steps (8 rows to start, more as you add them; EMPTY rows open a picker of everything that can be automated). A setting opens as a pop-up: its steps on top (each bar as high as its value), VALUE and LENGTH below (pads 1 and 2, like the other pop-ups). Back returns to the list.
  - Sound settings get a lane of their own: any step can have a value, notes or not (a held note can be swept), and the lane has its own length. Velocity, chance and the other step settings stay on the notes (marked NOTES when a sound setting is locked on notes).
  - Set a step: hold it, pick several with Shift + steps (white boxes), or move the white box with the wheel and push to set a step on / off. In SEQ mode a pad sets a new step's value by how hard you hit it. K1's position is the value (halfway = halfway).
  - Record with record on and playing: knob 1 plays the setting live and lays it on the steps; it goes back to its value when recording ends.
- **Punch FX:** pad 3 = CHANCE for every step of the effect's lane. A pad with no setting no longer makes the others fade.
- **K1 on a step setting:** at an end stop the setting goes to its lowest / highest.
- **NEW PROJECT** lands on the INSTRUMENTS page.
- **Sequencer pages:** MINUS = Undo, PLUS = Redo; Shift + MINUS / PLUS = the previous / next 16 steps.
- **PAD FX is a pop-up** over the page you are on (like the ARP): knobs 1-5 are the pads' settings, PLUS / MINUS change the octave, the pads keep playing. PAD FX again or BACK closes it.
- **Live pattern recording:** COUNT IN clicks before PLAY starts the recording; a pass is one undo step; pads are recorded at the time you pressed them (the app's reading delay is taken off), and a pad at the very start lands on step 1.
- Fix: Shift + PLUS (redo) on a synth sequencer page crashed the app.

## 0.0.9

- **Per-note sequencer:** a note is always picked (the lowest pad at first). Tapping it again no longer jumps to an "all notes" lane, so the steps always belong to the note shown.
- Fix: the version label on the card no longer shows a stray `\n`.

## 0.0.8

- **ARP pop-up:** NOTE REPEAT opens the arp as a panel over the sound or sequencer page you are on, instead of its own page. KNOB FX comes on by itself (pads 1-8 are the settings, which grow as you turn them), pads 9-16 are orange and play notes, SEQ turns the pads into the arp's 16 steps (tap: note, accent, rest), PLUS / MINUS flip ARP / ARP 2, and PLAY and STOP work as always. NOTE REPEAT or BACK closes it.
- **MONOMODULE FX** as an insert effect (needs your own Monomachine OS file).
- Fix: in KNOB FX mode the wheel on pad 1 sets a sequencer's length, as the K1 knob does.

## 0.0.7

- **Instrument picker:** DRUMS and SYNTH cards separate the two groups; each holds for a second, then the list moves on.
- Hold the wheel push on a loaded instrument for CHANGE / REMOVE (same as Shift + push).
- Fix: turning K1 on a sequencer no longer jumps back to the sound page (its position and the SAMPLE key shared a controller number). It sets the pattern length again.
- One MODEL-72 (the Move-only copy that made no sound is gone). 9W9 is removed.

## 0.0.6

- **VST2 instruments:** Console hosts VST2 synths as well as effects: MODEL-72, PROFIT-5, JN-106, STURM-TP, MONOMODULE, CLEMENTINE, OXZYGEN, the OP-1 Suite (11 instruments, with 8 Console presets each). Put each plug-in's `.so` (and its data folders) in `ConsoleData/plugins`; they are not included.
- **More inserts:** the OP-1 effects (with their own presets), VHS VIBES and BORIS.
- Thumbnails for all of them.
- Plug-in data folders in `ConsoleData/plugins` are copied to the internal drive on start.

## 0.0.5

- **GUITAR instrument:** plays the Sample's audio input (your guitar, in the back jacks) through Stompbox, built in: 40 presets (amps, pedals, cabinet, effects) on the PRESETS page, its settings on the sound page. Pick it as an instrument and play; arm its track on the tape page to record live. No sequencer, automation, PUNCH FX or song pages, and no patterns on it. The input is switched to REAR while GUITAR is loaded and put back afterwards. It needs `stompbox.so` (64-bit ARM, from the plugin's Sample release) in `/data/UserData/console/plugins`.
- **STOMPBOX as an insert effect** (and any other VST2 effect put in `plugins`): Console can run VST2 audio effects as an instrument's insert effect.
- **COUNT IN** (SETTINGS): 1, 2 or 4 bars of clicks before a recording starts.
- **Metronome:** Shift + TAP TEMPO switches it on and off on the tape page and on the sequencer pages (it clicks while a sequence plays there); the SETTINGS row pushes it on / off and the wheel sets its volume.
- SEQ on an instrument's sound page goes to its sequencer.
- INSERT pages are titled INSERT 1 / INSERT 2, and SENDS no longer says which slot.
- SETTINGS: no UPDATE row (update over SSH), no OP-XY wording in SYNC.
- The audio inputs are on by default (the file `DISABLE_INPUT` in `/data/UserData/console` turns them off).
- The volume knob no longer shows a cut-off "OUTPUT IS ..." message.
- Console's own code now lives in this repo (the `console` folder), so building the card no longer needs the Move repo.

## 0.0.4

- Steps selected: any button with no job on that page now finishes the selection, like SEQ, STOP and BACK.

## 0.0.3

- Selecting steps (Shift + pads): while steps are selected, holding Shift shows the step pads again so you can add or remove steps with the pads, not only with the wheel's box. SEQ finishes the selection.
- Developers: `authorized_keys` and `ssh_host_ed25519_key` can live in a `ConsoleDev` folder on the card, so updating (which replaces `autorun`) no longer removes them.
- A step laid down from the pads keeps the pad's velocity, with the PADS page's curve or fixed velocity applied: SEQ pad taps, drum hits recorded live, and a chromatic pad on a held step (drums), and SEQ pad taps on a synth. The step bars show it, taller for harder.
- The LFO's DEST names the drum on a drum machine: "SNR DECAY" instead of just "DECAY".

## 0.0.2

- Shift + K1, K2, K3 and the FADER now really are knobs 5-8 on an instrument's pages (its sound pages, LFO / INSERT / SENDS / PADS / ARP) and the song insert pages. In 0.0.1 this didn't work: the code that turns it on failed at start-up.
- On those pages and the sequencers, Shift + a knob is the same as the knob alone (no one-step fine adjust). The mixer and tape pages keep Shift + knob = pan.

## 0.0.1

First release of Console for the Akai MPC Sample (firmware 1.3.0).

- The 8-track recorder, drum and synth sequencers, song mode, mixer, inserts, FX and Ducker, on the Sample's own screen, pads, knobs and wheel.
- A startup menu: PAD 1 = Console, PAD 2 = the normal MPC.
- The startup menu finds the panel's MIDI port by name, so the pads work on every boot.
- No loud pop when Console starts.
- Your projects, presets and settings live in `ConsoleData`, a folder of their own on the card, so replacing the `Console` and `autorun` folders (the way to update) can't delete them. A copy is kept on the Sample and refills the card if it ever loses `ConsoleData`.
- The wheel reads quick turns in the right direction.
- Shift + K1, K2, K3 and the FADER are knobs 5-8 on the drum / synth sound pages and the insert pages. Shift + turn is no longer a one-step fine adjust.
- The sound page's grow animation keeps real-time speed on slow frames, and a turned setting shrinks after 0.5 s (at once when its KNOB FX pad is let go).
- A manual: [consoleforthesample.com](https://consoleforthesample.com).
