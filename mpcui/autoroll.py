"""The automation page as a roll on the MPC Sample (as brick/rollview.py's Auto is on the Brick; replaces the old strip page).

A row for each automated setting of this pattern, then a + row that adds one. Across a row: its name, a - and a + (that row's length), then its
steps. A step with a point is a bar as high as its value; the steps between two points are a dimmer bar on the straight line between them
(automation plays that line, see autom.py). The box under the cursor has a white edge. At the bottom: the row's full name, and the value under the cursor.

Controls (stepentry.py's cc calls handle() before the old page sees them):
    the wheel               the cursor along the row (the - and + first, then the steps)
    Shift + the wheel       the cursor up / down the rows
    the fader               up: the cursor goes up the rows (down: nothing). Shift + fader: down only
    push the wheel          an empty step: a point goes down, on the line (nothing changes until you set it). A point: it comes off.
                            On the - / +: the row one step shorter / longer (with Shift: every row gets that row's new length).
                            On the + row: the list of settings
    K1                      the value of the point under the cursor (a pot: its position is the value)
    ERASE                   takes the point under the cursor off. On the - / +: pressed twice, the row goes
    the list                the wheel picks, Shift + wheel the drum, push adds it, BACK leaves
"""
import time

import autom

W, H = 320, 240
COLS, ROWS = 11, 8
X0, PITCH, CELL = 60, 23, 21
Y0, RPITCH = 22, 25
LESS, MORE = -2, -1
WHEEL, PUSH, BACK, ERASE = 14, 3, 51, 119
K1_ABS, K2_ABS, K3_ABS = 115, 116, 117
K_CLICKS = (71, 72, 73, 78)
FADER_ABS = 122
ZOOM_CC = 100
FADER_PER_ROW = 8

BLACK, WHITE = (0, 0, 0), (255, 255, 255)
YELLOW = (232, 185, 35)
EDGE, EDGE_BEAT, EDGE_PLAY = (70, 70, 70), (112, 112, 112), (205, 205, 205)
TAIL, DIM = (96, 96, 96), (120, 120, 120)

DISABLED = False                      # set by native.py if the page fails to draw: the old page is used from then on
_edited = {"t": 0.0, "what": None}    # one undo step for a run of K1 turns
_resized = [0.0, None]


class View:
    """Where the cursor is. Kept on T."""

    def __init__(self):
        self.row = 0                  # the settings' rows, then the + row
        self.col = 0                  # LESS, MORE or a step
        self.pick = None              # the list's cursor while it is up
        self.sure = None              # the row ERASE was pressed on once
        self.push_down = None
        self.fader = None
        self.fader_acc = 0.0


def view(T):
    v = T.__dict__.get("_autoroll")
    if v is None:
        v = T.__dict__["_autoroll"] = View()
    return v


def active(T):
    """The automation page is what is on screen (the same test native.py draws it by)."""
    if DISABLED:
        return False
    try:
        import fxpages
        if getattr(T, "arp_pop", 0) or getattr(T, "pads_pop", 0):
            return False
        menu = getattr(T, "_mpc_menu", None)
        return bool(fxpages.on_auto_page(T, menu) and T.engine.drums is not None)
    except Exception:                                           # noqa: BLE001
        return False


# ------------------------------------------------------------------ what is on screen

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


def state(T):
    """{rows: [{id, name, full, len, steps {i: [fraction, text]}, between {i: fraction}, at}], choices: [[id, words]], drum}."""
    e = T.engine
    seq, d = e.seq, e.drums
    synth = bool(T.synth_shown())
    owners, mine = _owners(d, synth)
    names = [] if synth else [str(x) for x in (getattr(d, "lane_names", None) or d.lane_short)]

    def full(p, drum=None):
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
                try:
                    _k, at = autom.position(seq, ln, e._heard_frame(), e.frames_per_beat())
                except Exception:                               # noqa: BLE001
                    at = None
                at = -1 if at is None else at
            steps = {i: [max(0.0, min(1.0, float(d.fraction(p, v)))), str(d.value_text(p, v))]
                     for i, v in ln.steps.items() if i < ln.length}
            line = autom.ramp({i: v for i, v in ln.steps.items() if i < ln.length}, ln.length)
            between = {i: max(0.0, min(1.0, float(d.fraction(p, int(round(v)))))) for i, v in enumerate(line)
                       if v is not None and i not in ln.steps}
            label = full(p)
            rows.append({"id": p, "name": str(d.label(p)).upper(), "full": label.upper(), "len": ln.length,
                         "steps": steps, "between": between, "at": at})
        drum = 0 if synth else max(0, min(len(mine) - 1, int(T.seqp.lane)))
        choices = [[p, full(p, drum).upper()] for p in mine[drum] if p not in lanes]
    return {"rows": rows, "choices": choices, "drum": "" if synth else (names[drum] if drum < len(names) else "").upper()}


def _fix(T, v, st):
    """The cursor on a row that exists (or the + row), and a column that exists in it."""
    rows = st["rows"]
    v.row = max(0, min(len(rows), v.row))
    if v.row < len(rows):
        n = rows[v.row]["len"]
        if v.col >= n:
            v.col = max(0, n - 1)
    return v.row


# ------------------------------------------------------------------ edits (as brick/roll.py's auto_command makes them)

def _snapshot(T, what, window=1.5):
    """One undo step for a run of the same change."""
    now = time.time()
    if now - _edited["t"] > window or _edited["what"] != what:
        T.engine.seq.snapshot()
    _edited["t"], _edited["what"] = now, what


def put_point(T, pid, step):
    """A point on the step: on the line between the points (nothing changes), else the step before it, else the setting as it is now."""
    e = T.engine
    seq, d = e.seq, e.drums
    seq.snapshot()
    with seq.lock:
        ln = autom.lanes(seq.pattern).get(pid)
        if ln is None or step >= ln.length:
            return
        line = autom.ramp({k: x for k, x in ln.steps.items() if k < ln.length}, ln.length)
        before = [k for k in ln.steps if k < step]
        if line[step] is not None:
            ln.steps[step] = int(round(line[step]))
        else:
            ln.steps[step] = ln.steps[max(before)] if before else int(d.get_param(pid))
    e.seq_changed()


def take_off(T, pid, step):
    e = T.engine
    e.seq.snapshot()
    with e.seq.lock:
        ln = autom.lanes(e.seq.pattern).get(pid)
        if ln is not None:
            ln.steps.pop(step, None)
    e.seq_changed()


def set_value(T, pid, step, f):
    e = T.engine
    _snapshot(T, (e.slot, e.seq.current, pid, step))
    T.auto.set_value(step, ("rec", pid), f)
    e.seq_changed()


def new_lane(T, pid):
    e = T.engine
    seq = e.seq
    synth = bool(T.synth_shown())
    seq.snapshot()
    with seq.lock:
        lanes = autom.lanes(seq.pattern)
        if pid not in lanes:
            src = seq.pattern if synth else seq.lane(T.seqp.lane)
            lanes[pid] = autom.Lane(max(16, src.length), src.rate)
    e.seq_changed()


def drop_lane(T, pid):
    e = T.engine
    e.seq.snapshot()
    with e.seq.lock:
        autom.lanes(e.seq.pattern).pop(pid, None)
    e.seq_changed()


def lane_len(T, pid, d, every):
    """The - / +: this row one step shorter / longer (every: all the rows get its new length). A run of them is one undo step."""
    e = T.engine
    seq = e.seq
    now, what = time.time(), (e.slot, seq.current)
    if now - _resized[0] > 1.5 or what != _resized[1]:
        seq.snapshot()
    _resized[0], _resized[1] = now, what
    with seq.lock:
        lanes = autom.lanes(seq.pattern)
        ln = lanes.get(pid)
        if ln is None:
            return
        ln.length = max(1, min(64, ln.length + d))
        if every:
            for x in lanes.values():
                x.length = ln.length
    e.seq_changed()


# ------------------------------------------------------------------ the controls

def _positions(n):
    return [LESS, MORE] + list(range(n))


def turn(T, v, shift, way, st=None):
    """The wheel by one notch (way: 1 right / down, -1 left / up)."""
    st = st or state(T)
    v.sure = None
    if v.pick is not None:                                      # the list: the wheel picks, Shift + wheel is the drum
        if shift and not T.synth_shown():
            lanes = T.engine.drums.lanes
            T.seqp.lane = (int(T.seqp.lane) + way) % lanes
            v.pick = 0
        else:
            v.pick = max(0, min(len(st["choices"]) - 1, v.pick + way))
        return
    _fix(T, v, st)
    if shift:
        v.row = max(0, min(len(st["rows"]), v.row + way))
        _fix(T, v, st)
        return
    if v.row >= len(st["rows"]):
        return
    pos = _positions(st["rows"][v.row]["len"])
    at = pos.index(v.col) if v.col in pos else 2
    v.col = pos[max(0, min(len(pos) - 1, at + way))]


def click(T, v, shift):
    """The wheel pushed (and not turned)."""
    st = state(T)
    v.sure = None
    if v.pick is not None:
        if 0 <= v.pick < len(st["choices"]):
            pid = st["choices"][v.pick][0]
            new_lane(T, pid)
            st = state(T)
            v.row = next((i for i, r in enumerate(st["rows"]) if r["id"] == pid), v.row)
            v.col = 0
        v.pick = None
        return
    _fix(T, v, st)
    if v.row >= len(st["rows"]):                                 # the + row: the list
        if st["choices"]:
            v.pick = 0
        return
    row = st["rows"][v.row]
    if v.col in (LESS, MORE):
        lane_len(T, row["id"], 1 if v.col == MORE else -1, shift)
    elif v.col in row["steps"]:
        take_off(T, row["id"], v.col)
    else:
        put_point(T, row["id"], v.col)


def erase(T, v):
    st = state(T)
    i = _fix(T, v, st)
    if v.pick is not None or i >= len(st["rows"]):
        return
    row = st["rows"][i]
    if v.col in (LESS, MORE):                                    # twice: the row goes
        if v.sure == row["id"]:
            v.sure = None
            drop_lane(T, row["id"])
        else:
            v.sure = row["id"]
    else:
        v.sure = None
        if v.col in row["steps"]:
            take_off(T, row["id"], v.col)


def pot(T, v, val):
    """K1: the value of the point under the cursor."""
    st = state(T)
    i = _fix(T, v, st)
    if v.pick is not None or i >= len(st["rows"]):
        return
    row = st["rows"][i]
    if v.col >= 0 and v.col in row["steps"]:
        set_value(T, row["id"], v.col, val / 127.0)


def fader(T, v, shift, val):
    """Up moves the cursor up the rows by as far as the fader moved (down: nothing); with Shift the other way round."""
    last, v.fader = v.fader, int(val)
    if last is None:
        return
    d = int(val) - last
    way = d if not shift else -d
    if way <= 0:
        v.fader_acc = 0.0
        return
    v.fader_acc += way
    n = int(v.fader_acc // FADER_PER_ROW)
    if n:
        v.fader_acc -= n * FADER_PER_ROW
        st = state(T)
        for _ in range(n):
            turn(T, v, True, 1 if shift else -1, st)


def handle(board, num, val):
    """Called by stepentry's cc, after the sequencer roll's. True when this page took the message."""
    T = board.T
    if num not in (WHEEL, PUSH, ERASE, BACK, K1_ABS, K2_ABS, K3_ABS, FADER_ABS, ZOOM_CC) + K_CLICKS or not active(T):
        return False
    v = view(T)
    if num == WHEEL:
        if val:
            step = val - 128 if val > 63 else val
            if step:
                turn(T, v, board.shift, 1 if step > 0 else -1)
                if v.push_down is not None:
                    v.push_down = -1.0                            # (turned while pushed: not a click)
        return True
    if num == PUSH:
        if val:
            v.push_down = time.monotonic()
        else:
            was, v.push_down = v.push_down, None
            if was is not None and was >= 0:
                click(T, v, board.shift)
        return True
    if num == ERASE:
        if board.shift:
            return False
        if val:
            erase(T, v)
        return True
    if num == BACK:
        if val and v.pick is not None:
            v.pick = None
            return True
        return False
    if num == FADER_ABS:
        fader(T, v, board.shift, val)
        return True
    if num == K1_ABS:
        pot(T, v, val)
        return True
    return True                                                   # (SEQ, the other pots and the pots' clicks: nothing here)


# ------------------------------------------------------------------ drawing

def _pill(c, x, y, plus, cursor, rh):
    c.rect(x, y, 12, rh, YELLOW)
    c.rect(x + 3, y + rh // 2 - 1, 6, 2, BLACK)
    if plus:
        n = min(8, rh - 2)
        c.rect(x + 5, y + (rh - n) // 2, 2, n, BLACK)
    if cursor:
        c.frame(x - 1, y - 1, 14, rh + 2, WHITE)
        c.frame(x, y, 12, rh, WHITE)


def draw(T, nat):
    """The page on the canvas. Raises if something is wrong (native.py then draws the old page)."""
    c = nat.canvas
    c.clear(BLACK)
    v = view(T)
    st = state(T)
    e = T.engine
    _fix(T, v, st)
    rows = st["rows"]
    pat = "P%d" % (e.seq.current + 1) + (">%d" % (e.seq.queued + 1) if e.seq.queued is not None else "")
    c.text_px(2, 15, pat, YELLOW, 8, 0)
    if v.pick is not None:
        _draw_list(T, c, v, st)
        return
    longest = max([r["len"] for r in rows] or [16])
    here_len = rows[v.row]["len"] if v.row < len(rows) else longest
    cur = max(0, v.col) if v.row < len(rows) else 0
    first = max(0, min(max(0, longest - COLS), cur - COLS // 2))
    count = len(rows) + 1                                         # (and the + row)
    top = max(0, min(max(0, count - ROWS), v.row - ROWS // 2))
    for k in range(COLS):
        s = first + k
        if s >= longest:
            break
        col = WHITE if (v.row < len(rows) and s == v.col) else (200, 200, 200) if s % 4 == 0 else DIM
        txt = str(s + 1)
        c.text_px(X0 + k * PITCH + CELL // 2 - len(txt) * 3, 15, txt, col, 8, 0)
    for k in range(min(ROWS, count - top)):
        n = top + k
        y = Y0 + k * RPITCH
        here = n == v.row
        if n >= len(rows):                                        # the + row
            c.rect(2, y, 52, CELL, YELLOW)
            c.rect(24, y + CELL // 2 - 1, 8, 2, BLACK)
            c.rect(27, y + CELL // 2 - 4, 2, 8, BLACK)
            if here:
                c.frame(1, y - 1, 54, CELL + 2, WHITE)
            continue
        row = rows[n]
        armed = v.sure == row["id"]
        c.text_px(2, y + CELL // 2 + 4, row["name"][:4], YELLOW if armed else WHITE if here else DIM, 8, 0)
        _pill(c, 30, y, False, here and v.col == LESS, CELL)
        _pill(c, 44, y, True, here and v.col == MORE, CELL)
        for kk in range(COLS):
            s = first + kk
            x = X0 + kk * PITCH
            if s >= row["len"]:
                break
            c.frame(x, y, CELL, CELL, EDGE_PLAY if row["at"] == s else EDGE_BEAT if s % 4 == 0 else EDGE)
            if s in row["steps"]:
                h = max(3, int((CELL - 2) * row["steps"][s][0]))
                c.rect(x + 1, y + CELL - 1 - h, CELL - 2, h, WHITE)
            elif s in row["between"]:
                h = max(2, int((CELL - 2) * row["between"][s]))
                c.rect(x + 1, y + CELL - 1 - h, CELL - 2, h, TAIL)
        if here and v.col >= 0 and first <= v.col < first + COLS:
            x = X0 + (v.col - first) * PITCH
            c.frame(x - 1, y - 1, CELL + 2, CELL + 2, WHITE)
            c.frame(x, y, CELL, CELL, BLACK if v.col in row["steps"] else WHITE)
    if v.row < len(rows):                                          # the row's full name, and the value under the cursor
        row = rows[v.row]
        words = row["full"]
        if v.col in row["steps"]:
            words += "   " + row["steps"][v.col][1].upper()
        c.text_px(2, 233, words[:50], WHITE, 8, 0)
    # where the window is, along the bottom
    c.rect(X0, 237, COLS * PITCH - 2, 2, (50, 50, 50))
    if longest > COLS:
        w = int((COLS * PITCH - 2) * COLS / float(longest))
        c.rect(X0 + int((COLS * PITCH - 2 - w) * first / float(longest - COLS)), 237, w, 2, WHITE)


def _draw_list(T, c, v, st):
    """The settings that can be added (for the drum picked)."""
    choices = st["choices"]
    if st["drum"]:
        words = "<  %s  >" % st["drum"]
        c.text_px(160 - len(words) * 5, 30, words, YELLOW, 16, -1)
    n = 8
    first = max(0, min(v.pick - n // 2, len(choices) - n))
    for k, (_p, words) in enumerate(choices[first:first + n]):
        y = 42 + k * 24
        here = first + k == v.pick
        c.rect(16, y, 288, 21, WHITE if here else (30, 30, 30))
        c.text_px(24, y + 16, words[:30], BLACK if here else WHITE, 16, -1)
