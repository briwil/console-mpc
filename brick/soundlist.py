"""The Brick's sound pages as one list (runs inside Console, see roll.py; viewer.py draws it). All of an instrument's
settings sit on one page, small, in groups (Console's own pages are the groups), and the picked one is drawn big.
The Brick's d-pad picks one and changes it. Instruments with pictures on their pages (the Sampler, CATCH, SCULPT ...) keep
Console's own pages. Console's own files are not changed."""
import time

import envpage

SPECIAL = ("wave_path", "pad_view", "mods", "wave", "rec_pad")      # (the instruments with a waveform or a take on their pages)
_edited = [None, 0.0]


def _machine(T):
    e = T.engine
    return (e.drums, min(T.drum_voice, e.drums.voices - 1)) if e and e.drums else (None, 0)


def first_tab(pages):
    """The sound pages start after a synth's preset list."""
    return 1 if len(pages) > 1 and str(pages[0][0]).upper() == "PRESETS" else 0


def applies(T):
    """True when this instrument's sound pages are shown as the list."""
    d, _voice = _machine(T)
    if d is None or any(hasattr(d, a) for a in SPECIAL) or getattr(d, "sample_param_index", None) is not None:
        return False
    try:
        pages = T.drum_pages()
    except Exception:                                      # noqa: BLE001
        return False
    if any(str(name).upper() in ("ENVELOPE", "TRIM") for name, _p in pages):
        return False
    return any(params for _n, params in pages[first_tab(pages):])


def up(T):
    return bool(T.drum_page and not T.seq_page and not T.fx_page and T.mlfo.tab is None and not envpage.up(T)
                and applies(T) and T.drum_tab >= first_tab(T.drum_pages()))


def title(T):
    d, voice = _machine(T)
    names = getattr(d, "names", None) or []
    vname = (names[voice] if voice < len(names) else "") or str(getattr(d, "title", ""))
    if vname == "EMPTY":
        vname = "EMPTY - PAD %d" % (voice + 1)
    return vname.upper()


_names = {"key": None, "groups": None}                  # the groups and their settings' names (they stay as they are while the page is up)


def state(T):
    """For viewer.py: {title, groups: [{name, items: [[setting, name, value]]}]}, or None when the page is not up."""
    if not up(T):
        return None
    d, _voice = _machine(T)
    pages = T.drum_pages()
    key = (id(d), tuple((str(n), tuple(p)) for n, p in pages))
    if _names["key"] != key:                               # (the names are looked up once, the values each time)
        groups = []
        for name, params in pages[first_tab(pages):]:
            items = [(p, str(d.label(p)).upper()) for p in params if p is not None]
            if items:
                groups.append((str(name).upper(), items))
        _names["key"], _names["groups"] = key, groups
    out = []
    for name, items in _names["groups"]:
        out.append({"name": name, "items": [[p, label, str(d.value_text(p)).upper()] for p, label in items]})
    return {"title": title(T), "groups": out}


def turn(T, param, way):
    """Up / down on the page: one click of that setting, as a knob would."""
    if not up(T):
        return
    T.engine.change_drum(param, way)
    _edited[:] = param, time.monotonic()
    record = getattr(T, "knob_recorded", None)             # (recording into the pattern: a lock)
    if record:
        record(param)
