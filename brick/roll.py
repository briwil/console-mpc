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

import nav

STATE, PORT = "/tmp/console-seq.json", 17902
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
                on = {s: [int(ns[pitch].length), int(ns[pitch].vel), int(ns[pitch].chance), CHANCES[ns[pitch].chance]]
                      for s, ns in p.notes.items() if pitch in ns}
                rows.append({"name": notes.note_name(pitch), "id": pitch, "len": p.lane_length(pitch), "notes": on})
            home = seq.row_note(seq.low)
        else:
            d = e.drums
            names = getattr(d, "lane_names", None) or d.lane_short
            for i in range(d.lanes):
                ln = seq.lane(i)
                on = {s: [1, int(st.vel), int(st.chance), CHANCES[st.chance]]
                      for s, st in enumerate(ln.steps[:ln.length]) if st.on}
                rows.append({"name": str(names[i]) if i < len(names) else "L%d" % (i + 1), "id": i,
                             "len": ln.length, "notes": on})
            home = 0
        for r in rows:
            r["at"] = _playhead(e, seq, synth, r["id"])
    return {"kind": "synth" if synth else "drum", "slot": e.slot, "pattern": seq.current, "queued": seq.queued, "home": home, "rows": rows}


def song_state(T):
    """What the Brick's song page shows: a column per instrument, a line per row."""
    if nav.section(T) != "song":
        return None
    sg = T.song
    slots = sg.slots()
    rows = [{"pats": [-1 if r["pats"].get(s) is None else r["pats"][s] for s in slots], "repeat": r["repeat"]}
            for r in list(sg.rows)]
    return {"names": [sg.short(s) for s in slots], "rows": rows, "on": sg.on, "loop": sg.loop,
            "playing": sg.playing_row if T.playing else None}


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


def command(T, c):
    e = T.engine
    seq = e.seq
    synth = bool(T.synth_shown())
    if c["op"] in ("song", "input", "mode", "track", "arm"):    # done by Console's own thread, which plays the tape
        nav.ask(c)
        return
    if c["op"] in ("pattern", "copy"):
        change_pattern(T, int(c.get("d", 0)), c["op"] == "copy")
        return
    if c["op"] in ("preview", "drum"):                   # the sound page: hear it, or go to the next drum
        if synth:
            note = seq.row_note(seq.low + 4)
            e.note_on(note, 100)
            threading.Timer(0.3, e.note_off, (note,)).start()
        elif e.drums:
            if c["op"] == "drum":
                T.seqp.lane = (T.seqp.lane + int(c["d"])) % e.drums.lanes
                T.drum_voice = T.seqp.voice()
            e.audition(T.seqp.lane, 100)
        return
    if c.get("kind") != ("synth" if synth else "drum"):
        return
    rid, op = int(c["id"]), c["op"]
    if op == "move":
        move(T, synth, c)
        return
    undo = c.get("undo", True)                   # (one undo step for a whole hold, not one per press)
    if op == "len":                              # a run of + / - presses is one undo step too: copying the pattern
        now, what = time.time(), (synth, e.slot, seq.current)      # for each one left the Brick seconds behind
        undo = now - _resized[0] > 1.5 or what != _resized[1]
        _resized[0], _resized[1] = now, what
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
    elif op in ("length", "vel", "chance"):                  # one note, set to the value the viewer shows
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
            else:
                n.chance = max(0, min(len(sequencer.CHANCES) - 1, value))
                sequencer.tidy_chance(n.chance, n.comp)
    elif op == "len":
        most = 64
        if synth:
            p = seq.pattern
            n = max(1, min(most, p.lane_length(rid) + int(c["d"])))
            if c.get("all"):                                 # every row to this row's new length
                with seq.lock:
                    p.length, p.lane_len = n, {}
            else:
                seq.change_lane_length(rid, int(c["d"]))
        else:
            n = max(1, min(most, seq.lane(rid).length + int(c["d"])))
            for i in (range(e.drums.lanes) if c.get("all") else [rid]):
                seq.change_lane(i, "length", n - seq.lane(i).length)
    else:
        return
    e.seq_changed()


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

    def turned_over(draw):
        def brick_draw(T, nat):
            sp.by_pad_rows = in_order
            try:
                draw(T, nat)
            finally:
                sp.by_pad_rows = rows
        return brick_draw

    sp.draw = turned_over(sp.draw)
    fx.draw_lfo = turned_over(fx.draw_lfo)
    sp.draw_mixer = turned_over(sp.draw_mixer)       # the mixer, reverb, delay and song inserts: the same way
    fx.draw_fx = turned_over(fx.draw_fx)
    sp._brick = True


INST = "/tmp/console-inst"                           # what the face buttons are playing (viewer.py)
_inst = [None]


def instrument(T):
    e = T.engine
    mid = e.slots[e.slot] if e and e.slot is not None else None
    d = e.drums if mid else None
    text = json.dumps({"id": mid, "synth": bool(mid and e.is_synth(mid)),
                       "count": len(getattr(d, "names", None) or []) or 16,
                       "sample": d is not None and (getattr(d, "id", "") == "sampler" or
                                                    getattr(d, "sample_param_index", None) is not None)})
    if text != _inst[0]:
        _inst[0] = text
        with open(INST + ".new", "w") as fh:
            fh.write(text)
        os.replace(INST + ".new", INST)


def run():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", PORT))
    sock.settimeout(0.05)
    T, hooked = None, False
    shown = {STATE: None, nav.INPUTS: None, SONG: None}
    for path in shown:
        try:
            os.remove(path)                          # (left from the last run)
        except OSError:
            pass
    while True:
        try:
            data = sock.recv(2000)
        except socket.timeout:
            data = None
        try:
            _sound_page()
            if T is None:
                time.sleep(0.2)
                T = _transport()
                continue
            hooked = hooked or nav.install()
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
            shown[STATE] = write(STATE, state(T) if _shown(T) else None, shown[STATE])
        except Exception as ex:                                  # noqa: BLE001 (a fault here mustn't stop Console)
            print("brick roll:", type(ex).__name__, ex, flush=True)
            time.sleep(0.5)
