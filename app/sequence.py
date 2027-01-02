"""The shown instrument's sequencer and automation, as the pages see them: what there is to draw, and the edits.
Drums have a row per drum, synths a row per note; every row has its own length. Nothing here draws or reads a button.
`s` is the session (sound.Sound)."""
import copy
import threading
import time

import autom
import notes
import sequencer
from sequencer import CHANCES

NEW_VEL = 127                   # a note put on here starts at full velocity
_epoch = [0.0]
_clip = [None]                   # a copied step: ("drum" or "synth", its values)
_resized = [0.0, None]            # when a row was last made longer or shorter, and in which pattern
_auto_resized = [0.0]


def synth_shown(e):
    return bool(e.slot is not None and e.slots[e.slot] and e.is_synth(e.slots[e.slot]))


def is_choice(drums, param):
    if param in getattr(drums, "fast_params", ()):        # a long list (the sampler's files): not a mode
        return False
    try:
        return drums.kind(param) in ("menu", "onoff")
    except Exception:                                     # noqa: BLE001
        return False


def _playhead(e, seq, synth, rid):
    if not e.playing:
        return -1
    try:
        if not synth:
            return seq.position(e._heard_frame(), e.frames_per_beat())[rid]
        n = seq.pattern.lane_length(rid)
        k = seq.raw_step(e._heard_frame(), e.frames_per_beat(), rid)
        return sequencer.phys(k % (sequencer.live_len(n, seq.trip) or 1), seq.trip)
    except Exception:                                           # noqa: BLE001
        return -1


def _clock(e, seq, synth):
    """When PLAY's step 0 sounded, on this machine's own clock: the viewer moves the playheads by it, so they don't wait
    for this file to be written and read."""
    spb = seq.pattern.steps_per_beat() * seq._tf() if synth else seq.spb(seq.pattern.lanes[0])
    epoch = time.monotonic() - (e._heard_frame() - seq.anchor) / float(e.rate)
    if abs(epoch - _epoch[0]) > 0.03:             # (the audio's clock moves a block at a time: small wobbles are not news)
        _epoch[0] = epoch
    return {"epoch": round(_epoch[0], 3), "spb": spb, "fpb": e.frames_per_beat(), "rate": e.rate}


def state(s):
    """The rows, top one first: {name, id, len, notes: {step: [steps it lasts, velocity, chance]}, at: playing}."""
    e = s.e
    seq = e.seq
    synth = synth_shown(e)
    rows = []
    with seq.lock:
        if synth:
            p = seq.pattern
            used = {pitch for ns in p.notes.values() for pitch in ns}
            scale = {seq.row_note(r) for r in range(seq.note_row_floor(127) + 1)}
            for pitch in sorted(x for x in used | scale if 0 <= x <= 127)[::-1]:
                on = {s: [int(ns[pitch].length), int(ns[pitch].vel), int(ns[pitch].chance), CHANCES[ns[pitch].chance], int(ns[pitch].ratchet), int(ns[pitch].wander)]
                      for s, ns in p.notes.items() if pitch in ns}
                rows.append({"name": notes.note_name(pitch), "id": pitch, "len": p.lane_length(pitch), "notes": on})
            home = seq.row_note(seq.low)
        else:
            d = e.drums
            names = getattr(d, "lane_names", None) or d.lane_short
            for i in range(d.lanes):
                ln = seq.lane(i)
                on = {s: [1, int(st.vel), int(st.chance), CHANCES[st.chance], int(st.ratchet)]
                      for s, st in enumerate(ln.steps[:ln.length]) if st.on}
                rows.append({"name": str(names[i]) if i < len(names) else "L%d" % (i + 1), "id": i,
                             "len": ln.length, "notes": on})
            home = 0
        heads = getattr(seq.pattern, "heads", None)
        for r in rows:
            r["at"] = -1 if heads else _playhead(e, seq, synth, r["id"])
        extra = {"heads": None}
        if heads or synth:
            extra = {"length": seq.pattern.length, "heads": None}
            if heads:
                extra["clock"] = _clock(e, seq, synth) if e.playing else None
                extra["heads"] = [dict(h, mult=notes.SPEEDS[h["speed"]][1], start=notes.head_section(h, seq.pattern.length)[0],
                                       size=notes.head_section(h, seq.pattern.length)[1], speed_text=notes.SPEEDS[h["speed"]][0],
                                       way_text=notes.WAYS[h["way"]],
                                       gate_text=notes.GATES[h["gate"]][0]) for h in heads]
    return {"kind": "synth" if synth else "drum", "slot": e.slot, "pattern": seq.current, "queued": seq.queued, "home": home, "rows": rows,
            "speed": SPEED_WORDS.get(sequencer.RATES[_rate(seq, synth)][1], ""), **extra}


def _owners(d, synth):
    """{setting: the drums whose pages have it}, and every drum's settings in page order. A synth has one "drum"."""
    voices = [0] if synth else [d.lane_voice[i] if i < len(getattr(d, "lane_voice", [])) else i for i in range(d.lanes)]
    owners, mine = {}, []
    for i, voice in enumerate(voices):
        params = []
        for _name, page in d.pages(voice):
            for p in page:
                if p is not None and p not in params and d.lockable(p):
                    params.append(p)
                    owners.setdefault(p, []).append(i)
        mine.append(params)
    return owners, mine


def auto_state(s):
    """The automation page: a row per automated setting, and the settings that can be added (for the drum picked)."""
    e = s.e
    seq, d = e.seq, e.drums
    synth = synth_shown(e)
    owners, mine = _owners(d, synth)
    names = [] if synth else [str(x) for x in (getattr(d, "lane_names", None) or d.lane_short)]

    def name(p, drum=None):
        at = owners.get(p, [])
        label = str(d.label(p))
        if synth or not at or len(at) == len(mine):
            return label
        i = at[0] if drum is None else drum
        return "%s %s" % (names[i] if i < len(names) else "L%d" % (i + 1), label)

    rows = []
    with seq.lock:
        lanes = autom.lanes(seq.pattern)
        for p in sorted(lanes):
            ln = lanes[p]
            at = -1
            if e.playing:
                _k, at = autom.position(seq, ln, e._heard_frame(), e.frames_per_beat())
                at = -1 if at is None else at
            steps = {i: [round(float(d.fraction(p, v)), 3), str(d.value_text(p, v))]
                     for i, v in ln.steps.items() if i < ln.length}
            line = autom.ramp({i: v for i, v in ln.steps.items() if i < ln.length}, ln.length)      # the steps between two points
            between = {i: [round(float(d.fraction(p, int(round(v)))), 3)] for i, v in enumerate(line)
                       if v is not None and i not in ln.steps}
            curve = [[x, round(float(d.fraction(p, int(round(y)))), 3)]
                     for x, y in autom.samples({i: v for i, v in ln.steps.items() if i < ln.length}, ln.length)]
            rows.append({"id": p, "name": name(p), "len": ln.length, "steps": steps, "between": between, "curve": curve, "at": at})
        drum = 0 if synth else max(0, min(len(mine) - 1, s.lane))
        choices = [[p, name(p, drum), p in lanes] for p in mine[drum]]       # (every setting of the drum: one already automated is taken up)
    return {"kind": "synth" if synth else "drum", "slot": e.slot, "pattern": seq.current, "queued": seq.queued,
            "drum": "" if synth else (names[drum] if drum < len(names) else ""), "rows": rows, "choices": choices}


def auto_command(s, c):
    e = s.e
    seq, d = e.seq, e.drums
    op, p = c["op"], int(c["id"])
    synth = synth_shown(e)
    with seq.lock:
        lanes = autom.lanes(seq.pattern)
        ln = lanes.get(p)
        undo = c.get("undo", True)
        if op == "len":
            now = time.time()
            undo, _auto_resized[0] = now - _auto_resized[0] > 1.5, now
        if undo:
            seq.snapshot()
            lanes = autom.lanes(seq.pattern)
            ln = lanes.get(p)
        if op == "new":
            if ln is None:
                src = seq.pattern if synth else seq.lane(s.lane)
                lanes[p] = autom.Lane(max(16, src.length), src.rate)
        elif ln is None:
            return
        elif op == "drop":
            del lanes[p]
        elif op == "len":
            for x in (lanes.values() if c.get("all") else [ln]):
                if x is not ln:
                    x.length = max(1, min(64, ln.length + int(c["d"])))
            ln.length = max(1, min(64, ln.length + int(c["d"])))
        else:
            i = int(c["step"])
            if op == "off":
                ln.steps.pop(i, None)
            elif op == "on" and "frac" in c:            # at the height of the crosshair
                top = max(1, int(d.stepped(p, 0, 100000)))
                if i < ln.length:
                    ln.steps[i] = max(0, min(top, int(round(float(c["frac"]) * top))))
            elif op == "on":                            # on the line between the points (nothing changes), else the step before it, else the setting
                line = autom.ramp({k: v for k, v in ln.steps.items() if k < ln.length}, ln.length)
                before = [k for k in ln.steps if k < i]
                if i < ln.length and line[i] is not None:
                    ln.steps[i] = int(round(line[i]))
                else:
                    ln.steps[i] = ln.steps[max(before)] if before else int(d.get_param(p))
            elif op == "turn" and i in ln.steps:
                way = 1 if int(c["d"]) > 0 else -1
                if is_choice(d, p):
                    ln.steps[i] = int(d.stepped(p, ln.steps[i], way))
                else:                                   # one height of 32 (about 3%) a press, and always on a height
                    top = max(1, int(d.stepped(p, 0, 100000)))
                    k = max(0, min(32, round(max(0.0, min(1.0, float(d.fraction(p, ln.steps[i])))) * 32) + way))
                    ln.steps[i] = int(round(k / 32.0 * top))
            elif op == "paint" and i in ln.steps and 0 <= int(c["to"]) < ln.length:
                ln.steps[int(c["to"])] = ln.steps[i]
    e.seq_changed()


def change_pattern(s, way=0, copy_it=False):
    """The shown instrument's next / previous pattern, or a copy of this one in the first empty place."""
    e = s.e
    seq = e.seq
    with seq.lock:
        now = seq.current if seq.queued is None else seq.queued
        if copy_it:
            free = [i for i, p in enumerate(seq.patterns) if i != now and p.empty()]
            if not free:
                return
            n = next((i for i in free if i > now), free[0])
            seq.patterns[n] = copy.deepcopy(seq.patterns[now])
        else:
            n = max(0, min(len(seq.patterns) - 1, now + way))
        seq.choose_pattern(n, e.playing)
    e.seq_changed()


_heard = [None, None]                        # the note hear() is sounding, and what ends it


def hear(s, synth, rid):
    """The note just put on or carried to another row, so you hear what you lay down (also while it plays)."""
    e = s.e
    if synth:
        if _heard[1] is not None and _heard[1].is_alive():       # (carried on quickly: the one before stops)
            _heard[1].cancel()
            e.note_off(_heard[0])
        e.note_on(rid, 100)
        _heard[:] = rid, threading.Timer(0.3, e.note_off, (rid,))
        _heard[1].start()
    elif e.playing:
        e.hit(rid, 100)
    else:
        e.audition(rid, 100)


# the pattern's speed, as the playheads' SPEED reads: 1X is a step for each 1/16. Steps per beat -> the words
SPEED_WORDS = {0.25: "1/16X", 0.5: "1/8X", 0.75: "3/16X", 1: "1/4X", 1.5: "3/8X", 2: "1/2X", 3: "3/4X", 4: "1X", 6: "1.5X", 8: "2X"}
SPEED_STOPS = [i for i in sequencer.RATE_ORDER if sequencer.RATES[i][1] not in (0.75, 1.5)]


def _rate(seq, synth):
    return seq.pattern.rate if synth else seq.pattern.lanes[0].rate


def change_speed(seq, synth, d):
    """The whole pattern a step faster or slower: every row of it."""
    with seq.lock:
        p, now = seq.pattern, sequencer.RATES[_rate(seq, synth)][1]
        there = [i for i in SPEED_STOPS if (sequencer.RATES[i][1] - now) * d > 0]
        if not there:
            return
        to = there[0 if d > 0 else -1]
        if synth:
            p.rate = to
            p.lane_rate.clear()
        else:
            for ln in p.lanes:
                ln.rate = to


def move(s, synth, c):
    """A note picked up and put down somewhere else; whatever was there is replaced. It keeps its velocity and chance."""
    e = s.e
    seq = e.seq
    frm, to = (int(c["from_id"]), int(c["from"])), (int(c["id"]), int(c["step"]))
    with seq.lock:
        if synth:
            p = seq.pattern
            note = seq.note(frm[1], frm[0])
            if note is None or frm == to:
                return
            seq.snapshot()
            seq.toggle(frm[1], frm[0])
            note.length = max(1, min(note.length, p.lane_length(to[0]) - to[1]))
            for at, ns in list(p.notes.items()):
                if to[0] not in ns:
                    continue
                if at < to[1] < at + ns[to[0]].length:       # dropped on a long note's tail: it stops short here
                    ns[to[0]].length = to[1] - at
                elif to[1] <= at < to[1] + note.length:      # a note starting under this one: replaced
                    seq.toggle(at, to[0])
            seq.toggle(to[1], to[0])
            p.notes[to[1]][to[0]] = note
        else:
            old = seq.step(*frm)
            if not old.on or frm == to:
                return
            seq.snapshot()
            if frm[0] != to[0]:
                old.locks = {}                        # (they belong to the other drum's settings)
            seq.lane(to[0]).steps[to[1]] = old
            seq.lane(frm[0]).steps[frm[1]] = sequencer.Step()
    hear(s, synth, to[0])
    e.seq_changed()


def _manual(e, seq):
    """The drum rows whose length was set by hand in this pattern (Select + A on a - or + leaves them out). Kept in memory: a pattern
    just opened has the rows that are not as long as most of them counted as by hand."""
    sets = seq.__dict__.setdefault("_roll_manual", {})
    got = sets.get(seq.current)
    if got is None:
        n = getattr(getattr(e, "drums", None), "lanes", None) or sequencer.LANES
        lens = {i: seq.lane(i).length for i in range(n)}
        common = max(set(lens.values()), key=lambda v: (list(lens.values()).count(v), v)) if lens else 0
        got = sets[seq.current] = {i for i, v in lens.items() if v != common}
    return got


def command(s, c):
    """An edit asked for by the sequencer or automation page."""
    e = s.e
    if e.slot is None or not e.slots[e.slot]:
        return
    seq = e.seq
    synth = synth_shown(e)
    if c["op"] == "undo":
        if seq.undo() is not None:
            e.seq_changed()
        return
    if c["op"] == "redo":
        if hasattr(seq, "redo") and seq.redo() is not None:
            e.seq_changed()
        return
    if c["op"] in ("pattern", "copy"):
        change_pattern(s, int(c.get("d", 0)), c["op"] == "copy")
        return
    if c["op"] in ("preview", "drum"):                   # the sound page: hear it, or go to the next drum
        if synth:
            note = seq.row_note(seq.low + 4)
            e.note_on(note, 100)
            threading.Timer(0.8 if c.get("long") else 0.3, e.note_off, (note,)).start()
        elif e.drums:
            if c["op"] == "drum":
                s.lane = (s.lane + int(c["d"])) % e.drums.lanes
            e.audition(s.lane, 100)
        return
    if c.get("kind") != ("synth" if synth else "drum"):
        return
    if c.get("page") == "auto":
        if e.drums:
            auto_command(s, c)
        return
    rid, op = int(c["id"]), c["op"]
    if op in ("seqmode", "head"):                        # playheads: the sequencer's kind, and one playhead's settings
        if synth or e.drums:
            if c.get("undo", True):
                seq.snapshot()
            if op == "seqmode":
                seq.set_mode(bool(c["heads"])) if synth else seq.set_mode(bool(c["heads"]), e.drums.lanes)
            else:
                what = str(c["what"])
                seq.change_head(int(c["n"]), what, c["to"] if what in ("span", "rows") else int(c["to"]))
            e.seq_changed()
        return
    if op == "hear":                             # a note being carried, over another row
        if synth or e.drums:
            hear(s, synth, rid)
        return
    if op == "speed":
        if c.get("undo", True):
            seq.snapshot()
        change_speed(seq, synth, int(c["d"]))
        e.seq_changed()
        return
    if op == "move":
        move(s, synth, c)
        return
    if op == "stepcopy":                         # Y held + B: the step under the cursor, to paste with Y + X
        step = int(c["step"])
        with seq.lock:
            if synth:
                at = seq.covering(step, rid)
                note = seq.note(at if at is not None else step, rid)
                _clip[0] = ("synth", copy.deepcopy(note) if note else None)
            else:
                _clip[0] = ("drum", copy.deepcopy(seq.step(rid, step)))
        return
    undo = c.get("undo", True)                   # (one undo step for a whole hold, not one per press)
    if op == "len":                              # a run of + / - presses is one undo step too: copying the pattern
        now, what = time.time(), (synth, e.slot, seq.current)      # for each one left the Brick seconds behind
        undo = now - _resized[0] > 1.5 or what != _resized[1] or bool(c.get("all"))
        _resized[0], _resized[1] = (0.0, None) if c.get("all") else (now, what)     # (Select + A: its own undo step)
    if undo:
        seq.snapshot()
    if op == "toggle":
        step = int(c["step"])
        if synth:
            start = seq.covering(step, rid)                  # (a long note: pressing anywhere on it takes it off)
            if start is not None:
                seq.toggle(start, rid)
            elif seq.toggle(step, rid):
                seq.note(step, rid).vel = NEW_VEL
                hear(s, synth, rid)
        elif seq.toggle(rid, step):                          # a new note: full velocity, always plays
            st = seq.step(rid, step)
            st.vel, st.chance = NEW_VEL, 0
            sequencer.forget_chance(st.comp)
            hear(s, synth, rid)
    elif op == "steppaste":                              # Y held + X: what was copied, on this step
        clip = _clip[0]
        if not clip or clip[0] != ("synth" if synth else "drum"):
            return
        src, step = clip[1], int(c["step"])
        fields = ("length", "vel", "chance", "ratchet", "locks", "nudge", "comp", "wander") if synth else ("on", "vel", "chance", "ratchet", "locks", "comp")
        with seq.lock:
            if synth:
                start = seq.covering(step, rid)
                if start is not None:
                    seq.toggle(start, rid)                   # (what is there goes first)
                if src is not None and seq.toggle(step, rid):
                    n = seq.note(step, rid)
                    for f in fields:
                        v = getattr(src, f)
                        setattr(n, f, dict(v) if isinstance(v, dict) else v)
            else:
                n = seq.step(rid, step)
                for f in fields:
                    v = getattr(src, f)
                    setattr(n, f, dict(v) if isinstance(v, dict) else v)
    elif op in ("length", "vel", "chance", "ratchet", "wander"):                  # one note, set to the value the viewer shows
        step, value = int(c["step"]), int(c["to"])
        with seq.lock:
            if synth:
                n = seq.note(step, rid)
            else:
                n = seq.step(rid, step) if op != "length" else None      # (a drum hit has no length)
            if n is None or (not synth and not n.on):
                return
            if op == "length":
                n.length = max(1, min(64, value))
            elif op == "vel":
                n.vel = max(1, min(127, value))
            elif op == "wander":
                if synth:
                    n.wander = max(0, min(notes.MAX_WANDER, value))
            elif op == "ratchet":
                n.ratchet = max(1, min(sequencer.MAX_RATCHET, value))
            else:
                n.chance = max(0, min(len(sequencer.CHANCES) - 1, value))
                sequencer.tidy_chance(n.chance, n.comp)
    elif op == "len":
        most = 64
        if synth and getattr(seq.pattern, "heads", None):    # (playheads: one length for the whole pattern)
            seq.change_track("length", int(c["d"]))
        elif not synth and getattr(seq.pattern, "heads", None):
            seq.change_head_length(int(c["d"]))
        elif c.get("all"):                                     # Select + A: every row that was never set by hand, 16 steps more or fewer
            d = int(c["d"])
            if synth:
                seq.change_track("length", d)                # (a row with a length of its own keeps it)
            else:
                hand = _manual(e, seq)
                for i in range(e.drums.lanes):
                    if i not in hand:
                        seq.change_lane(i, "length", d)
        elif synth:
            seq.change_lane_length(rid, int(c["d"]))
        else:
            hand = _manual(e, seq)
            hand.add(rid)                                    # (this row's length is its own from now on)
            n = max(1, min(most, seq.lane(rid).length + int(c["d"])))
            seq.change_lane(rid, "length", n - seq.lane(rid).length)
    else:
        return
    e.seq_changed()
