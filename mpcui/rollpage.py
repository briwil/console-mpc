"""The sequencer as a roll on the MPC Sample (replaces the old step strips, drums and synths alike).

The screen (320 x 240) shows the lanes as rows: a drum machine's drums, or a synth's notes (the ones in use, plus the scale). Across a
row: its name, a - and a + (that row's length, shorter / longer), then its steps. A note's box fills from the bottom with its velocity.
The box under the cursor is outlined in white.

Controls (all handled in stepentry.py's cc, which calls handle() first):
    the wheel               the cursor along the row: the - and + first, then the steps
    Shift + the wheel       the cursor up / down the rows
    push the wheel          on an empty step: a note goes down (with the last velocity you set). On a note: it is picked up and moves
                            with the cursor; pushed again it is put down there (on the note it came from: it stays). On the - / +: the
                            row gets one step shorter / longer (with Shift: every row nobody has changed by hand, 16 steps)
    hold the push + wheel   the note's length (synths)
    ERASE                   takes the note under the cursor off (or the one you are carrying)
    K1 / K2 / K3            the note under the cursor: velocity, chance, ratchet (pots: the position is the value). K1 also sets the
                            velocity the next notes you put down get, as long as that instrument stays loaded
    a pad                   plays, and lays its note at the cursor's step (the cursor goes to its row); on a note it takes it off when
                            let go. Hold a pad and turn the wheel: the note gets longer / shorter (synths). The pads are lit where the
                            cursor's step has a note
    SEQ                     the rows at half height (16 on screen) and back
    the fader               up: the cursor goes up the rows by as far as the fader moved (down: nothing). Shift + fader: down only
    Shift + MINUS / PLUS    the pads' octave down / up
    BACK                    puts a carried note back
Edits are the same ones the Brick's roll makes (brick/roll.py), on Console's own sequencer.
"""
import threading
import time

W, H = 320, 240
COLS, ROWS = 11, 8                    # steps and rows on screen
X0, PITCH, CELL = 60, 23, 21          # the first step's x, the column pitch, the box size
Y0, RPITCH = 22, 25                   # the first row's y, the row pitch
ZOOM_ROWS, ZOOM_CELL, ZOOM_PITCH = 16, 10, 12   # SEQ: half height rows, twice as many
ZOOM_CC = 100                         # the bridge sends SEQ on the roll page as this CC
LESS, MORE = -2, -1                   # the cursor on a row's - or +
NEW_VEL = 127
MAX_STEPS = 64
WHEEL, PUSH, BACK, ERASE = 14, 3, 51, 119
K1_ABS, K2_ABS, K3_ABS = 115, 116, 117
K_CLICKS = (71, 72, 73, 78)          # (78: the fader's clicks)
FADER_ABS = 122
FADER_PER_ROW = 8                     # fader travel (of 127) for one row

BLACK, WHITE = (0, 0, 0), (255, 255, 255)
YELLOW = (232, 185, 35)
EDGE, EDGE_BEAT, EDGE_PLAY = (70, 70, 70), (112, 112, 112), (205, 205, 205)
TAIL, GHOST, DIM = (96, 96, 96), (58, 58, 58), (120, 120, 120)

DISABLED = False                      # set by native.py if the roll fails to draw: the old pages are used from then on
_resized = [0.0, None]                # when a row was last made longer / shorter, and in which pattern (one undo step for a run)
_edited = {"t": 0.0, "what": None}    # one undo step for a run of pot turns


class Roll:
    """Where the cursor is, a carried note, the push and the velocity new notes get. Kept on T so it lives as long as Console."""

    def __init__(self):
        self.row = None               # the row's id: a drum's lane, or a synth note's pitch
        self.col = 0                  # LESS, MORE, or a step (from 0)
        self.carry = None             # (row id, step) of a note picked up
        self.push_down = None         # when the push went down (None: not down)
        self.push_turned = False      # the wheel turned while it was down (so it was not a click)
        self.vel = {}                 # instrument slot -> the velocity new notes get
        self.zoom = False             # half height rows
        self.fader = None             # the fader's last position
        self.fader_acc = 0.0          # travel not yet worth a row
        self.pads = {}                # pad -> {rid, step, new, turned} for the pads held down


def roll(T):
    r = T.__dict__.get("_roll")
    if r is None:
        r = T.__dict__["_roll"] = Roll()
    return r


# ------------------------------------------------------------------ what is on screen

def _playhead(e, seq, synth, rid):
    if not e.playing:
        return -1
    try:
        if not synth:
            return seq.position(e._heard_frame(), e.frames_per_beat())[rid]
        import sequencer
        n = seq.pattern.lane_length(rid)
        k = seq.raw_step(e._heard_frame(), e.frames_per_beat(), rid)
        return sequencer.phys(k % (sequencer.live_len(n, seq.trip) or 1), seq.trip)
    except Exception:                                           # noqa: BLE001
        return -1


def state(T):
    """The rows, top one first: {name, id, len, notes: {step: [steps it lasts, velocity, chance index, ratchet]}, at: the step playing}."""
    e = T.engine
    seq = e.seq
    synth = bool(T.synth_shown())
    rows = []
    with seq.lock:
        if synth:
            import notes
            p = seq.pattern
            used = {pitch for ns in p.notes.values() for pitch in ns}
            scale = {seq.row_note(r) for r in range(seq.note_row_floor(127) + 1)}
            for pitch in sorted(x for x in used | scale if 0 <= x <= 127)[::-1]:
                on = {s: [int(ns[pitch].length), int(ns[pitch].vel), int(ns[pitch].chance), int(ns[pitch].ratchet)]
                      for s, ns in p.notes.items() if pitch in ns}
                rows.append({"name": notes.note_name(pitch), "id": pitch, "len": p.lane_length(pitch), "notes": on})
        else:
            d = e.drums
            names = getattr(d, "lane_short", None) or getattr(d, "lane_names", None) or []
            for i in range(d.lanes):
                ln = seq.lane(i)
                on = {s: [1, int(st.vel), int(st.chance), int(st.ratchet)] for s, st in enumerate(ln.steps[:ln.length]) if st.on}
                rows.append({"name": str(names[i]) if i < len(names) else "L%d" % (i + 1), "id": i, "len": ln.length, "notes": on})
        for r in rows:
            r["at"] = _playhead(e, seq, synth, r["id"])
    return {"synth": synth, "slot": e.slot, "rows": rows}


def note_at(row, step):
    """(the step the note starts on, its data) for a note on this step; a synth's long note counts on all the steps it holds over."""
    if step in row["notes"]:
        return step, row["notes"][step]
    for s in range(step - 1, max(-1, step - MAX_STEPS), -1):
        n = row["notes"].get(s)
        if n is not None and s + n[0] > step:
            return s, n
    return None, None


def _find(st, rid):
    for i, r in enumerate(st["rows"]):
        if r["id"] == rid:
            return i
    return None


def _fix(T, r, st):
    """The cursor on a row that exists, and a column that exists in it. Returns the row's index."""
    rows = st["rows"]
    if not rows:
        return None
    i = _find(st, r.row)
    if i is None:
        # first time here (or the row went away): a drum machine starts on the drum picked, a synth on the lowest row of the scale
        if st["synth"]:
            home = T.engine.seq.row_note(T.engine.seq.low)
            i = _find(st, home)
            i = i if i is not None else len(rows) - 1
        else:
            i = _find(st, getattr(T.seqp, "lane", 0))
            i = i if i is not None else 0
        r.row = rows[i]["id"]
    n = rows[i]["len"]
    if r.col >= n:
        r.col = max(0, n - 1)
    return i


# ------------------------------------------------------------------ edits (as brick/roll.py makes them)

def _hear(T, synth, rid, vel=100):
    e = T.engine
    try:
        if synth:
            e.note_on(rid, vel)
            threading.Timer(0.3, e.note_off, (rid,)).start()
        else:
            e.audition(rid, vel)
    except Exception:                                           # noqa: BLE001
        pass


def new_vel(T, r):
    return r.vel.get(T.engine.slot, NEW_VEL)


def place(T, r, synth, rid, step, hear=True):
    import sequencer
    e = T.engine
    seq = e.seq
    vel = new_vel(T, r)
    seq.snapshot()
    if synth:
        if seq.toggle(step, rid):
            n = seq.note(step, rid)
            if n is not None:
                n.vel = vel
    elif seq.toggle(rid, step):
        st = seq.step(rid, step)
        st.vel, st.chance = vel, 0
        sequencer.forget_chance(st.comp)
    if hear:
        _hear(T, synth, rid, vel)
    e.seq_changed()


def remove(T, synth, rid, step):
    e = T.engine
    seq = e.seq
    seq.snapshot()
    if synth:
        if seq.note(step, rid) is not None:
            seq.toggle(step, rid)
    elif seq.step(rid, step).on:
        seq.toggle(rid, step)
    e.seq_changed()


def move_note(T, synth, frm, to):
    """A note picked up and put down somewhere else; whatever was there is replaced. It keeps its velocity and chance."""
    import sequencer
    e = T.engine
    seq = e.seq
    with seq.lock:
        if synth:
            p = seq.pattern
            note = seq.note(frm[1], frm[0])
            if note is None or frm == to:
                return
            seq.snapshot()
            seq.toggle(frm[1], frm[0])
            note.length = max(1, min(note.length, p.lane_length(to[0]) - to[1]))
            for s, ns in list(p.notes.items()):
                if to[0] not in ns:
                    continue
                if s < to[1] < s + ns[to[0]].length:             # dropped on a long note's tail: it stops short here
                    ns[to[0]].length = to[1] - s
                elif to[1] <= s < to[1] + note.length:           # a note starting under this one: replaced
                    seq.toggle(s, to[0])
            seq.toggle(to[1], to[0])
            p.notes[to[1]][to[0]] = note
        else:
            old = seq.step(*frm)
            if not old.on or frm == to:
                return
            seq.snapshot()
            if frm[0] != to[0]:
                old.locks = {}                                   # (they belong to the other drum's settings)
            seq.lane(to[0]).steps[to[1]] = old
            seq.lane(frm[0]).steps[frm[1]] = sequencer.Step()
    _hear(T, synth, to[0], 100)
    e.seq_changed()


def lane_len(T, synth, rid, d):
    """One row shorter / longer (a run of presses is one undo step)."""
    e = T.engine
    seq = e.seq
    now, what = time.time(), (synth, e.slot, seq.current)
    if now - _resized[0] > 1.5 or what != _resized[1]:
        seq.snapshot()
    _resized[0], _resized[1] = now, what
    if synth:
        seq.change_lane_length(rid, d)
    else:
        _manual(e, seq).add(rid)                                # (by hand: Shift + push leaves it alone)
        seq.change_lane(rid, "length", d)
    e.seq_changed()


def _manual(e, seq):
    """The drum lanes whose length was set by hand in this pattern (they are left out of Shift + push). Kept in memory: a pattern just opened
    has the lanes that are not as long as most of them counted as by hand."""
    import sequencer
    sets = seq.__dict__.setdefault("_roll_manual", {})
    got = sets.get(seq.current)
    if got is None:
        n = getattr(getattr(e, "drums", None), "lanes", None) or sequencer.LANES
        lens = {i: seq.lane(i).length for i in range(n)}
        common = max(set(lens.values()), key=lambda v: (list(lens.values()).count(v), v)) if lens else 0
        got = sets[seq.current] = {i for i, v in lens.items() if v != common}
    return got


def group_len(T, synth, st, rid, d):
    """Shift + push on a - or +: every row whose length was never set by hand gets d steps more or fewer (16). One undo step."""
    e = T.engine
    seq = e.seq
    manual = None if synth else _manual(e, seq)
    seq.snapshot()
    _resized[0], _resized[1] = 0.0, None                        # (the next one - or + on its own is a new undo step)
    if synth:
        seq.change_track("length", d)                           # (the rows with a length of their own keep it: it is theirs, not the pattern's)
    else:
        for x in st["rows"]:
            if x["id"] not in manual:
                seq.change_lane(x["id"], "length", d)
    e.seq_changed()


def _gesture(what):
    """True for the first of a run of changes to one thing (it takes the undo snapshot)."""
    now = time.time()
    first = now - _edited["t"] > 1.5 or _edited["what"] != what
    _edited["t"], _edited["what"] = now, what
    return first


def set_note(T, synth, rid, step, field, value):
    import sequencer
    e = T.engine
    seq = e.seq
    if _gesture((synth, e.slot, seq.current, rid, step, field)):
        seq.snapshot()
    with seq.lock:
        n = seq.note(step, rid) if synth else seq.step(rid, step)
        if n is None or (not synth and not n.on):
            return
        if field == "vel":
            n.vel = max(1, min(127, int(value)))
        elif field == "chance":
            n.chance = max(0, min(len(sequencer.CHANCES) - 1, int(value)))
            sequencer.tidy_chance(n.chance, n.comp)
        elif field == "ratchet":
            n.ratchet = max(1, min(sequencer.MAX_RATCHET, int(value)))
        elif field == "length" and synth:
            n.length = max(1, min(MAX_STEPS, int(value)))
    e.seq_changed()


# ------------------------------------------------------------------ the controls

def active(T):
    """The roll is what is on screen (the same test native.py draws it by)."""
    if DISABLED:
        return False
    try:
        import native
        import endlesspage
        if not T.engine or T.fx_page or not T.seq_page:
            return False
        if getattr(T, "arp_pop", 0) or getattr(T, "pads_pop", 0):
            return False
        menu = getattr(T, "_mpc_menu", None)
        if menu is not None and (menu.open or menu.kits.open):
            return False
        if endlesspage.on_page(T, menu):
            return False
        return bool(native.on_synth_seq_page(T, menu) or (native.on_seq_page(T, menu) and T.engine.drums is not None))
    except Exception:                                           # noqa: BLE001
        return False


def _positions(n):
    return [LESS, MORE] + list(range(n))


def turn(T, r, shift, way, st=None):
    """The wheel by one notch: along the row (Shift: down / up the rows). With the push held: the note's length."""
    st = st or state(T)
    i = _fix(T, r, st)
    if i is None:
        return
    rows = st["rows"]
    row = rows[i]
    if r.pads and not shift:
        if st["synth"]:                                          # a pad held: its note gets longer / shorter
            for ent in r.pads.values():
                ent["turned"] = True
                j = _find(st, ent["rid"])
                if j is not None:
                    s, n = note_at(rows[j], ent["step"])
                    if n is not None:
                        ent["step"] = s
                        set_note(T, True, ent["rid"], s, "length", n[0] + way)
            return
    if r.push_down is not None:
        r.push_turned = True
        if st["synth"] and r.col >= 0:
            s, n = note_at(row, r.col)
            if n is not None:
                set_note(T, True, row["id"], s, "length", n[0] + way)
        return
    if shift:
        j = max(0, min(len(rows) - 1, i + way))
        r.row = rows[j]["id"]
        if not st["synth"]:
            try:
                T.seqp.lane = r.row                              # (the sound pages open on the drum you are on)
                T.drum_voice = T.seqp.voice()
            except Exception:                                    # noqa: BLE001
                pass
        n = rows[j]["len"]
        if r.col >= n:
            r.col = max(0, n - 1)
        return
    pos = _positions(row["len"])
    k = pos.index(r.col) if r.col in pos else 2
    r.col = pos[max(0, min(len(pos) - 1, k + way))]


def click(T, r, shift=False):
    """The wheel was pushed and let go without turning. With Shift on a - or +: every row not changed by hand, 16 steps (group_len)."""
    st = state(T)
    i = _fix(T, r, st)
    if i is None:
        return
    row = st["rows"][i]
    rid, synth = row["id"], st["synth"]
    if r.col in (LESS, MORE):
        if shift:
            group_len(T, synth, st, rid, -16 if r.col == LESS else 16)
        else:
            lane_len(T, synth, rid, -1 if r.col == LESS else 1)
        return
    s, n = note_at(row, r.col)
    if r.carry is not None:
        frm = r.carry
        r.carry = None
        if frm != (rid, r.col) and frm != (rid, s):
            move_note(T, synth, frm, (rid, r.col))
        return
    if n is not None:
        r.carry = (rid, s)                                       # picked up: it moves when the cursor does, and lands where you push
        return
    if r.col < row["len"]:
        place(T, r, synth, rid, r.col)


def erase(T, r):
    st = state(T)
    i = _fix(T, r, st)
    if i is None:
        return
    row = st["rows"][i]
    synth = st["synth"]
    if r.carry is not None:
        rid, s = r.carry
        r.carry = None
        remove(T, synth, rid, s)
        return
    if r.col >= 0:
        s, n = note_at(row, r.col)
        if n is not None:
            remove(T, synth, row["id"], s)


def pot(T, r, field, val):
    """K1 (velocity), K2 (chance), K3 (ratchet) are pots: the position, end to end, picks the value."""
    import sequencer
    st = state(T)
    i = _fix(T, r, st)
    if i is None:
        return
    row = st["rows"][i]
    if field == "vel":
        v = max(1, min(127, int(val)))
        r.vel[T.engine.slot] = v                                  # (the next notes put down get it too)
    elif field == "chance":
        v = int(round(val / 127.0 * (len(sequencer.CHANCES) - 1)))
    else:
        v = 1 + min(sequencer.MAX_RATCHET - 1, int(val / 128.0 * sequencer.MAX_RATCHET))
    if r.col < 0:
        return
    s, n = note_at(row, r.col)
    if n is not None:
        set_note(T, st["synth"], row["id"], s, field, v)


def octave(board, num, val):
    """Shift + MINUS (CC 56) / Shift + PLUS (CC 104): the pads' octave down / up. True when it was dealt with."""
    T = board.T
    if not active(T):
        return False
    if val:
        T.octave = max(-4, min(4, getattr(T, "octave", 0) + (1 if num == 104 else -1)))
        try:
            T.say("OCTAVE %s" % ("%+d" % T.octave if T.octave else "0"), 2)
        except Exception:                                       # noqa: BLE001
            pass
    return True


def fader(T, r, shift, val):
    """The fader has end stops, so it moves the cursor by how far it is moved: up moves it up the rows (down does nothing); with Shift
    it is the other way round."""
    last, r.fader = r.fader, int(val)
    if last is None:
        return
    d = int(val) - last
    way = d if not shift else -d
    if way <= 0:
        r.fader_acc = 0.0                                        # (the other way: nothing, and the travel so far is dropped)
        return
    r.fader_acc += way
    n = int(r.fader_acc // FADER_PER_ROW)
    if n:
        r.fader_acc -= n * FADER_PER_ROW
        st = state(T)
        for _ in range(n):
            turn(T, r, True, 1 if shift else -1, st)             # (Shift + wheel's move: 1 = down, -1 = up)


def handle(board, num, val):
    """Called first by stepentry's cc. True when the roll took the message."""
    T = board.T
    if num not in (WHEEL, PUSH, ERASE, BACK, K1_ABS, K2_ABS, K3_ABS, FADER_ABS, ZOOM_CC) + K_CLICKS or not active(T):
        return False
    r = roll(T)
    if num == WHEEL:
        if val:
            step = val - 128 if val > 63 else val
            if step:
                turn(T, r, board.shift, 1 if step > 0 else -1)
        return True
    if num == PUSH:
        if val:
            r.push_down, r.push_turned = time.monotonic(), False
        else:
            was, r.push_down = r.push_down, None
            if was is not None and not r.push_turned:
                click(T, r, board.shift)
        return True
    if num == ERASE:
        if board.shift:
            return False
        if val:
            erase(T, r)
        return True
    if num == BACK:
        if val and r.carry is not None:
            r.carry = None                                        # (the note stays where it was)
            return True
        return False
    if num == ZOOM_CC:
        if val:
            r.zoom = not r.zoom                                     # SEQ: half height rows and back
        return True
    if num == FADER_ABS:
        fader(T, r, board.shift, val)
        return True
    if num in K_CLICKS:
        return True                                               # (the pots' clicks: their positions are used)
    pot(T, r, {K1_ABS: "vel", K2_ABS: "chance", K3_ABS: "ratchet"}[num], val)
    return True


# ------------------------------------------------------------------ the pads

def pad_row(T, p):
    """The row id (a drum's lane, or a synth note's pitch) of pad p, or None for a pad that is neither."""
    try:
        if T.synth_shown():
            return int(T.msyn.pad_note(p))
        r, c = divmod(p, 8)
        if c >= 4:
            return None
        lane = r * 4 + c
        return lane if lane < T.engine.drums.lanes else None
    except Exception:                                           # noqa: BLE001
        return None


def pad(board, p, vel):
    """A pad went down / up (stepentry's pad calls this, then the pad plays as usual)."""
    T = board.T
    if not active(T):
        return
    r = roll(T)
    if not vel:
        ent = r.pads.pop(p, None)
        if ent and not ent["new"] and not ent["turned"]:
            remove(T, T.synth_shown(), ent["rid"], ent["step"])      # a tap on a note takes it off
        return
    if board.shift or r.pads.get(p) is not None:
        return
    try:
        import movesynth
        if movesynth.live_on(T, T.engine):
            return                                              # recording live: the pad's own recording is the note
    except Exception:                                           # noqa: BLE001
        pass
    rid = pad_row(T, p)
    if rid is None:
        return
    st = state(T)
    j = _find(st, rid)
    if j is None:
        return
    row = st["rows"][j]
    r.row = rid
    if not st["synth"]:
        try:
            T.seqp.lane = rid
            T.drum_voice = T.seqp.voice()
        except Exception:                                       # noqa: BLE001
            pass
    if r.col < 0:
        r.col = 0
    if r.col >= row["len"]:
        r.col = max(0, row["len"] - 1)
    s, n = note_at(row, r.col)
    if n is None:
        place(T, r, st["synth"], rid, r.col, hear=False)
        r.pads[p] = {"rid": rid, "step": r.col, "new": True, "turned": False}
    else:
        r.pads[p] = {"rid": rid, "step": s, "new": False, "turned": False}


def pad_lights(T, out):
    """out: the 32 pad lights as they were. The pads whose note is on the cursor's step are lit bright; the cursor's row, yellow."""
    r = roll(T)
    st = state(T)
    i = _fix(T, r, st)
    if i is None or r.col < 0:
        return out
    rows = {x["id"]: x for x in st["rows"]}
    out = list(out)
    for p in range(32):
        rid = pad_row(T, p)
        if rid is None or rid not in rows:
            continue
        s, n = note_at(rows[rid], r.col)
        if n is not None:
            out[p] = 127
        elif rid == r.row:
            out[p] = 7
        elif st["synth"]:
            out[p] = 45 if rid % 12 == T.engine.seq.root else 20
        else:
            out[p] = 20
    return out


# ------------------------------------------------------------------ drawing

def _cell(c, x, y, edge, rh=None):
    c.frame(x, y, CELL, rh or CELL, edge)


def _pill(c, x, y, plus, cursor, rh=None):
    rh = rh or CELL
    c.rect(x, y, 12, rh, YELLOW)
    c.rect(x + 3, y + rh // 2 - 1, 6, 2, BLACK)
    if plus:
        n = min(8, rh - 2)
        c.rect(x + 5, y + (rh - n) // 2, 2, n, BLACK)
    if cursor:
        c.frame(x - 1, y - 1, 14, rh + 2, WHITE)
        c.frame(x, y, 12, rh, WHITE)


def draw(T, nat):
    """The roll on the canvas. Raises if something is wrong (native.py then draws the old page)."""
    c = nat.canvas
    c.clear(BLACK)
    r = roll(T)
    st = state(T)
    i = _fix(T, r, st)
    e = T.engine
    pat = "P%d" % (e.seq.current + 1) + (">%d" % (e.seq.queued + 1) if e.seq.queued is not None else "")
    c.text_px(2, 15, pat, YELLOW, 8, 0)
    rows = st["rows"]
    if i is None:
        return
    small = bool(r.zoom)                                            # half height: twice the rows (SEQ switches)
    rh, rp, nrows = (ZOOM_CELL, ZOOM_PITCH, ZOOM_ROWS) if small else (CELL, RPITCH, ROWS)
    gap = 13                                                        # the black space under the cursor's row, for the note's values
    nrows = max(1, min(nrows, (229 - Y0 - gap) // rp))
    longest = max([x["len"] for x in rows] or [1])
    cur = max(0, r.col)
    first = max(0, min(max(0, longest - COLS), cur - COLS // 2))
    top = max(0, min(max(0, len(rows) - nrows), i - nrows // 2))
    # the step numbers
    for k in range(COLS):
        s = first + k
        if s >= longest:
            break
        col = WHITE if s == r.col else (200, 200, 200) if s % 4 == 0 else DIM
        txt = str(s + 1)
        c.text_px(X0 + k * PITCH + CELL // 2 - len(txt) * 3, 15, txt, col, 8, 0)
    synth = st["synth"]
    carry = r.carry
    vel_new = new_vel(T, r)
    for k, row in enumerate(rows[top:top + nrows]):
        y = Y0 + k * rp + (gap if top + k > i else 0)               # (the rows under the cursor's row move down)
        here = row["id"] == r.row
        c.text_px(2, y + rh // 2 + 4, row["name"][:4], WHITE if here else DIM, 8, 0)
        _pill(c, 30, y, False, here and r.col == LESS, rh)
        _pill(c, 44, y, True, here and r.col == MORE, rh)
        for kk in range(COLS):
            s = first + kk
            x = X0 + kk * PITCH
            if s >= row["len"]:
                break
            playing = row["at"] == s
            _cell(c, x, y, EDGE_PLAY if playing else EDGE_BEAT if s % 4 == 0 else EDGE, rh)
        # the notes (and a synth's long ones holding over steps)
        for s, n in row["notes"].items():
            length, vel, chance, ratchet = n
            for off in range(length):
                t = s + off
                kk = t - first
                if not 0 <= kk < COLS or t >= row["len"]:
                    continue
                x = X0 + kk * PITCH
                if carry == (row["id"], s):
                    c.frame(x + 1, y + 1, CELL - 2, rh - 2, DIM)            # (picked up: where it came from)
                    continue
                if off:
                    c.rect(x + 1, y + 1, CELL - 2, rh - 2, TAIL)
                    continue
                h = max(3 if not small else 2, int((rh - 2) * min(127, vel) / 127.0))
                c.rect(x + 1, y + rh - 1 - h, CELL - 2, h, WHITE)
                if small:
                    continue                                            # (no room for the chance and the ratchet)
                if chance:
                    from sequencer import CHANCES
                    c.text_px(x + 2, y + 9, CHANCES[chance], BLACK if h >= 15 else DIM, 8, 0)
                for q in range(min(ratchet, 7) if ratchet > 1 else 0):
                    c.rect(x + 2 + q * 3, y + rh + 1, 2, 2, WHITE)
        # the cursor
        if here and r.col >= 0 and first <= r.col < first + COLS:
            x = X0 + (r.col - first) * PITCH
            s, n = note_at(row, r.col)
            if carry is not None:
                inner = rh - 4
                h = max(2, int(inner * min(127, _carried_vel(st, carry)) / 127.0))
                c.rect(x - 1, y - 1, CELL + 2, rh + 2, WHITE)              # (the lifted note: white edge, black gap, then its fill)
                c.rect(x + 1, y + 1, CELL - 2, rh - 2, BLACK)
                c.rect(x + 2, y + 2 + inner - h, CELL - 4, h, WHITE)
            else:
                if n is None and r.col < row["len"]:
                    gh = max(2, int((rh - 2) * vel_new / 127.0))
                    c.rect(x + 1, y + rh - 1 - gh, CELL - 2, gh, GHOST)    # (what a new note would be)
                c.frame(x - 1, y - 1, CELL + 2, rh + 2, WHITE)
                c.frame(x, y, CELL, rh, BLACK if n is not None else WHITE)      # (on a note: a black gap between the ring and the fill)
    if i is not None and top <= i < top + nrows and r.col >= 0:       # the note under the cursor: its values in the space under its row
        s_, n = note_at(rows[i], r.col)
        if n is not None:
            from sequencer import CHANCES
            ky = Y0 + (i - top) * rp + rh + gap - 2
            c.text_px(X0, ky, "VELOCITY: %d   CHANCE: %s   RATCHET: %d" % (n[1], CHANCES[n[2]], n[3]), DIM, 8, 0)
    # where the window is, along the bottom
    c.rect(X0, 232, COLS * PITCH - 2, 2, (50, 50, 50))
    if longest > COLS:
        w = int((COLS * PITCH - 2) * COLS / float(longest))
        c.rect(X0 + int((COLS * PITCH - 2 - w) * first / float(longest - COLS)), 232, w, 2, WHITE)


def _carried_vel(st, carry):
    j = _find(st, carry[0])
    if j is None:
        return 127
    n = st["rows"][j]["notes"].get(carry[1])
    return n[1] if n else 127
