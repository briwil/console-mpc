"""A MIDI keyboard on the Sample's MIDI IN (the 3.5 mm TRS port): its notes play the instrument you're on.

The bridge reads the port and passes Note On / Note Off on to Console on channel 1 (the panel's own messages are on
channel 16; bridge/jackshim.c ext_poll). Here they are taken before the panel's handler sees them:

    a synth           the note as played (its own pitch, not the pads' scale), with the PADS page's velocity
                      and curve; recorded into the pattern on the sound page with SEQ RECORD, as the pads are
    a drum machine    notes 36-51 (C1 up, the usual drum-pad notes) are drums 1-16, as if that pad were hit
    other channels'   anything else from the port (CCs, pitch bend ...) is not used yet

SAMPLE RECORD records it onto the tape like everything else the instrument plays.
"""
LOWEST_DRUM = 36


def _synth(board, note, vel, pad_velocity):
    import movesynth
    T = board.T
    e = T.engine
    mid = e.slots[e.slot]
    rec = board.__dict__.setdefault("ext_rec", {})
    if vel:
        if pad_velocity is not None:
            vel = pad_velocity(T, vel)
        seq = e.seqs.get(mid)
        if movesynth.live_on(T, e) and T.drum_page and not T.seq_page and seq is not None:
            frame = movesynth.live_frame(e, seq)                 # recording into the pattern from the sound page
            try:
                movesynth.live_snapshot(T, seq)
                i = seq.live_place(note, frame, e.frames_per_beat(), vel=vel)
                rec[note] = (i, seq.pattern.notes[i][note], frame, seq)
                e.seq_changed()
            except Exception as ex:                              # noqa: BLE001
                print("MIDI IN recording:", ex, flush=True)
        (T.midi_note if T.drum_page else e.note_on)(note, vel)
        return
    r = rec.pop(note, None)
    if r and e.playing:                                          # a recorded note lasts as long as the key was held
        i, nt, frame, seq = r
        with seq.lock:
            step_frames = e.frames_per_beat() / seq.pattern.steps_per_beat(note)
            nt.length = max(1, min(64, round((e._heard_frame() - frame) / step_frames)))
        e.seq_changed()
    (T.midi_note if T.drum_page else (lambda n, v: e.note_off(n)))(note, 0)


def _drum(board, note, vel):
    lane = note - LOWEST_DRUM
    if not 0 <= lane < 16:
        return
    board.pad((lane // 4) * 8 + lane % 4, vel)                   # (the left 4 x 4 of the Move's pads: drum lane by lane)


def handle(board, msg, pad_velocity=None):
    """True if msg came from the MIDI IN port (and was dealt with here)."""
    if not msg or (msg[0] & 0x0F) == 15:
        return False
    kind = msg[0] & 0xF0
    if kind not in (0x80, 0x90) or len(msg) < 3:
        return True
    note, vel = msg[1] & 127, (msg[2] & 127) if kind == 0x90 else 0
    T = board.T
    e = T.engine
    if e is None or e.slot is None or not e.slots[e.slot] or not e.drums:
        return True
    try:
        if e.is_synth(e.slots[e.slot]):
            _synth(board, note, vel, pad_velocity)
        else:
            _drum(board, note, vel)
    except Exception:                                            # noqa: BLE001
        import traceback
        print("MIDI IN:", traceback.format_exc(), flush=True)
    return True


def install(MoveBoard, pad_velocity=None):
    o_call = MoveBoard.__call__

    def call(self, msg):
        if handle(self, msg, pad_velocity):
            return None
        return o_call(self, msg)
    MoveBoard.__call__ = call
