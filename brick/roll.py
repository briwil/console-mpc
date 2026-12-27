"""The Brick's piano roll, Console's side: writes out the shown instrument's sequencer for the viewer to draw, and
does the edits the viewer asks for. Runs as a thread inside Console (see start.py); Console's own files are not
changed. Drums have a row per drum, synths a row per note; every row has its own length."""
import copy
import gc
import json
import os
import socket
import sys
import threading
import time

import envpage
import soundlist
import nav
import popups
import songs
import wavepage

STATE, PORT = "/tmp/console-seq.json", 17902
AUTO = "/tmp/console-auto.json"       # written while the automation page is up
DECK = songs.STATE
WAVE = wavepage.STATE
ENV = "/tmp/console-env.json"         # written while the envelope page is up
PARAMS = "/tmp/console-params.json"    # the LFO / mixer / effect pages: what Console's sound-page routine was asked to draw (the viewer draws it)
GRID = {}
STRIP = "/tmp/console-strip.json"      # the words along the top: which stage is lit, the page, the tape position
SOUND = "/tmp/console-sound.json"     # written while the sound page (all the settings in one list) is up
ARP = "/tmp/console-arp.json"         # written while an arpeggiator page is up
SONG = "/tmp/console-song.json"       # written while the song page is up
NEW_VEL = 127                   # a note put on here starts at full velocity


def _transport():
    for o in gc.get_objects():
        if type(o).__name__ == "Transport" and getattr(o, "engine", None) is not None:
            return o
    return None


def _shown(T):
    native = sys.modules.get("native")
    return bool(T.seq_page and not T.fx_page and not getattr(T, "auto_page", False)
                and getattr(native, "WIDE", None) not in ("menu", "make", "song", "mixer", "fx", "lfo", "tape")
                and T.engine.drums)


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


_epoch = [0.0]


def _clock(e, seq, synth):
    """When PLAY's step 0 sounded, on this machine's own clock: the viewer moves the playheads by it, so they don't wait
    for this file to be written and read."""
    spb = seq.pattern.steps_per_beat() * seq._tf() if synth else seq.spb(seq.pattern.lanes[0])
    epoch = time.monotonic() - (e._heard_frame() - seq.anchor) / float(e.rate)
    if abs(epoch - _epoch[0]) > 0.03:             # (the audio's clock moves a block at a time: small wobbles are not news)
        _epoch[0] = epoch
    return {"epoch": round(_epoch[0], 3), "spb": spb, "fpb": e.frames_per_beat(), "rate": e.rate}


def state(T):
    """The rows, top one first: {name, id, len, notes: {step: [steps it lasts, velocity, chance]}, at: playing}."""
    from sequencer import CHANCES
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
            import notes
            extra = {"length": seq.pattern.length, "heads": None}
            if heads:
                extra["clock"] = _clock(e, seq, synth) if e.playing else None
                extra["heads"] = [dict(h, mult=notes.SPEEDS[h["speed"]][1], start=notes.head_section(h, seq.pattern.length)[0],
                                       size=notes.head_section(h, seq.pattern.length)[1], speed_text=notes.SPEEDS[h["speed"]][0],
                                       way_text=notes.WAYS[h["way"]],
                                       gate_text=notes.GATES[h["gate"]][0]) for h in heads]
    return {"kind": "synth" if synth else "drum", "slot": e.slot, "pattern": seq.current, "queued": seq.queued, "home": home, "rows": rows, **extra}


def _auto_shown(T):
    native = sys.modules.get("native")
    return bool(T.seq_page and not T.fx_page and getattr(T, "auto_page", False) is True
                and getattr(native, "WIDE", None) not in ("menu", "make", "song", "mixer", "fx", "lfo", "tape")
                and T.engine.drums)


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


def auto_state(T):
    """The automation page: a row per automated setting, and the settings that can be added (for the drum picked)."""
    import autom
    e = T.engine
    seq, d = e.seq, e.drums
    synth = bool(T.synth_shown())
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
        drum = 0 if synth else max(0, min(len(mine) - 1, T.seqp.lane))
        choices = [[p, name(p, drum), p in lanes] for p in mine[drum]]       # (every setting of the drum: one already automated is taken up)
    return {"kind": "synth" if synth else "drum", "slot": e.slot, "pattern": seq.current, "queued": seq.queued,
            "drum": "" if synth else (names[drum] if drum < len(names) else ""), "rows": rows, "choices": choices}


_auto_resized = [0.0]


def auto_command(T, c):
    import autom
    import knobgate
    e = T.engine
    seq, d = e.seq, e.drums
    op, p = c["op"], int(c["id"])
    synth = bool(T.synth_shown())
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
                src = seq.pattern if synth else seq.lane(T.seqp.lane)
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
                if knobgate.is_choice(d, p):
                    ln.steps[i] = int(d.stepped(p, ln.steps[i], way))
                else:                                   # one height of 32 (about 3%) a press, and always on a height
                    top = max(1, int(d.stepped(p, 0, 100000)))
                    k = max(0, min(32, round(max(0.0, min(1.0, float(d.fraction(p, ln.steps[i])))) * 32) + way))
                    ln.steps[i] = int(round(k / 32.0 * top))
            elif op == "paint" and i in ln.steps and 0 <= int(c["to"]) < ln.length:
                ln.steps[int(c["to"])] = ln.steps[i]
    e.seq_changed()


def arp_state(T):
    """The arpeggiator pages' 16-step rhythm (0 rest, 1 note, 2 accent), or None when they aren't up."""
    native = sys.modules.get("native")
    if getattr(native, "WIDE", None) != "lfo" or T.seq_page or not (T.drum_page and T.mlfo.arp_on_page()):
        return None
    return list(T.mlfo.cfg()["rhythm"][:16])


def song_state(T):
    """What the Brick's song page shows: a column per instrument, a line per row."""
    if nav.section(T) != "song":
        return None
    sg = T.song
    slots = sg.slots()
    rows = [{"pats": [-1 if r["pats"].get(s) is None else r["pats"][s] for s in slots], "repeat": r["repeat"]}
            for r in list(sg.rows)]
    return {"names": [sg.short(s) for s in slots], "rows": rows, "on": sg.on, "loop": sg.loop,
            "playing": sg.playing_row if T.playing else None, "bounce": _bounce(T)}


def _bounce(T):
    try:
        import bounce
        return bounce.state(T)
    except Exception:                                  # noqa: BLE001
        return None


def change_pattern(T, way=0, copy_it=False):
    """The shown instrument's next / previous pattern, or a copy of this one in the first empty place."""
    e = T.engine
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


PRESETS = "/tmp/console-presets.json"    # the presets page: the one you are on, and the list when it is open (the viewer draws it)


def preset_state(T):
    nat = sys.modules.get("native")
    if getattr(nat, "WIDE", None) != "presets":
        return None
    try:
        import fxpages
        import presetpop
        pr = T.presets
        n = pr.total()
        name, mine = fxpages._preset_name(pr, pr.pos) if n else ("NONE", False)
        bank = pr.bank_label()
        out = {"top": ("BANK " + str(bank).upper()) if bank else "", "name": name, "mine": mine, "pos": pr.pos, "n": n,
               "open": bool(presetpop.is_open() and n)}
        if out["open"]:
            first = max(0, min(pr.pos - 3, n - 7))
            out["first"] = first
            out["list"] = [list(fxpages._preset_name(pr, i)) for i in range(first, min(n, first + 7))]
        return out
    except Exception:                                  # noqa: BLE001
        return None


MAKE = "/tmp/console-make.json"          # the instrument boxes (8, four across): names, pictures, which is picked (the viewer draws it)
_pics = {}


def _picture(mid):
    """The instrument's picture for its box: 80 rows of 58 greys (0..255), as base64 (the middle 46 dots of its picture, each dot 1.25 across)."""
    if mid not in _pics:
        out = None
        try:
            import base64
            import numpy as np
            img = sys.modules["pages"].instrument_image(mid)
            if img is not None:
                part = img[:, 41:87].astype(np.float32)
                big = part.repeat(5, 0).repeat(5, 1)[:320, :232]
                big = np.pad(big, ((0, 320 - big.shape[0]), (0, 232 - big.shape[1])))
                grey = big.reshape(80, 4, 58, 4).mean((1, 3))
                out = base64.b64encode((grey * 255).clip(0, 255).astype(np.uint8).tobytes()).decode()
        except Exception:                              # noqa: BLE001
            out = None
        _pics[mid] = out
    return _pics[mid]


def make_state(T):
    nat = sys.modules.get("native")
    if getattr(nat, "WIDE", None) != "make":
        return None
    try:
        import instpage
        names = {m: title for m, title in instpage.machines()}
        e = T.engine
        slots = []
        for i, mid in enumerate(e.slots[:8]):
            slots.append(None if not mid else {"name": str(names.get(mid, mid) or "-").upper(), "muted": i in e.slot_mutes,
                                              "pic": _picture(mid)})
        import colour
        return {"slots": slots, "row": int(T.instp.row), "playing": bool(e.playing), "g1": list(colour.GREENS[1]), "g2": list(colour.GREENS[2])}
    except Exception:                                  # noqa: BLE001
        return None


def params_state(T):
    """The page up is one of Console's plain 8-setting pages (LFO, mixer, sends, inserts, pads, arpeggiator): its title and the eight
    places (and the arpeggiator's 16 steps)."""
    nat = sys.modules.get("native")
    if not GRID or not GRID.get("plain") or nat is None or GRID.get("wide") != getattr(nat, "WIDE", None):
        return None
    out = {"title": GRID["title"], "items": GRID["items"]}
    try:
        ml = T.mlfo
        if getattr(nat, "WIDE", None) == "lfo" and not T.seq_page and T.drum_page and ml.arp_on_page():
            cfg = ml.cfg()
            out["title"] = ("ARP 2" if ml.arp_second() else "ARP") + ("  ON" if cfg["on"] else "  OFF")
            out["rhythm"] = list(cfg["rhythm"][:16])
        if getattr(nat, "WIDE", None) == "punch":                     # the punch effects' page: the steps along the top, nothing picked
            import punch
            import sequencer
            pu = T.punch
            ln = pu.ln()
            first = pu.page * 16
            trip = pu.trip()
            now_fx = pu.now() or pu.held_mask()
            head = "FX%d" % (pu.st().current + 1)
            right = head if not now_fx else str(punch.label(now_fx, short=True))[:8]
            out["title"] = (str(punch.NAMES[pu.lane]).upper()[:14] + "  " + right).strip()
            out["rhythm"] = [0 if first + i >= ln.length or sequencer.dark(first + i, trip) else 1 if first + i in ln.steps else 0
                             for i in range(16)]
            at = pu.playing_step()
            out["ring"] = (at - first) if at is not None and 0 <= at - first < 16 else -1
            out["nopick"] = True
    except Exception:                                  # noqa: BLE001
        pass
    return out


def strip(T):
    """Console's own stage bar (mpcui/stagebar.py), drawn by its own code on a little canvas: the same font, size and colours as
    its other pages. Only the 9 rows are kept (as hex)."""
    try:
        import native
        import stagebar
        c = native.Canvas()
        stagebar.draw(c, T, native.W, 0, native.ACC)
        return {"rgb": c.px[:9].tobytes().hex()}
    except Exception:                                  # noqa: BLE001
        return None


def write(path, data, last):
    """Puts data (None: no file) in the file, only when it differs from last time. Returns the text."""
    text = None if data is None else json.dumps(data)
    if text != last:
        if text is None:
            os.remove(path)
        else:
            with open(path + ".new", "w") as fh:
                fh.write(text)
            os.replace(path + ".new", path)
    return text


_clip = [None]                   # a copied step: ("drum" or "synth", its values)
_resized = [0.0, None]            # when a row was last made longer or shorter, and in which pattern


def hear(T, synth, rid):
    """The note just put on, so you hear what you laid down."""
    e = T.engine
    if synth:
        e.note_on(rid, 100)
        threading.Timer(0.3, e.note_off, (rid,)).start()
    else:
        e.audition(rid, 100)


def move(T, synth, c):
    """A note picked up and put down somewhere else; whatever was there is replaced. It keeps its velocity and chance."""
    import sequencer
    e = T.engine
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
            for s, ns in list(p.notes.items()):
                if to[0] not in ns:
                    continue
                if s < to[1] < s + ns[to[0]].length:         # dropped on a long note's tail: it stops short here
                    ns[to[0]].length = to[1] - s
                elif to[1] <= s < to[1] + note.length:       # a note starting under this one: replaced
                    seq.toggle(s, to[0])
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
    hear(T, synth, to[0])
    e.seq_changed()


def _manual(e, seq):
    """The drum rows whose length was set by hand in this pattern (Select + A on a - or + leaves them out). Kept in memory: a pattern
    just opened has the rows that are not as long as most of them counted as by hand."""
    import sequencer
    sets = seq.__dict__.setdefault("_roll_manual", {})
    got = sets.get(seq.current)
    if got is None:
        n = getattr(getattr(e, "drums", None), "lanes", None) or sequencer.LANES
        lens = {i: seq.lane(i).length for i in range(n)}
        common = max(set(lens.values()), key=lambda v: (list(lens.values()).count(v), v)) if lens else 0
        got = sets[seq.current] = {i for i, v in lens.items() if v != common}
    return got


def command(T, c):
    e = T.engine
    seq = e.seq
    synth = bool(T.synth_shown())
    if c["op"] in ("song", "input", "mode", "track", "arm", "preset", "env", "setting", "name", "browse", "start", "grid", "zoom", "bar", "loop", "instmenu", "picker", "deck", "wave", "projset", "slotrow"):    # done by Console's own thread, which plays the tape
        nav.ask(c)
        return
    if c["op"] == "undo":
        if seq.undo() is not None:
            e.seq_changed()
        return
    if c["op"] == "redo":
        if hasattr(seq, "redo") and seq.redo() is not None:
            e.seq_changed()
        return
    if c["op"] == "mute":                                # the mixer: the picked instrument
        i = int(c["slot"])
        if 0 <= i < len(e.slots) and e.slots[i]:
            e.mute_slot(i)
        return
    if c["op"] == "rhythm":
        if arp_state(T) is not None:
            r, i = T.mlfo.cfg()["rhythm"], int(c["step"])
            r[i] = max(0, min(2, r[i] + int(c["d"])))
            e.seq_changed()
        return
    if c["op"] in ("pattern", "copy"):
        change_pattern(T, int(c.get("d", 0)), c["op"] == "copy")
        return
    if c["op"] in ("preview", "drum"):                   # the sound page: hear it, or go to the next drum
        if synth:
            note = seq.row_note(seq.low + 4)
            e.note_on(note, 100)
            threading.Timer(0.8 if c.get("long") else 0.3, e.note_off, (note,)).start()
        elif e.drums:
            if c["op"] == "drum":
                T.seqp.lane = (T.seqp.lane + int(c["d"])) % e.drums.lanes
                T.drum_voice = T.seqp.voice()
            e.audition(T.seqp.lane, 100)
        return
    if c.get("kind") != ("synth" if synth else "drum"):
        return
    if c.get("page") == "auto":
        if e.drums:
            auto_command(T, c)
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
    if op == "move":
        move(T, synth, c)
        return
    if op == "stepcopy":                         # Y held + B: the step under the cursor, to paste with Y + X
        import copy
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
                hear(T, synth, rid)
        elif seq.toggle(rid, step):                          # a new note: full velocity, always plays
            import sequencer
            st = seq.step(rid, step)
            st.vel, st.chance = NEW_VEL, 0
            sequencer.forget_chance(st.comp)
            hear(T, synth, rid)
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
        import sequencer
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
                    import notes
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


def _no_grow(sp):
    """The setting being changed stays its own size, with nothing moving: it is just the white one. (Console grows it
    and pushes the others aside, which is many frames of drawing on the Brick.)"""
    grid = sp.grid

    def flat(nat, key, top, title, items, active, now, *more, **kw):
        if active is not None:
            items = [(a, b, 1.0 if i == active else 0.25) for i, (a, b, _idle) in enumerate(items)]
        grid(nat, key, top, title, items, None, now, *more, **kw)

    sp.grid = flat
    sp.TAU = sp.TAU_BACK = 0.001


def _machine_of(T):
    e = T.engine
    return e.drums if e and e.drums else None


def _sound_page():
    """The sound, LFO, mixer and effect pages on the Brick: the first setting is top left (the MPC starts bottom left, like its pads), and
    which of the 8 places hold a setting is written out so the selector can skip the blank ones."""
    sp, fx = sys.modules.get("soundpage"), sys.modules.get("fxpages")
    if sp is None or not hasattr(sp, "draw") or not hasattr(fx, "draw_lfo") or getattr(sp, "_brick", False):
        return
    rows, seen = sp.by_pad_rows, [None]

    def in_order(items, active):
        out = (list(items[:8]) + [("", "", 0.0)] * 8)[:8]
        full = [i for i, it in enumerate(out) if (it[0] or it[1]) and it[1] != "-"]   # ("-": an empty slot)
        if full != seen[0]:
            seen[0] = full
            with open("/tmp/console-knobs", "w") as fh:
                fh.write(json.dumps(full))
        return out, active

    OWN = ("lfo", "mixer", "fx", "punch")                # the pages the viewer draws from what it is handed: Console draws nothing for them

    def blank(nat):
        nat.canvas.clear((0, 0, 0))

    def turned_over(draw, keep_order=True):
        def brick_draw(T, nat):
            if keep_order:
                sp.by_pad_rows = in_order
            real = sp.grid

            def grid(nat_, key, top, title, items, active, now, message=None, head=None, band_dy=0, under=None, plain=False):
                GRID.update(wide=getattr(nat, "WIDE", None), title=str(title or "").upper(), plain=under is None and not plain,
                            items=[[str(a).upper(), str(b).upper()] for a, b, _i in list(items)[:8]])
                if GRID["plain"] and GRID["wide"] in OWN:
                    return blank(nat)                    # (the viewer draws this page: nothing is drawn here to show for a moment)
                return real(nat_, key, top, title, items, active, now, message, head, band_dy, under, plain)

            sp.grid = grid
            try:
                draw(T, nat)
            finally:
                sp.by_pad_rows = rows
                sp.grid = real
        return brick_draw

    sp.draw = turned_over(sp.draw)
    sound = sp.draw

    def sound_or_envelope(T, nat):
        d = _machine_of(T)
        if envpage.up(T):
            if getattr(d, "id", "") == "sampler":
                envpage.draw(T, nat, sp)                 # (the Sampler's own page, with its boxes)
            else:
                blank(nat)                               # (the viewer draws the envelope)
        elif soundlist.up(T):
            blank(nat)                                   # (... and the sound list)
        else:
            sound(T, nat)

    sp.draw = sound_or_envelope
    fx.draw_lfo = turned_over(fx.draw_lfo)
    sp.draw_mixer = turned_over(sp.draw_mixer)       # the mixer, reverb, delay and song inserts: the same way
    fx.draw_fx = turned_over(fx.draw_fx)
    fx.draw_punch = turned_over(fx.draw_punch, keep_order=False)

    def presets_page(T, nat):
        blank(nat)                                       # (the viewer draws the presets)
    fx.draw_presets = presets_page
    _no_grow(sp)
    sp._brick = True


INST = "/tmp/console-inst"                           # what the face buttons are playing (viewer.py)
_inst = [None]


def instrument(T):
    e = T.engine
    mid = e.slots[e.slot] if e and e.slot is not None else None
    d = e.drums if mid else None
    voice, filled = 0, []
    lane = int(getattr(getattr(T, "seqp", None), "lane", 0) or 0) if d is not None else 0
    lanes = int(getattr(d, "lanes", 0) or 0)
    if d is not None and getattr(d, "id", "") == "sampler":      # the sampler's row of boxes: which drum, and which have a sample
        try:
            import sampler
            voice = int(getattr(T, "drum_voice", 0) or 0)
            filled = [bool(d.get_param(sampler.sample_param(v))) for v in range(sampler.LANES)]
        except Exception:                                # noqa: BLE001
            filled = []
    text = json.dumps({"id": mid, "synth": bool(mid and e.is_synth(mid)), "voice": voice, "lane": lane, "lanes": lanes, "filled": filled,
                       "count": len(getattr(d, "names", None) or []) or 16,
                       "sample": d is not None and (getattr(d, "id", "") == "sampler" or
                                                    getattr(d, "sample_param_index", None) is not None)})
    if text != _inst[0]:
        _inst[0] = text
        with open(INST + ".new", "w") as fh:
            fh.write(text)
        os.replace(INST + ".new", INST)


def _simian_labels(T):
    """SIMIAN's settings by their own names: with the drum's name in front they were cut off ("MID TOM PITC")."""
    d = T.engine.drums
    if getattr(d, "id", "") != "simian" or getattr(d, "_brick_labels", False):
        return
    for p in d.params:
        if p.get("voice") is not None:
            p["label"] = p["key"].split("_", 1)[1].replace("_", " ").upper()[:12]
    getattr(d, "m", d)._brick_labels = True


def run():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", PORT))
    sock.settimeout(0.05)
    T, hooked = None, False
    shown = {STATE: None, AUTO: None, ARP: None, nav.INPUTS: None, SONG: None, ENV: None, popups.NAME: None, popups.BROWSE: None, DECK: None, WAVE: None, SOUND: None, STRIP: None, PARAMS: None, PRESETS: None, MAKE: None}
    for path in shown:
        try:
            os.remove(path)                          # (left from the last run)
        except OSError:
            pass
    while True:
        sock.settimeout(0.02 if time.monotonic() - soundlist._edited[1] < 1.0 else 0.05)      # (a setting being changed: the new value is written sooner)
        try:
            data = sock.recv(2000)
        except socket.timeout:
            data = None
        try:
            _sound_page()
            if T is None:
                time.sleep(0.2)
                T = _transport()
                if T is not None:
                    envpage.hide(type(T))
                continue
            hooked = hooked or nav.install()
            if getattr(T, "presets", None) is not None:
                envpage.presets_aside(type(T.presets))
            nav.keep_notes(type(T.engine))
            nav.exports_on_top(type(T.engine))
            if not getattr(type(T.engine), "_brick_relink", False):
                nav.ask({"op": "relink"})                # (on Console's own thread: it changes the project)
            if "knobgate" in sys.modules:
                nav.one_press(sys.modules["knobgate"])
            _simian_labels(T)
            if not getattr(type(T.sbrowse), "_brick_songs", False):
                songs.install(T)                         # (a FLAC in MrSample's list opens the song screen)
            songs.DECK.tick()
            wavepage.install(T)
            popups.install_trash()
            instrument(T)
            T.engine.select_arms = not T.engine.arm_extra    # tracks armed: only those record; none: the picked one
            if data:
                command(T, json.loads(data))
                sock.setblocking(False)              # everything else already waiting, before writing it out once
                try:
                    for _ in range(100):
                        command(T, json.loads(sock.recv(2000)))
                except BlockingIOError:
                    pass
                finally:
                    sock.settimeout(0.05)
            rows = nav.inputs(T)
            shown[nav.INPUTS] = write(nav.INPUTS, None if rows is None else rows,
                                      shown[nav.INPUTS])
            shown[SONG] = write(SONG, song_state(T), shown[SONG])
            shown[AUTO] = write(AUTO, auto_state(T) if _auto_shown(T) else None, shown[AUTO])
            shown[popups.NAME] = write(popups.NAME, popups.name_state(nav._menu[0]), shown[popups.NAME])
            shown[popups.BROWSE] = write(popups.BROWSE, popups.browse_state(T), shown[popups.BROWSE])
            shown[DECK] = write(DECK, songs.DECK.state(), shown[DECK])
            shown[WAVE] = write(WAVE, wavepage.state(T), shown[WAVE])
            shown[ENV] = write(ENV, envpage.state(T), shown[ENV])
            shown[SOUND] = write(SOUND, soundlist.state(T), shown[SOUND])
            shown[STRIP] = write(STRIP, strip(T), shown[STRIP])
            shown[PARAMS] = write(PARAMS, params_state(T), shown[PARAMS])
            shown[PRESETS] = write(PRESETS, preset_state(T), shown[PRESETS])
            shown[MAKE] = write(MAKE, make_state(T), shown[MAKE])
            shown[ARP] = write(ARP, arp_state(T), shown[ARP])
            shown[STATE] = write(STATE, state(T) if _shown(T) else None, shown[STATE])
        except Exception as ex:                                  # noqa: BLE001 (a fault here mustn't stop Console)
            print("brick roll:", type(ex).__name__, ex, flush=True)
            time.sleep(0.5)
