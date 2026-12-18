"""Two things the Brick draws and works itself (runs inside Console, see roll.py): typing a name, and picking a sample.
Console's own versions are made for a wheel. Console's own files are not changed."""

import relink

NAME = "/tmp/console-name.json"           # written while a name is being typed
BROWSE = "/tmp/console-browse.json"       # written while the sample browser is open


def _naming(m):
    """The menu that is asking for a name (the project menu or the presets one), else None."""
    import songs
    if songs.DECK.active and songs.DECK.namer is not None:        # the song screen: the name of a piece
        return songs.DECK.namer
    if m is None:
        return None
    if m.open and getattr(m, "mode", "") == "name":
        return m
    kits = getattr(m, "kits", None)
    return kits if kits is not None and kits.open and getattr(kits, "mode", "") == "name" else None


def name_state(m):
    n = _naming(m)
    if n is None:
        return None
    title = {"new": "NAME THE NEW PROJECT", "rename": "RENAME %s" % getattr(n, "renaming", ""),
             "wifi": "PASSWORD"}.get(getattr(n, "naming", ""), "NAME IT")
    if getattr(n, "piece_namer", False):
        title = n.title
    elif n is not m:
        title = "NAME THIS PRESET"
    return {"title": title.upper(), "name": "".join(n.name), "cursor": n.cursor, "msg": str(getattr(n, "msg", "") or "")}


def _browser(T):
    """The list up now: the folder picker for missing samples, else Console's sample browser."""
    return relink.PICKER if relink.PICKER.active else getattr(T, "sbrowse", None)


def browse_state(T):
    sb = _browser(T)
    if sb is None or not sb.active:
        return None
    return {"title": sb.title(), "rows": [e[0] for e in sb.entries], "pick": sb.pick}


def name_press(m, c):
    n = _naming(m)
    if n is None:
        return
    do = c["do"]
    if do == "type":
        n.char(str(c["ch"]))
    elif do == "delete":
        n.delete(n.cursor - 1)
    else:                                  # "PLAY": that's the name; "FILE": never mind; "LEFT" / "RIGHT"
        n.name_key(do)


def browse_press(T, c):
    sb = _browser(T)
    if sb is None or not sb.active:
        return
    if c["do"] == "turn":
        sb.turn(int(c["d"]))
    elif c["do"] == "push":
        sb.push()
    else:
        sb.back()
