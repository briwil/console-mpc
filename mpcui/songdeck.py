"""The song screen on the MPC Sample (brick/songs.py does the work, as on the Brick; here is its screen and its controls):
a FLAC pushed in MrSample's sample list, or a song chosen with FROM SONG in the Sampler's, opens it. No cover art.

    wheel      2 seconds back / on          K1     10 seconds back / on
    wheel push or PLAY   play / pause       BACK   leave (the last piece saved stays loaded)
    pad 1      the in point here            pad 2  the out point here        pad 3  save the piece (asks for a name)
Naming: the wheel turns the letter, its push goes to the next, K1 moves along the name, K2 rubs a letter out,
PLAY saves, BACK is never mind. Console's own files are not changed."""
import os
import sys

try:
    import songs                               # packed next to this file
except ImportError:                            # run from the repository
    sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "brick"))
    import songs

ALPHA = " ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-._"
WHITE, GREY, BLACK, ACCENT = (255, 255, 255), (130, 130, 130), (0, 0, 0), (232, 176, 75)


def active():
    return songs.DECK.active


def _clock(t):
    t = max(0, int(t))
    return "%d:%02d" % (t // 60, t % 60)


def _sign(name):
    return 1 if name[2] > 0 else -1


def hook(name):
    """Every key, before Console sees it: "eat" while the song screen is up (QUIT, the leave menu, is let through)."""
    D = songs.DECK
    if not D.active or name == "QUIT":
        return None
    n = D.namer
    if n is not None:
        if isinstance(name, tuple) and name[0] == "KNOB" and name[2]:
            if name[1] == 11 and n.name:
                i = min(n.cursor, len(n.name) - 1)
                at = ALPHA.find(n.name[i].upper())
                n.name[i] = ALPHA[(max(0, at) + _sign(name)) % len(ALPHA)]
            elif name[1] == 1:
                n.cursor = max(0, min(len(n.name) - 1, n.cursor + _sign(name)))
            elif name[1] == 2 and len(n.name) > 1:
                i = min(n.cursor, len(n.name) - 1)
                del n.name[i]
                n.cursor = min(n.cursor, len(n.name) - 1)
        elif name == "HOME":
            if n.cursor >= len(n.name) - 1 and len(n.name) < songs.MAXNAME:
                n.name.append(" ")
            n.cursor = min(len(n.name) - 1, n.cursor + 1)
        elif name == "PLAY":
            n.name_key("PLAY")
        elif name == "BACK":
            n.name_key("FILE")
        return "eat"
    if isinstance(name, tuple) and name[0] == "KNOB" and name[2]:
        if name[1] == 11:
            D.seek(2.0 * _sign(name))
        elif name[1] == 1:
            D.seek(10.0 * _sign(name))
    elif name in ("HOME", "PLAY"):
        D.play_pause()
    elif name == "BACK":
        D.leave()
    return "eat"


def pad(p, vel):
    """A pad while the screen is up (pad 1 is the bottom left one). True: it is used here."""
    D = songs.DECK
    if not D.active:
        return False
    if vel and D.namer is None:
        {0: D.set_in, 1: D.set_out, 2: D.save}.get(p, lambda: None)()
    return True


def draw(canvas, W, H):
    D = songs.DECK
    if not D.active:
        return
    c = canvas
    D.tick()
    s = D.state()
    if s is None:
        return
    c.ox = 0
    c.rect(0, 0, W, H, BLACK)
    n = D.namer
    if n is not None:
        c.rect(0, 0, W, 28, WHITE)
        c.text_px(8, 21, n.title, BLACK, 16)
        font = c.pxfont(13)
        text = "".join(n.name)
        x = 8
        for i, ch in enumerate(text[:songs.MAXNAME]):
            w = int(font.getlength(ch.upper())) + 1 if ch != " " else 6
            if i == n.cursor:
                c.rect(x - 1, 50, w + 2, 20, WHITE)
            c.text_px(x, 66, ch, BLACK if i == n.cursor else WHITE, 13)
            x += w
            if x > W - 14:
                break
        if n.msg:
            c.text_px(8, 110, n.msg, ACCENT, 13)
        for k, line in enumerate(("WHEEL: LETTER   PUSH: NEXT", "K1: MOVE   K2: RUB OUT", "PLAY: SAVE   BACK: NEVER MIND")):
            c.text_px(8, 170 + k * 18, line, GREY, 12)
        return
    c.rect(0, 0, W, 28, WHITE)
    c.text_px(8, 21, str(s["title"])[:24], BLACK, 16)
    c.text_px(8, 48, (str(s["artist"]) + "  " + str(s["album"])).strip()[:36], GREY, 13)
    c.text_px(8, 92, _clock(s["pos"]), WHITE, 34)
    c.text_px(124, 92, "/ " + _clock(s["dur"]), GREY, 16)
    c.text_px(W - 8 - int(c.pxfont(13).getlength("PLAYING" if s["playing"] else "PAUSED")), 92, "PLAYING" if s["playing"] else "PAUSED", WHITE, 13)
    dur = max(1.0, s["dur"])
    left, width, y = 8, W - 16, 106
    c.frame(left, y, width, 10, GREY)
    a, b = s["in"], s["out"]
    if a is not None:
        end = b if b is not None else s["pos"]
        if end > a:
            c.rect(left + int(width * a / dur), y + 2, max(2, int(width * (end - a) / dur)), 6, WHITE)
    c.rect(left + int(width * s["pos"] / dur) - 1, y - 5, 3, 20, ACCENT)
    c.text_px(8, 142, "IN  " + (_clock(a) if a is not None else "-"), WHITE if a is not None else GREY, 16)
    c.text_px(8, 164, "OUT " + (_clock(b) if b is not None else "-"), WHITE if b is not None else GREY, 16)
    if a is not None and b is not None:
        c.text_px(190, 153, "%d S" % round(b - a), WHITE, 14)
    if s["msg"]:
        c.rect(0, 174, W, 20, WHITE)
        c.text_px(6, 189, str(s["msg"])[:34], BLACK, 13)
    for k, line in enumerate(("WHEEL 2 S   K1 10 S   PUSH: PLAY", "PAD 1: IN   PAD 2: OUT   PAD 3: SAVE", "BACK: LEAVE")):
        c.text_px(8, 208 + k * 15, line, GREY, 11)
