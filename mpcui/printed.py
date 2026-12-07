"""Buttons that do what's printed on them (the bridge sends these; bridge/mapping.h):

    ERASE (tape page)   erases: the selection comes off the tape, the clipboard is left as it was (CC 123, then Delete)
    Shift + ERASE       cut, as ERASE used to be
    PAD FX              the instrument's INSERT 1; again INSERT 2; again back to its sound (CC 124)
    Shift + PAD FX      the PADS pop-up, as PAD FX used to be
    16 LEVELS           velocity pads (handled in the bridge); Shift + 16 LEVELS = undo"""
ERASING, INSERT = 123, 124


def install_board(MoveBoard):
    o_cc = MoveBoard.cc

    def cc(self, num, val):
        if num == ERASING:
            self.T._erase_only = bool(val)
            self.T._erase_held = bool(val)                      # (stays while ERASE is down, whatever Delete did meanwhile: CATCH's ERASE + pad)
            return None
        if num == INSERT:
            if val:
                self.keys.put("INSERT_JUMP")
            return None
        return o_cc(self, num, val)
    MoveBoard.cc = cc


def insert_jump(T, handle, m, e):
    import lfo
    ml = T.mlfo
    if e is None or e.slot is None or not e.slots[e.slot] or (m.open or m.kits.open):
        return
    if not getattr(ml, "_inserts", lambda: 0)():
        T.say("INSERT FX AREN'T AVAILABLE", 2)
        return
    pos = ml.insert_pos() if ml.active() else None
    if pos == 0:
        ml.tab = lfo.COUNT + 1
    elif pos == 1:
        ml.tab = None
    else:
        if not T.drum_page or T.seq_page or T.fx_page or T.inst_page:
            handle("INST_HOME", T, m, e)                     # (the instrument's sound page first, as SAMPLE does)
        ml.tab = lfo.COUNT
    T.say({None: "SOUND", 0: "INSERT 1", 1: "INSERT 2"}.get(ml.insert_pos() if ml.active() else None, ""), 1)


def wrap(handle):
    def h(name, T, m, e):
        if name == "INSERT_JUMP":
            try:
                insert_jump(T, handle, m, e)
            except Exception:                                    # noqa: BLE001
                import traceback
                print("insert jump:", traceback.format_exc(), flush=True)
            return None
        if name == "CUT" and getattr(T, "_erase_only", False) and e is not None:
            T._erase_only = False
            keep = (e.clip, list(e.clip_tracks), set(e.clip_pairs), list(e.clip_vols))
            r = handle(name, T, m, e)
            e.clip, e.clip_tracks, e.clip_pairs, e.clip_vols = keep
            msg = getattr(T, "message", "") or ""
            if msg.startswith("CUT "):
                T.say("ERASED " + msg[4:].split(" FROM ")[0], 2)
            return r
        return handle(name, T, m, e)
    return h
