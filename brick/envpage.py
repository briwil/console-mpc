"""The Brick's ENVELOPE page (runs inside Console, see roll.py): an instrument's own attack / decay / sustain / release,
always in the same place and drawn as a shape. It stands before the sequencer, and those settings leave the other sound
pages. They are the instrument's own settings (per note, saved as ever), so instruments without one have no page, and
automation still sees them. Console's own files are not changed."""
import re
import time

# What the instruments call their (volume) envelope: A, D, S, R. Filter and pitch envelopes stay where they are.
NAMES = (
    ("A", re.compile(r"^(ATTACK|AMP ATTACK|AMP ENV ATTA.*|AATK|ATT|E2 ATK|E1 ATK)$")),
    ("D", re.compile(r"^(DECAY|AMP DECAY|AMP ENV DECA.*|ADECAY|DEC|E2 DCY|E1 DEC|VCA DECAY|DECAY / RELE.*"
                     r"|DECAY CLSD|DECAY OPEN|(?!P\.|TONE |REV |ALL |PITCH |FILTER |F )[A-Z ]+ (DECA|DECAY))$")),
    ("S", re.compile(r"^(SUSTAIN|AMP SUSTAIN|AMP ENV SUST.*|ASUS|E2 SUS)$")),
    ("R", re.compile(r"^(RELEASE|AMP RELEASE|AMP ENV RELE.*|AREL|E2 REL|AMP REL)$")),
)
_on = [None]                                   # (slot, instrument) whose envelope page is up
_edited = [None, 0.0]                          # the setting last changed, and when (it grows, as on the other pages)


def _machine(T):
    e = T.engine
    return (e.drums, min(T.drum_voice, e.drums.voices - 1)) if e and e.drums else (None, 0)


def items(T, pages=None):
    """[(letter, what the instrument calls it, setting)] for the instrument (the drum picked), A D S R in that order."""
    d, voice = _machine(T)
    if d is None:
        return []
    found = {}
    # (two instruments call their envelopes by number: MS-20's EG2 is the loud one, FORGE's E1)
    skip = {"aphex": ("E1 ",), "forge": ("E2 ",)}.get(getattr(d, "id", ""), ())
    for _name, params in (pages or d.pages(voice)):
        for p in params:
            if p is None:
                continue
            label = str(d.label(p)).strip().upper()
            letter = next((k for k, rx in NAMES if rx.match(label)), None)
            if letter and not label.startswith(skip) and label not in (x[1] for x in found.values()):
                found[(letter, label)] = (letter, label, p)
    return [v for k in "ADSR" for v in found.values() if v[0] == k]


def key(T):
    e = T.engine
    return (e.slot, e.slots[e.slot]) if e and e.slot is not None else None


def up(T):
    return bool(_on[0] is not None and _on[0] == key(T) and T.drum_page and not T.seq_page and not T.fx_page
                and T.mlfo.tab is None)


def show(T, on):
    _on[0] = key(T) if on else None


def state(T):
    """For viewer.py: the settings, so that its d-pad can pick one and change it."""
    if not up(T):
        return None
    d, voice = _machine(T)
    rows = items(T)
    letters = {"A": "ATTACK", "D": "DECAY", "S": "SUSTAIN", "R": "RELEASE"}
    out = []
    for letter, name, p in rows:                                  # (the same words on every instrument)
        label = name if name.startswith(("DECAY C", "DECAY O")) else letters[letter]
        try:
            fr = max(0.0, min(1.0, float(d.fraction(p))))
        except Exception:                                         # noqa: BLE001
            fr = 0.0
        out.append([letter, label, str(d.value_text(p)).upper(), round(fr, 4)])
    names = getattr(d, "names", None) or []
    title = (names[voice] if voice < len(names) else "") or str(getattr(d, "title", ""))
    if T.engine.is_synth(key(T)[1]):
        title = str(getattr(d, "title", "") or title)
    return {"params": [p for _l, _n, p in rows], "title": title.upper(), "items": out}


def _stroke(px, points, colour):
    """A line through the points, three pixels thick."""
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        n = int(max(abs(x1 - x0), abs(y1 - y0))) + 1
        for k in range(n + 1):
            x, y = int(round(x0 + (x1 - x0) * k / n)), int(round(y0 + (y1 - y0) * k / n))
            px[y - 1:y + 2, x - 1:x + 2] = colour


def _shape(d, rows):
    """A drawing function for the envelope's shape, in the sound page's black space."""
    def first(letter):
        return next((max(0.0, min(1.0, float(d.fraction(p)))) for l, _n, p in rows if l == letter), None)

    a, dec, s, r = (first(k) for k in "ADSR")
    level = s if s is not None else 0.0 if dec is not None else 1.0
    peak = 1.0 if dec is not None or a is not None else level
    x0, floor, high = 10, 180, 76
    if getattr(d, "id", "") == "sampler":
        high = 34                               # (the Sampler's boxes take the room above)
    x1 = x0 + 3 + 70 * (a or 0.0)
    x2 = x1 + (3 + 70 * dec if dec is not None else 0)
    x3 = x2 + (45 if level > 0 else 0)
    x4 = x3 + 3 + 65 * (r or 0.0)
    points = [(x, floor - v * high) for x, v in ((x0, 0), (x1, peak), (x2, level), (x3, level), (x4, 0))]

    def under(c):
        import colour
        _stroke(c.px, points + [(280, floor)], colour.GREENS[4])
    return under


def draw(T, nat, sp):
    """The page itself, made by the sound page's own drawing (sp: soundpage), so it looks like its neighbours."""
    d, voice = _machine(T)
    names = getattr(d, "names", None) or []
    title = (names[voice] if voice < len(names) else "") or str(getattr(d, "title", ""))
    if T.engine.is_synth(key(T)[1]):
        title = str(getattr(d, "title", "") or title)
    rows = items(T)
    now = nat.time.monotonic()
    nat._pad_n = len(rows)
    four = [(n, d.value_text(p), 1.0) for _l, n, p in rows]
    # in the bottom row, which leaves the shape its room
    places = [("", "", 0.0)] * 4 + four + [("", "", 0.0)] * (4 - len(four))
    active = None
    if _edited[0] is not None and nat.recent(_edited[1], now):
        active = next((4 + i for i, (_l, _n, p) in enumerate(rows) if p == _edited[0]), None)
    letters = {"A": "ATTACK", "D": "DECAY", "S": "SUSTAIN", "R": "RELEASE"}
    for i, (letter, name, p) in enumerate(rows):            # the same words on every instrument
        if not name.startswith("DECAY C") and not name.startswith("DECAY O"):
            places[4 + i] = (letters[letter], d.value_text(p), 1.0)
    sp.grid(nat, ("env", id(d), voice, len(rows)), "ENVELOPE", title.upper(), places, active, now,
            under=_shape(d, rows))


def presets_aside(cls):
    """Console's preset list mustn't take the screen while the envelope page is up."""
    on_page = cls.on_page
    if getattr(cls, "_brick_env", False):
        return
    cls.on_page = lambda self: not up(self.T) and on_page(self)
    cls._brick_env = True


def turn(T, param, way):
    """Up / down on the page: one click of that setting, as a knob would."""
    if not up(T) or param not in [p for _l, _n, p in items(T)]:
        return
    T.engine.change_drum(param, way)
    _edited[:] = param, time.monotonic()
    record = getattr(T, "knob_recorded", None)        # (recording into the pattern: a lock)
    if record:
        record(param)


def hide(cls):
    """Takes the envelope settings off the instrument's other sound pages."""
    if getattr(cls, "_brick_env", False):
        return
    drum_pages = cls.drum_pages

    def without(self):
        pages = drum_pages(self)
        gone = {p for _l, _n, p in items(self)}
        if not gone:
            return pages
        out = []
        for name, params in pages:
            left = [p for p in params if p not in gone]
            if left or not params:                   # (PRESETS has no settings to begin with)
                out.append((name, left))
        return out or pages

    cls.drum_pages, cls._brick_env = without, True
