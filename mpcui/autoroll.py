"""The automation page on the MPC Sample (as brick/rollview.py's Auto is on the Brick; replaces the old strip page).

One setting at a time as a tall graph: the steps across the bottom, the value up the side. A step with a point is a white dot; the dots are
joined by a line, and the steps between two points are on that line (automation plays it, see autom.py). An orange crosshair shows where the
cursor is: its column is the step and its row the height. A step is a line of the grid. Left of step 1: the - and + (its own length) and the name box.

Controls (stepentry.py's cc calls handle() before the old page sees them):
    the wheel               the cursor along the steps. Left of step 1: the - and + (the setting's own length), then the name box
    K1                      a pot: its position is the value of the point under the cursor, or the crosshair's height where there is none
    push the wheel          a step with no point: a point goes down at the crosshair's height. A point: it comes off.
                            On the - / +: the setting one step shorter / longer (with Shift: every setting gets that length).
                            On the name box: the list of every setting (picking one shows its graph, and makes it if it was new)
    ERASE                   a point: it comes off. Anywhere else, twice: the setting goes
    the list                the wheel picks, Shift + wheel the drum, push picks, BACK leaves
"""
import time

import autom

W, H = 320, 240
COLS, ROWS = 11, 8
X0, PITCH, CELL = 60, 23, 21
Y0, RPITCH = 22, 25
BOX, LESS, MORE = -3, -2, -1          # the cursor on the name box, or the - or +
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
        self.sure = None              # the setting ERASE was pressed on once
        self.level = 0.5              # the crosshair's height (0 low .. 1 high) where there is no point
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
    """{rows: [{id, name, full, len, steps {i: [fraction, text]}, between {i: fraction}, at}], choices: [[id, words, has]], drum}."""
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
            curve = [[x, max(0.0, min(1.0, float(d.fraction(p, int(round(y))))))]
                     for x, y in autom.samples({i: v for i, v in ln.steps.items() if i < ln.length}, ln.length)]
            label = full(p)
            rows.append({"id": p, "name": str(d.label(p)).upper(), "full": label.upper(), "len": ln.length,
                         "steps": steps, "between": between, "curve": curve, "at": at})
        drum = 0 if synth else max(0, min(len(mine) - 1, int(T.seqp.lane)))
        choices = [[p, full(p, drum).upper(), p in lanes] for p in mine[drum]]       # (every setting of the drum; has: it is automated already)
    return {"rows": rows, "choices": choices, "drum": "" if synth else (names[drum] if drum < len(names) else "").upper()}


def _fix(T, v, st):
    """The cursor on a setting that exists, and a column that exists in it."""
    rows = st["rows"]
    v.row = max(0, min(max(0, len(rows) - 1), v.row))
    if not rows:
        v.col = BOX
    elif v.col >= rows[v.row]["len"]:
        v.col = max(0, rows[v.row]["len"] - 1)
    return v.row


# ------------------------------------------------------------------ edits (as brick/roll.py's auto_command makes them)

def _snapshot(T, what, window=1.5):
    """One undo step for a run of the same change."""
    now = time.time()
    if now - _edited["t"] > window or _edited["what"] != what:
        T.engine.seq.snapshot()
    _edited["t"], _edited["what"] = now, what


def put_point(T, pid, step, level=None):
    """A point on the step at the crosshair's height (level 0..1); with no level: on the line between the points, else the step before
    it, else the setting as it is now."""
    e = T.engine
    seq, d = e.seq, e.drums
    seq.snapshot()
    with seq.lock:
        ln = autom.lanes(seq.pattern).get(pid)
        if ln is None or step >= ln.length:
            return
        if level is not None:
            top = max(1, int(d.stepped(pid, 0, 100000)))
            ln.steps[step] = max(0, min(top, int(round(float(level) * top))))
        else:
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
    return [BOX, LESS, MORE] + list(range(n))


def _sync(v, st):
    """The crosshair goes to a point's height, or to the line where the step is on it."""
    if v.row < len(st["rows"]) and v.col >= 0:
        r = st["rows"][v.row]
        if v.col in r["steps"]:
            v.level = r["steps"][v.col][0]
        elif v.col in r["between"]:
            v.level = r["between"][v.col]


def turn(T, v, shift, way, st=None):
    """The wheel by one notch (way: 1 right, -1 left)."""
    st = st or state(T)
    v.sure = None
    if v.pick is not None:                                      # the list: the wheel picks, Shift + wheel is the drum
        if shift and not T.synth_shown():
            T.seqp.lane = (int(T.seqp.lane) + way) % T.engine.drums.lanes
            v.pick = 0
        else:
            v.pick = max(0, min(len(st["choices"]) - 1, v.pick + way))
        return
    _fix(T, v, st)
    if not st["rows"]:
        return
    pos = _positions(st["rows"][v.row]["len"])
    at = pos.index(v.col) if v.col in pos else 3
    v.col = pos[max(0, min(len(pos) - 1, at + way))]
    _sync(v, st)


def click(T, v, shift):
    """The wheel pushed (and not turned)."""
    st = state(T)
    v.sure = None
    if v.pick is not None:                                       # the list: that setting's graph (made if it is new)
        if 0 <= v.pick < len(st["choices"]):
            pid = st["choices"][v.pick][0]
            new_lane(T, pid)
            st = state(T)
            v.row = next((i for i, r in enumerate(st["rows"]) if r["id"] == pid), v.row)
            v.col = 0
            _sync(v, st)
        v.pick = None
        return
    _fix(T, v, st)
    rows = st["rows"]
    if not rows or v.col == BOX:                                 # the name box: the list, on the setting shown
        here = rows[v.row]["id"] if rows else None
        v.pick = next((i for i, ch in enumerate(st["choices"]) if ch[0] == here), 0)
        return
    row = rows[v.row]
    if v.col in (LESS, MORE):
        lane_len(T, row["id"], 1 if v.col == MORE else -1, shift)
    elif v.col in row["steps"]:
        take_off(T, row["id"], v.col)
    else:
        put_point(T, row["id"], v.col, v.level)


def erase(T, v):
    st = state(T)
    i = _fix(T, v, st)
    if v.pick is not None or not st["rows"]:
        return
    row = st["rows"][i]
    if v.col in row["steps"]:                                    # a point: off
        v.sure = None
        take_off(T, row["id"], v.col)
    elif v.sure == row["id"]:                                    # anywhere else, twice: the setting goes
        v.sure = None
        drop_lane(T, row["id"])
    else:
        v.sure = row["id"]


def pot(T, v, val):
    """K1: the value of the point under the cursor, or the crosshair's height where there is none."""
    st = state(T)
    i = _fix(T, v, st)
    if v.pick is not None or not st["rows"]:
        return
    row = st["rows"][i]
    level = round(max(0.0, min(1.0, val / 127.0)) * 32) / 32.0       # (32 heights: K1 goes from one to the next, so the circle is always on a line)
    if v.col >= 0 and v.col in row["steps"]:
        set_value(T, row["id"], v.col, level)
    v.level = level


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
    if num == K1_ABS:
        pot(T, v, val)
        return True
    return True                                                   # (SEQ, the fader, the other pots and the pots' clicks: nothing here)


# ------------------------------------------------------------------ drawing

GX0, GY0, GW, GH = 8, 50, 304, 148
SHOWN = 16
ORANGE = (240, 150, 30)


def _dot(c, x, y, r, col):
    for dy in range(-r, r + 1):
        w = int((r * r - dy * dy) ** 0.5)
        c.rect(x - w, y + dy, 2 * w + 1, 1, col)


def _line(c, x0, y0, x1, y1, col):
    n = max(abs(x1 - x0), abs(y1 - y0), 1)
    for k in range(n + 1):
        c.rect(int(round(x0 + (x1 - x0) * k / n)) - 1, int(round(y0 + (y1 - y0) * k / n)) - 1, 2, 2, col)


def _pill(c, x, y, plus, cursor, rh):
    c.rect(x, y, 14, rh, YELLOW)
    c.rect(x + 3, y + rh // 2 - 1, 8, 2, BLACK)
    if plus:
        c.rect(x + 6, y + rh // 2 - 4, 2, 8, BLACK)
    if cursor:
        c.frame(x - 1, y - 1, 16, rh + 2, WHITE)


def draw(T, nat):
    """The page on the canvas. Raises if something is wrong (native.py then leaves the screen blank)."""
    c = nat.canvas
    c.clear(BLACK)
    v = view(T)
    st = state(T)
    e = T.engine
    _fix(T, v, st)
    rows = st["rows"]
    pat = "P%d" % (e.seq.current + 1) + (">%d" % (e.seq.queued + 1) if e.seq.queued is not None else "")
    c.text_px(8, 14, pat, YELLOW, 8, 0)
    if v.pick is not None:
        _draw_list(T, c, v, st)
        return
    row = rows[v.row] if rows else None
    armed = bool(row) and v.sure == row["id"]
    label = row["full"][:22] if row else ""
    bw = max(70, len(label) * 9 + 12)
    if v.col == BOX:                                               # the cursor is on the box: filled
        c.rect(8, 20, bw, 20, YELLOW if armed else WHITE)
        c.text_px(14, 35, label, BLACK, 16, -1)
    else:
        c.frame(8, 20, bw, 20, YELLOW if armed else WHITE)
        c.text_px(14, 35, label, YELLOW if armed else WHITE, 16, -1)
    if row:
        _pill(c, 8 + bw + 8, 20, False, v.col == LESS, 20)
        _pill(c, 8 + bw + 26, 20, True, v.col == MORE, 20)
    step = v.col if v.col >= 0 else None
    if row and step is not None and step in row["steps"]:
        words = row["steps"][step][1].upper()[:8]
        c.text_px(312 - len(words) * 9, 35, words, WHITE, 16, -1)
    n = row["len"] if row else SHOWN
    cols = min(SHOWN, n)
    off = 0 if n <= cols else max(0, min((step if step is not None else 0) - cols // 2, n - cols))
    pitch = GW / float(max(1, cols - 1))                           # (a step is a line of the grid: the first on the left edge, the last on the right)
    for i in range(cols):                                          # the grid
        c.rect(GX0 + int(round(i * pitch)), GY0, 1, GH, (60, 60, 60))
    pad = 6

    def level_y(f):
        return GY0 + GH - pad - int(round(f * (GH - 2 * pad)))

    for k in range(33):                                            # the heights: a line for each of the 32 (and the bottom), brighter every 4th
        c.rect(GX0, level_y(k / 32.0), GW, 1, (60, 60, 60) if k % 4 == 0 else (28, 28, 28))

    def centre(i):
        return GX0 + int(round(i * pitch))

    line, dots = [], []
    for i in range(cols if row else 0):
        s_ = off + i
        if s_ in row["steps"]:
            line.append((centre(i), level_y(row["steps"][s_][0])))
            dots.append(line[-1])
        elif s_ in row["between"]:
            line.append((centre(i), level_y(row["between"][s_])))
        else:
            line.append(None)
    shown = [(GX0 + (x - off) * pitch, level_y(f)) for x, f in row.get("curve", ()) if off <= x <= off + cols - 1] if row else []
    for a_, b_ in zip(shown, shown[1:]):                           # the curve (smooth: a short line every quarter step)
        _line(c, int(round(a_[0])), a_[1], int(round(b_[0])), b_[1], WHITE)
    for d_ in dots:
        _dot(c, d_[0], d_[1], 3, WHITE)
    c.frame(GX0 - 1, GY0 - 1, GW + 2, GH + 2, WHITE)
    if step is not None and off <= step < off + cols:               # the crosshair
        cx, cy = centre(step - off), level_y(v.level)
        c.rect(cx, GY0, 1, GH, ORANGE)
        c.rect(GX0, cy, GW, 1, ORANGE)
        _dot(c, cx, cy, 4, ORANGE)
    for i in range(cols):                                          # the step numbers
        lab = str(off + i + 1)
        here = step is not None and off + i == step
        c.text_px(centre(i) - len(lab) * 3, 211, lab, ORANGE if here else WHITE if (off + i) % 4 == 0 else DIM, 8, 0)
    c.text_px(8, 223, "WHEEL: STEP   K1: HEIGHT   PUSH: POINT ON / OFF", WHITE, 8, 0)
    c.text_px(8, 233, "LEFT OF STEP 1: - / + AND NAME   ERASE TWICE: REMOVE", DIM, 8, 0)


def _draw_list(T, c, v, st):
    """The settings that can be added (for the drum picked)."""
    choices = st["choices"]
    if st["drum"]:
        words = "<  %s  >" % st["drum"]
        c.text_px(160 - len(words) * 5, 30, words, YELLOW, 16, -1)
    n = 8
    first = max(0, min(v.pick - n // 2, len(choices) - n))
    for k, (_p, words, has) in enumerate(choices[first:first + n]):
        y = 42 + k * 24
        here = first + k == v.pick
        c.rect(16, y, 288, 21, WHITE if here else (30, 30, 30))
        c.text_px(24, y + 16, words[:30], BLACK if here else WHITE if has else DIM, 16, -1)
