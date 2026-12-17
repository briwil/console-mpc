"""The Brick's ENVELOPE page (runs inside Console, see roll.py): an instrument's own attack / decay / sustain / release,
always in the same place and drawn as a shape. It stands before the sequencer, and those settings leave the other sound
pages. They are the instrument's own settings (per note, saved as ever), so instruments without one have no page, and
automation still sees them. Console's own files are not changed."""
import re

# What the instruments call their (volume) envelope: A, D, S, R. Filter and pitch envelopes stay where they are.
NAMES = (
    ("A", re.compile(r"^(ATTACK|AMP ATTACK|AMP ENV ATTA.*|AATK|ATT|E2 ATK|E1 ATK)$")),
    ("D", re.compile(r"^(DECAY|AMP DECAY|AMP ENV DECA.*|ADECAY|DEC|E2 DCY|E1 DEC|VCA DECAY|DECAY / RELE.*"
                     r"|DECAY CLSD|DECAY OPEN|(?!P\.|TONE |REV |ALL |PITCH |FILTER |F )[A-Z ]+ (DECA|DECAY))$")),
    ("S", re.compile(r"^(SUSTAIN|AMP SUSTAIN|AMP ENV SUST.*|ASUS|E2 SUS)$")),
    ("R", re.compile(r"^(RELEASE|AMP RELEASE|AMP ENV RELE.*|AREL|E2 REL|AMP REL)$")),
)
_on = [None]                                   # (slot, instrument) whose envelope page is up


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
    if not up(T):
        return None
    d, voice = _machine(T)
    names = getattr(d, "names", None)
    drum = names[voice] if names and not T.engine.is_synth(key(T)[1]) else ""
    return {"drum": str(drum), "key": list(key(T)),
            "rows": [{"l": l, "name": n, "param": p, "value": str(d.value_text(p)),
                      "at": round(max(0.0, min(1.0, float(d.fraction(p)))), 3)} for l, n, p in items(T)]}


def turn(T, param, way):
    """Up / down on the page: one click of that setting, as a knob would."""
    if not up(T) or param not in [p for _l, _n, p in items(T)]:
        return
    T.engine.change_drum(param, way)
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
