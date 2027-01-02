- EXPORT PROJECT and IMPORT PROJECT in the menu: a project as one .zip, its samples included, to take to another Brick or the phone. A project now also remembers Mr Sample's sample by its name (adding sample files used to point it at another one).
- A project's folder is all of it: the song page's timeline is saved in it too (timeline.json; older ones are still read from data/songmode until the next change).
- Sequencer: a SPEED box beside the mode box (1/16X to 2X, for the whole pattern, kept with it). A note is heard while you carry it to another row, and drums are heard as you lay or move them while it plays too.
- The menu opens with R3 only: Y no longer opens (or closes) it anywhere.
- Sequencer and AUTO: A held on - or + goes on making the row shorter or longer.
- TAPESCAM: NOISE goes from barely there to clearly audible (1% was as loud as about 40% is now, 100% is 14 dB quieter). brick/tapescam.so is the project's 0.5.5 (charlesvestal/schwung-tapescam, MIT) with tapescam-noise.patch.
- Song page: hold Y and B and stretch a frame with the d-pad round several boxes; then B copies, X lifts, A never mind. Y drops them at the cursor (Y held is still the zoom). Select + A, left / right, let go: a box cut in two (the second part starts its pattern from step 1). A box stretched past the edge takes the timeline along.
- Instruments page: each box shows its pattern. L1 / R1 puts all instruments on the same pattern (the picked one's first, when they differ), X held + up / down changes the picked one's.
- Choosing an instrument: a line about each one. Empty insert pages say INSERT 1 / 2: NONE. The ARP page's 16 steps are narrower.
- app.log tells how long each part of the start takes (lines beginning with "start").
- Song page: L1 / R1 held goes on by measures.
- Song page: hold Y and press left / right to zoom a little, up / down to zoom a lot (1 to 64 measures), around the playhead, or the cursor while stopped. While the song plays the timeline goes on with the playhead when it runs off the screen. The grid (Select + up / down) is written in the hint line, and the little lines on the rows show it at every zoom.
- The Sampler and MrSample with no samples to be found: A says where to put them (it did nothing), and looks again. MrSample with no sample in it: A opens the sample picker (Select + A as before).
- The sound page has eight settings to a row, as a Launchpad's pads: the four rows on the screen are the pads' top four rows. X / Y goes to further rows and the pads follow. Long names are shortened; the picked one shows whole.
- The map plays on every change of page, not only between the four sections (SETTINGS > NO ANIMATION turns it off), and the tape pages have their hint lines along the bottom.
- Choosing an instrument starts with two boxes, DRUMS and SYNTH; each has its own row that goes round, with its own EDIT. Up or down goes back to the boxes.
- Launchpad: Session, Drums, Keys and User go to the instrument, the song, the mixer and the tape; pressed again, on through that section's pages.
- Launchpad: shift + Session on the sequencer page opens the PIANO ROLL / PLAYHEADS / ENDLESS menu and goes round it. Playheads and Endless can be used from the pads.
- Launchpad: the top two rows pick the page's settings (up / down change them), and on the sequencer's piano roll the four rows are 32 steps of the lane you're on, other notes faint: hold a step to hear it, a quick tap adds or takes off your lane's note; the hint lines at the bottom swap every 8 seconds between the Brick's buttons and what the pads do, hold + the arrows for velocity and chance, shift + left / right for another drum or note.
- Sequencer: a synth's note moved with A is heard again, and never stops half way.
- Quitting: the "quit?" question no longer comes back up while Console is closing.
- There is one Console now: "Console" opens the new app, Console New is gone from the menu, and the old app is deleted from the Brick. Songs and presets only the old one had come along.
- Console New: the Launchpad's square buttons. Arrows: the d-pad. Session / Drums / Keys / User: sound, sequencer, mixer, tape. Down the right side: play / stop, record, A, B, X, Y, Select. Stop Solo Mute: shift (octave, sections, metronome, undo).
- Console New: a Launchpad or MIDI keyboard in the Brick's top port plays and records; ENDLESS is in the sequencer's menu while one is plugged in. SETTINGS has METRONOME and COUNT IN (they click now), NO ANIMATION, and INPUT (a USB audio interface).
- Console New: compared with the old app screen by screen and put right: pictures for choosing instruments and effects, the Sampler's and MrSample's sound pages, the menu, SETTINGS, the tape, and what B, Select + A and L3 do.
- Console New: instruments and effects are chosen by their pictures again, one at a time, left and right, as in Console.

- Console New: on an empty slot the list of instruments starts with the first one picked (nothing was, and A did nothing).

- Console New: recording on the tape with nothing armed records the picked track's instrument (it recorded silence); a bounce goes on when you leave the song page.

- Console New: saving is about 70 times quicker and can no longer lose a song if the battery dies half way.

- Console New: the tape no longer holds about 400 MB of memory for empty tracks (running out of memory made the Brick stutter).

- Console New: fixed crashes (taking an instrument out while it plays, quitting, a new song while recording), redo in the sequencer, pitch on drums, preset names, recording keeps your timing. The sequencer does much less work while playing.

- Console New: Select + X records what you play into the pattern (a red square, top right).

- Console New: FROM SONG and FROM RADIO are in, with the song screen; freezes are noted in app/lag.txt.

- Console New: the menu is in (R3): projects, presets, patterns, settings, export and update.

- Console New: the sequencer (piano roll, playheads) and automation are in. L2 / R2 reaches the instrument boxes; A opens one.

- Console New: choose, change and remove instruments (hold A on one to change or remove it).

- Console New: the sound page (every setting of the instrument) is in, for drums and synths.

- Console New: synth presets and the envelope page are in.

- Console New: LFO 1 and 2, the two insert effects, sends and the arpeggiator are in.

- Console New: the Sampler's sample picker and SAMPLE (trim) page are in.

- Console New: the MIX section (mixer, reverb, delay, the two song effects) is in.

- Console New: the TAPE section (tape, zoomed track, inputs, record, cut / copy / drop, in / out points, undo) is in.

- Song page: the cursor never sits inside a box. A box is one stop at its start; right goes to its end.

- Song page: now a timeline. A row per instrument, a box for each pattern, any length, starting anywhere; A puts / takes off and moves, X length, B pattern, L1 / R1 a measure, Y zoom, Select + up / down grid. Old song rows open as boxes.

- Volume: a thin bar down the left while the volume buttons are used, on any page.

- Fixed: resizing a playhead box with X, or a note with a chance under 100%, closed Console on the playheads screen.
- Playheads screen: the hint lines change while A, B, X or X + Y are held; pattern switch and copy listed.
- Playheads screen: notes drawn as in the piano roll (start white, rest grey, velocity, chance); the playhead lines follow Console's clock and draw much faster.
- Playheads: two time curves each, 50 shapes (Fugue's), with a picker; PLAY / NOTE / ECHO tabs with octave, stack, finer velocity, note gate and an echo curve.
- Playheads on one screen: each has a box on the grid (which steps and which notes), way, speed and a time curve in a row below, and the rest down the right.\n- Playheads (synths and drums; on drums PITCH retunes and DRUM moves hits to another drum): a box above the piano roll switches a pattern to four playheads, each with its own section, direction and speed, plus chance, start, pitch, invert, velocity, note length and repeats.

- Start-up: the sample folders are only listed on the first press if a project needs it; lag.txt says why whenever they are listed again.

- Instrument boxes: up / down jumps straight to the box above or below, instead of running through the ones between.

- Start-up: the list of samples is kept between runs, instead of searching the whole card each time (it froze the instrument picker for seconds).

- Mixer: every instrument is heard on the MIX pages, whatever is armed on the tape.

- SETTINGS: left / right goes through the values (KEY and SCALE round and round); up / down only moves between the rows.

- Roll (synths): random steps per note. Hold B on a note and press L1 / R1 (up to ±7): each time it plays, it lands up to that many scale steps above or below, or stays.

- Song page: BOUNCE, then STEMS (a stereo WAV per instrument) or TAPE (each instrument onto an empty track). The song plays through once; all instruments are captured together, with their effects.

- Roll: a new note starts at the velocity last set with B + up / down in that slot (kept until Console restarts). Swapping a slot's instrument gives the slot's notes only to an instrument with none of its own.
