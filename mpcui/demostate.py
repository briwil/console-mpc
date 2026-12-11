"""What Console is showing, for the demo runner (tools/demo): written to /tmp/console-demo-state.json about ten times a second,
only while a demo runs (the runner makes /tmp/console-demo and removes it when it's done). The runner reads it to find its way
(which page is up, where a list's cursor is, what a slot holds) instead of pressing blind. Nothing here changes Console.

What's in it: Console's own objects (the app state T, the instruments page, the menus, the sequencer pages, the engine...),
each as its plain values (numbers, words, short lists), plus a few worked out here (the stage and page, as on the map)."""
import json
import os
import time

FLAG = "/tmp/console-demo"
PATH = "/tmp/console-demo-state.json"
EVERY = 0.1
_last = {"t": 0.0, "on": None}
_SIMPLE = (str, int, float, bool, type(None))


def _plain(v, depth=0):
    if isinstance(v, _SIMPLE):
        return v
    if isinstance(v, (list, tuple)) and len(v) <= 300 and depth < 3:
        out = [_plain(x, depth + 1) for x in v]
        return out if all(x is not _SKIP for x in out) else _SKIP
    if isinstance(v, (set, frozenset)) and len(v) <= 300:
        try:
            return sorted(x for x in v if isinstance(x, _SIMPLE))
        except TypeError:
            return _SKIP
    if isinstance(v, dict) and len(v) <= 100 and depth < 3:
        out = {}
        for k, x in v.items():
            if isinstance(k, _SIMPLE):
                px = _plain(x, depth + 1)
                if px is not _SKIP:
                    out[str(k)] = px
        return out
    return _SKIP


_SKIP = object()


def _fresh():
    """The runner is still there: it sent a press in the last two minutes, or only just started. (A run stopped hard can leave the
    flag behind; the state is then no longer written, so it doesn't slow the screen.)"""
    now = time.time()
    for p in ("/tmp/console-inject", FLAG):
        try:
            if now - os.path.getmtime(p) < 120:
                return True
        except OSError:
            pass
    return False


def _dump(obj):
    """An object's plain attributes."""
    if obj is None:
        return None
    out = {}
    try:
        items = vars(obj).items()
    except TypeError:
        return None
    for k, v in items:
        if k.startswith("__"):
            continue
        p = _plain(v)
        if p is not _SKIP:
            out[k] = p
    return out


def write(T):
    if T is None:
        return
    now = time.monotonic()
    if now - _last["t"] < EVERY:
        return
    _last["t"] = now
    on = os.path.exists(FLAG) and _fresh()
    if not on:
        if _last["on"]:
            try:
                os.remove(PATH)
            except OSError:
                pass
        _last["on"] = False
        return
    _last["on"] = True
    st = {"t": now}
    try:
        st["T"] = _dump(T)
        for name in ("instp", "seqp", "synthp", "mlfo", "auto", "punch", "focus", "song", "sbrowse", "fxp", "fxpick"):
            o = getattr(T, name, None)
            if o is not None and not isinstance(o, _SIMPLE):
                st[name] = _dump(o)
        m = getattr(T, "_mpc_menu", None)
        st["menu"] = _dump(m)
        if m is not None and getattr(m, "kits", None) is not None:
            st["kits"] = _dump(m.kits)
        e = getattr(T, "engine", None)
        st["engine"] = _dump(e)
        if e is not None:
            try:
                mid = e.slots[e.slot] if e.slot is not None else None
                seq = e.seqs.get(mid) if mid else None
                if seq is not None:
                    st["seq"] = _dump(seq)
                    en = getattr(seq, "endless", None)
                    st["endless"] = _dump(en)
            except Exception:                                    # noqa: BLE001
                pass
        try:
            import transition
            stage, row = transition.where(T)
            st["stage"], st["page"] = stage, transition.PAGES[stage][row]
        except Exception:                                        # noqa: BLE001
            pass
        try:
            import native
            st["pagemode"] = native._mode
            st["arp_popup"] = bool(native._arp_pop_up())
            st["pads_popup"] = bool(native._pads_pop_up())
        except Exception:                                        # noqa: BLE001
            pass
        tmp = PATH + ".tmp"
        text = json.dumps(st, default=str)                       # (dumps: Python's fast encoder; dump() into a file took the slow one,
        with open(tmp, "w") as f:                                #  half of every frame on the Sample)
            f.write(text)
        os.replace(tmp, PATH)
    except Exception as ex:                                      # noqa: BLE001
        print("demostate:", ex, flush=True)
