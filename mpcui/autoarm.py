"""SAMPLE RECORD off the tape page records onto the tape, from wherever you are (the OP-1's way: no trip to the tape page).

SEQ RECORD keeps its job on an instrument's pages (recording into the pattern). SAMPLE RECORD (the bridge's CC 121):
    nothing armed, on an instrument's pages   arms that instrument's own track (instrument 3 -> track 3) and records;
                                              the tape's input is set to INSTRUMENTS if it was something else
    a track already armed                      records onto the armed tracks, as the tape page's RECORD does
    while recording                            stops
On the tape page SAMPLE RECORD stays "arm / disarm the selected track" (the bridge handles it there)."""

TAPE_REC = 121


def on_instrument_page(T):
    return bool((T.drum_page or T.seq_page) and not (T.fx_page or T.inst_page or getattr(T, "song_page", False)))


def tape_rec(T, m, e):
    if e is None or (m.open or m.kits.open):
        return
    if T.recording:
        T.key("RECORD")
        return
    if not e.record_tracks():
        if e.slot is None or not on_instrument_page(T):
            T.say("ARM A TRACK FIRST: SHIFT + STEP BUTTON", 3)
            return
        import audio
        if e.input_choice != audio.DRUMS_ID:
            e.set_input(audio.DRUMS_ID, "INSTRUMENTS")
        e.arm_extra = {e.slot}
        T.armed = e.slot + 1
    T.key("RECORD")
    if T.recording:
        T.say("RECORDING ON TRACK %s" % ", ".join(str(t + 1) for t in e.record_tracks()), 2)


def wrap(handle):
    def h(name, T, m, e):
        if name == "TAPE_REC":
            try:
                tape_rec(T, m, e)
            except Exception:                                    # noqa: BLE001
                import traceback
                print("tape rec:", traceback.format_exc(), flush=True)
            return None
        return handle(name, T, m, e)
    return h


def install_board(MoveBoard):
    o_cc = MoveBoard.cc

    def cc(self, num, val):
        if num == TAPE_REC:
            if val:
                self.keys.put("TAPE_REC")
            return None
        return o_cc(self, num, val)
    MoveBoard.cc = cc
