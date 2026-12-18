"""Two things the Brick draws and works itself (runs inside Console, see roll.py): typing a name, and picking a sample.
Console's own versions are made for a wheel. Console's own files are not changed."""

import os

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


ASK = [None]          # the sample waiting for A (move it to _deleted) or B (never mind)
TRASH = "_deleted"


def _sampler_browser(T):
    """The sample browser of a Sampler drum (not the one-sample MrSample, not the missing-samples picker), or None."""
    sb = getattr(T, "sbrowse", None)
    return sb if sb is not None and sb.active and not sb.single and sb is _browser(T) else None


def _picked_file(sb):
    if sb.stage != "files" or not sb.entries or sb.pick >= len(sb.entries):
        return None
    _l, kind, idx = sb.entries[sb.pick]
    return sb._files[idx - 1] if kind == "file" else None


def install_trash():
    """The _deleted folders are not sample folders: their files are left out of the lists."""
    import sampler
    if getattr(sampler, "_trash_done", False):
        return
    sampler._trash_done = True
    plain = sampler.list_samples

    def list_samples(*a, **k):
        return [f for f in plain(*a, **k) if "/" + TRASH + "/" not in f]
    sampler.list_samples = list_samples


def _mapping(old, new, gone):
    def number(v):
        if not 0 < v <= len(old) or old[v - 1] == gone:
            return 0
        return new.index(old[v - 1]) + 1 if old[v - 1] in new else 0
    return number


def trash(T, sb, path):
    """Moves a sample file into the _deleted folder of its sample folder and puts every number in use right."""
    import shutil
    import sampler
    top = max((d for d in sampler.sample_dirs() if path.startswith(d.rstrip("/") + "/")), key=len, default=None)
    if top is None:
        return False
    to = os.path.join(top, TRASH, os.path.relpath(path, top))
    base, ext = os.path.splitext(to)
    n = 1
    while os.path.exists(to):
        n += 1
        to = "%s %d%s" % (base, n, ext)
    os.makedirs(os.path.dirname(to), exist_ok=True)
    shutil.move(path, to)
    e = T.engine
    m = e.drums._machines.get("sampler")
    old = list(m.files)
    new = sampler.list_samples()
    number = _mapping(old, new, path)
    at = relink.places(e)
    now = {w: number(holder[k]) for w, (holder, k) in at.items()}
    m.files = new                                  # (before the numbers: setting one loads that file)
    for w, (holder, k) in at.items():
        if holder[k] != now[w]:
            if holder is m.values:
                m.set_param(k, now[w])
            else:
                holder[k] = now[w]
    sb.orig = number(sb.orig)
    sb.last_file = None
    sb._build(new)
    sb.folder = sb.folder if sb.folder in sb._tree else sb.root
    sb._list()
    sb.pick = max(0, min(sb.pick, len(sb.entries) - 1))
    sb._preview()
    return True


def browse_state(T):
    sb = _browser(T)
    if sb is None or not sb.active:
        ASK[0] = None
        return None
    out = {"title": sb.title(), "rows": [e[0] for e in sb.entries], "pick": sb.pick}
    if _sampler_browser(T) is not None:
        out["sampler"] = True
    if ASK[0]:
        out["ask"] = os.path.splitext(os.path.basename(ASK[0]))[0].upper()
    return out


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


def _first(label):
    s = str(label).lstrip("<> ").upper()
    return s[:1]


def _letter(sb, delta):
    """Y held + up / down in the sample list: on to the next (or back to the previous) first letter."""
    n = len(sb.entries)
    if not n:
        return
    here = _first(sb.entries[sb.pick][0])
    if delta > 0:
        for k in range(1, n):
            i = (sb.pick + k) % n
            if _first(sb.entries[i][0]) != here:
                sb.pick = i
                break
    else:
        i = sb.pick
        while i > 0 and _first(sb.entries[i][0]) == here:    # (out of this letter ...)
            i -= 1
        if _first(sb.entries[i][0]) == here:                 # (already at the top: round to the last letter)
            i = n - 1
        letter = _first(sb.entries[i][0])
        while i > 0 and _first(sb.entries[i - 1][0]) == letter:   # (... to the start of the one before)
            i -= 1
        sb.pick = i
    sb._preview()


def browse_press(T, c):
    sb = _browser(T)
    if sb is None or not sb.active:
        return
    if c["do"] == "delete":                    # Select + X on a sample: ask (A moves it to _deleted, B: never mind)
        sb2 = _sampler_browser(T)
        ASK[0] = _picked_file(sb2) if sb2 is not None and not ASK[0] else None
        return
    if c["do"] == "remove":                    # Y: take the sample out of the drum (in the list of its samples or in a folder)
        sb2 = _sampler_browser(T)
        if sb2 is not None and not ASK[0]:
            import sampler
            if sb2.stage == "files":
                sb2._remember()
                sb2._cancel()
                sb2._unsolo()
                sb2.drums.set_param(sb2.param, 0)
                sb2.stage = "which"
                sb2._which_list()
                sb2.pick = next((k for k, (_l, kind, v) in enumerate(sb2.entries) if kind == "which" and v == sb2.which), 0)
            else:
                sb2.remove()
        return
    if ASK[0]:                                 # (waiting for the answer: only A and B count)
        path, ASK[0] = ASK[0], None
        if c["do"] == "push":
            sb2 = _sampler_browser(T)
            if sb2 is not None:
                try:
                    trash(T, sb2, path)
                except Exception as ex:        # noqa: BLE001
                    print("popups: delete failed:", type(ex).__name__, ex, flush=True)
        return
    if c["do"] == "turn" and c.get("letter") and sb.stage == "files":
        _letter(sb, int(c["d"]))
    elif c["do"] == "turn":
        sb.turn(int(c["d"]))
    elif c["do"] == "push":
        sb.push()
    else:
        sb.back()
