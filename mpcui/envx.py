"""An ENVELOPE page for the instruments (and the Sampler's drums) on the MPC Sample, as on the Brick (brick/envpage.py finds the settings):
the instrument's own attack, decay, sustain and release on one page of their own, last in its sound pages, drawn as a shape above the four
knobs (knobs 1-4 = ATTACK, DECAY, SUSTAIN, RELEASE, the ones the instrument has). They are the instrument's own settings (per note, saved as
ever), so an instrument without them has no page, and they leave its other sound pages. Filter and pitch envelopes stay where they are.
CATCH and SCULPT draw their own pages and keep theirs. Console's own files are not changed: install() patches Transport.drum_pages."""
import os
import sys

try:
    import envpage                             # packed next to this file
except ImportError:                            # run from the repository
    sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "brick"))
    import envpage

NAME = "ENVELOPE"
WORDS = {"A": "ATTACK", "D": "DECAY", "S": "SUSTAIN", "R": "RELEASE"}


def own_page(d):
    """CATCH and SCULPT lay out their pages themselves."""
    return hasattr(d, "pad_view") or (hasattr(d, "mods") and hasattr(d, "wave"))


def rows(d, voice, pages):
    """[(letter, what the instrument calls it, setting)] A D S R in that order (envpage.items, on a given list of pages)."""
    class T:                                   # (envpage.items looks at the drum machine and its voice)
        pass
    t = T()
    t.engine = type("E", (), {"drums": d})()
    t.drum_voice = voice
    return envpage.items(t, pages)


def install(cls):
    """Before Console starts: the ENVELOPE page last, and its settings off the others."""
    if getattr(cls, "_mpc_env", False):
        return
    drum_pages = cls.drum_pages

    def with_envelope(self):
        pages = drum_pages(self)
        try:
            d = self.engine.drums
            if d is None or own_page(d) or any(name == NAME for name, _p in pages):
                return pages
            found = rows(d, min(self.drum_voice, d.voices - 1), pages)
            if not found:
                return pages
            gone = {p for _l, _n, p in found}
            out = []
            for name, params in pages:
                left = [p for p in params if p not in gone]
                if left or not params:                  # (PRESETS has no settings to begin with)
                    out.append((name, left))
            out.append((NAME, [p for _l, _n, p in found]))
            return out
        except Exception:                               # noqa: BLE001 (never in the way of the sound pages)
            import traceback
            print("envelope page:", traceback.format_exc(), flush=True)
            return pages

    cls.drum_pages, cls._mpc_env = with_envelope, True


def _stroke(px, points, colour):
    """A line through the points, three pixels thick."""
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        n = int(max(abs(x1 - x0), abs(y1 - y0))) + 1
        for k in range(n + 1):
            x, y = int(round(x0 + (x1 - x0) * k / n)), int(round(y0 + (y1 - y0) * k / n))
            px[max(0, y - 1):y + 2, max(0, x - 1):x + 2] = colour


def shape(d, voice, params):
    """A drawing function for the envelope's shape (behind the settings), for the page's settings."""
    found = {}
    for p in params:
        letter = next((k for k, rx in envpage.NAMES if rx.match(str(d.label(p)).strip().upper())), None)
        if letter and letter not in found:
            found[letter] = p

    def first(letter):
        p = found.get(letter)
        return None if p is None else max(0.0, min(1.0, float(d.fraction(p))))

    a, dec, s, r = (first(k) for k in "ADSR")
    level = s if s is not None else 0.0 if dec is not None else 1.0
    peak = 1.0 if dec is not None or a is not None else level
    x0, floor, high = 10, 182, 74
    x1 = x0 + 3 + 70 * (a or 0.0)
    x2 = x1 + (3 + 70 * dec if dec is not None else 0)
    x3 = x2 + (45 if level > 0 else 0)
    x4 = x3 + 3 + 65 * (r or 0.0)
    points = [(x, floor - v * high) for x, v in ((x0, 0), (x1, peak), (x2, level), (x3, level), (x4, 0))]

    def under(c):
        import colour
        _stroke(c.px, points + [(280, floor)], colour.GREENS[4])
    return under


def labels(d, params, items):
    """The same words on every instrument (a hi-hat's DECAY CLSD / OPEN keep theirs)."""
    out = []
    for p, it in zip(params, items):
        label = str(it[0]).upper()
        letter = next((k for k, rx in envpage.NAMES if rx.match(label.strip())), None)
        out.append((it[0] if (not letter or label.startswith(("DECAY C", "DECAY O"))) else WORDS[letter],) + tuple(it[1:]))
    return out
