"""The song screen: a FLAC, or a radio station, played; a piece of it marked and saved into the drum. The playing and
cutting is brick/songs.py's (DECK); this draws it and reads the buttons. It has every button while it is up."""
import pygame

from draw import MENU_WHITE, _words, cw
from samplepage import ON, _title_bar
from songs import DECK

WHITE, BLACK, GREY = MENU_WHITE, (0, 0, 0), (120, 120, 120)


def up():
    return DECK.active


def radio():
    return DECK.radio is not None


def button(name, down, select):
    if DECK.namer is not None:                            # (the menu's keyboard is typing the name)
        return
    if name == "a" and radio():
        DECK.press({"do": "grab", "down": down})          # A held is the piece; let go saves it
        return
    if not down:
        return
    if name == "a":
        DECK.press({"do": "play"})
    elif name == "x":
        DECK.press({"do": "boxes" if radio() else "in"})
    elif name == "y":
        DECK.press({"do": "out"})
    elif name == "start":
        DECK.press({"do": "save"})
    elif name == "b":
        DECK.press({"do": "back"})
    elif name in ("l1", "r1"):
        DECK.press({"do": "seek", "d": -15 if name == "l1" else 15})


def dpad(x, y):
    """Left / right 2 seconds (the radio, X pressed: the drum box), up / down 10."""
    if radio() and DECK.focus and x and not y:
        DECK.press({"do": "pick", "d": x})
    else:
        DECK.press({"do": "seek", "d": 2 * x + 10 * y})


_art = [None, None]


def _cover(path):
    if path != _art[0]:
        _art[0], _art[1] = path, None
        if path:
            try:
                _art[1] = pygame.transform.smoothscale(pygame.image.load(path).convert(), (400, 400))
            except (pygame.error, OSError):
                pass
    return _art[1]


def state():
    s = DECK.state()
    return ("deck", repr(s)) if s else ("deck", "")


def draw(screen):
    s = DECK.state()
    if not s:
        return
    screen.fill(BLACK)
    station = s["kind"] == "radio"
    _title_bar(screen, "RADIO" if station else "SONG", "PLAYING" if s["playing"] else "PAUSED")
    cover = _cover(s["art"])
    if cover:
        screen.blit(cover, (24, 72))
    else:
        pygame.draw.rect(screen, GREY, (24, 72, 400, 400), 3)
        _words(screen, 170, 262, "RADIO" if station else "NO ART", GREY, 3)
    x = 456
    _words(screen, x, 80, str(s["title"]).upper()[:31], WHITE, 3)
    _words(screen, x, 140, str(s["artist"]).upper()[:44], WHITE, 2)
    _words(screen, x, 172, str(s["album"]).upper()[:44], GREY, 2)
    _words(screen, x, 204, s["info"], GREY, 2)
    dur = max(1.0, s["dur"])
    clock = lambda t: "%d:%02d" % (int(t) // 60, int(t) % 60)
    _words(screen, x, 276, clock(s["pos"]), WHITE, 6)
    _words(screen, x, 336, "OF " + clock(dur), GREY, 3)
    a, b = s["in"], s["out"]
    _words(screen, x, 392, "IN  " + (clock(a) if a is not None else "-"), WHITE if a is not None else GREY, 3)
    _words(screen, x, 428, "OUT " + (clock(b) if b is not None else "-"), WHITE if b is not None else GREY, 3)
    if a is not None and b is not None:
        _words(screen, x + 330, 410, "%d SECONDS" % round(b - a), WHITE, 2)
    left, width, y = 24, 976, 520                  # the whole song: the piece between in and out, then the place
    pygame.draw.rect(screen, GREY, (left, y, width, 14), 2)
    if a is not None:
        end = b if b is not None else s["pos"]
        if end > a:
            screen.fill(WHITE, (left + int(width * a / dur), y + 2, max(3, int(width * (end - a) / dur)), 10))
    if not station:                                # (the radio has no playhead: the bar only shows the piece being held)
        pygame.draw.rect(screen, WHITE, (left + int(width * s["pos"] / dur) - 3, y - 14, 6, 42))
    boxes = s.get("boxes")
    if boxes:                                      # the radio: the 16 drum boxes
        for i in range(16):
            box = pygame.Rect(24 + i * 60, 550, 54, 40)
            here, has = i == boxes["target"], boxes["filled"][i]
            pygame.draw.rect(screen, WHITE if here else BLACK, box, border_radius=6)
            pygame.draw.rect(screen, ON if has and not here else GREY, box, 2, border_radius=6)
            label = str(i + 1)
            lw = cw(screen, 0, 0, label, 0, 8, 2.4, draw=False)
            cw(screen, box.centerx - lw // 2, box.centery - 9, label, BLACK if here else (ON if has else (150, 150, 150)), 8, 2.4)
            if here and boxes["focus"]:
                pygame.draw.rect(screen, WHITE, box.inflate(10, 10), 4, border_radius=9)
    if s["msg"]:
        my = 600 if boxes else 584
        screen.fill(WHITE, (0, my, 1024, 40 if boxes else 44))
        _words(screen, 12, my + 6, str(s["msg"])[:41], BLACK, 3)
    rows = ("A: PLAY / PAUSE", "LEFT / RIGHT: 2 SECONDS   UP / DOWN: 10", "L1 / R1: 15 SECONDS",
            "X: IN   Y: OUT   START: SAVE THE PIECE", "B: BACK")
    if station:
        rows = ("HOLD A, LET GO: SAVE THAT PIECE, THEN THE NEXT BOX",
                "X: BACK TO WINDING   LEFT / RIGHT: PICK THE BOX" if boxes and boxes["focus"]
                else "X: PICK THE DRUM BOX   LEFT / RIGHT: 2 SECONDS",
                "UP / DOWN: 10 SECONDS   L1 / R1: 15 SECONDS", "", "B: BACK")
    for k, line in enumerate(rows):
        _words(screen, 12, 644 + k * 24, line, GREY if k == 4 else WHITE, 2)
