"""Radio: a separate app for the Brick's Ports menu. Internet radio stations (from radio-browser.info), played live.
Lists in Console's look; the sound goes out of the Brick's speaker (ffmpeg decodes the station, aplay plays it)."""
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time

sys.path.append("/userdata/console-libs")          # (numpy: pygame looks for it the moment it is imported)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ["RADIO_DIRECT"] = "1"                   # (radio.py asks curl itself: this app may start programs)

import pygame                                      # noqa: E402
import radio                                       # noqa: E402
import rollview                                    # noqa: E402

B = os.environ.get("CONSOLE_HOME", "/userdata/console-brick")
LISTFILE = "/tmp/console-radioapp-list.json"
A_, B_, X_, MENU = 5, 4, 6, 12                            # the Brick's buttons, as the viewer has them
WHITE, GREY, BLACK = rollview.MENU_WHITE, (150, 150, 150), (0, 0, 0)


def why(text):
    try:
        with open(os.path.join(B, "radio-app-error.txt"), "a") as fh:
            fh.write(text + "\n")
    except OSError:
        pass


# ------------------------------------------------------------------ the sound
class Player:
    """A station playing: ffmpeg decodes it, aplay plays it (one shell pipeline: killed together)."""

    def __init__(self):
        self.proc = None
        self.since = 0.0
        self.station = None
        self.failed = False

    def play(self, station):
        self.stop()
        self.station, self.failed, self.since = station, False, time.monotonic()
        speaker()
        ff = ("ffmpeg -loglevel error -reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5 -rw_timeout 15000000 "
              "-i '%s' -vn -ac 2 -ar 44100 " % station["url"].replace("'", "%27"))
        if shutil.which("aplay"):
            cmd = ff + "-f s16le - | aplay -q -t raw -f S16_LE -r 44100 -c 2"
        else:
            cmd = ff + "-f alsa default"
        self.proc = subprocess.Popen(["sh", "-c", cmd], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                     stderr=open("/tmp/console-radioapp.log", "w"), start_new_session=True)

    def stop(self):
        p, self.proc = self.proc, None
        if p is not None:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except OSError:
                pass
            try:
                p.wait(timeout=2)
            except subprocess.SubprocessError:
                pass

    @property
    def playing(self):
        return self.proc is not None and self.proc.poll() is None

    def check(self):
        """A station that ends at once never played: that is a fault to show."""
        if self.proc is not None and self.proc.poll() is not None and not self.failed:
            self.failed = True
            try:
                with open("/tmp/console-radioapp.log") as fh:
                    why("%s: %s" % (self.station["name"], fh.read().strip()[-300:]))
            except OSError:
                pass


def speaker():
    subprocess.run(["amixer", "-c", "0", "cset", "name=HpSpeaker Switch", "on"], capture_output=True)


# ------------------------------------------------------------------ the lists
class Lists:
    """The station lists, a level at a time: [(label, kind, value)] kinds rtop rgenres rcountries rtag rcountry rstation rwait."""

    def __init__(self):
        self.stack = []
        self.token = 0
        self.title = "RADIO"
        self.rows = [("FAVORITES", "rfavs", None), ("TOP STATIONS", "rtop", None), ("GENRES", "rgenres", None), ("COUNTRIES", "rcountries", None)]
        self.pick = 0
        self.where = ""
        self.rev = 0                                # (counts the favorites changes: the screen is drawn again)

    def load(self, what, arg, title):
        self.token += 1
        token = self.token
        self.stack.append((self.title, self.rows, self.pick, self.where))
        self.title, self.rows, self.pick = title, [("...", "rwait", None)], 0
        where = title

        def work():
            try:
                if what == "genres":
                    got = radio.genres()
                    rows = [(n.upper(), "rtag", n) for n, _c in got or ()]
                elif what == "countries":
                    got = radio.countries()
                    rows = [(n.upper(), "rcountry", code) for n, code, _c in got or ()]
                else:
                    got = radio.stations(**arg)
                    rows = [(x["name"].upper()[:30], "rstation", dict(x, where=where)) for x in got or ()]
            except Exception as ex:                       # noqa: BLE001
                why("list: %s %s" % (type(ex).__name__, ex))
                got, rows = None, []
            if token != self.token:
                return
            if got is None:
                rows = [("NO INTERNET", "rwait", None)]
            elif not rows:
                rows = [("NOTHING FOUND", "rwait", None)]
            self.rows, self.pick, self.where = rows, 0, where
        threading.Thread(target=work, daemon=True).start()

    def favorites(self):
        """The favorites, shown as a list (no network)."""
        self.token += 1
        self.stack.append((self.title, self.rows, self.pick, self.where))
        self.title, self.pick, self.where = "FAVORITES", 0, "FAVORITES"
        self.rows = [(x["name"].upper()[:30], "rstation", x) for x in radio.favorites()] or [("NONE YET", "rwait", None)]

    def toggle(self, st):
        """X: a favorite, or not. In FAVORITES the row goes when it is taken out."""
        now = radio.toggle_favorite(dict(st, where=st.get("where") or self.where))
        self.rev += 1
        if self.title == "FAVORITES" and not now:
            self.rows = [r for r in self.rows if r[1] != "rstation" or r[2]["url"] != st["url"]] or [("NONE YET", "rwait", None)]
            self.pick = min(self.pick, len(self.rows) - 1)
        return now

    def back(self):
        self.token += 1
        if not self.stack:
            return False
        self.title, self.rows, self.pick, self.where = self.stack.pop()
        return True

    def stations(self):
        return [(k, r[2]) for k, r in enumerate(self.rows) if r[1] == "rstation"]


# ------------------------------------------------------------------ drawing
def draw(screen, lists, player, mode, quit_ask):
    if quit_ask:
        screen.fill(BLACK)
        for k, (line, grey) in enumerate((("QUIT RADIO?", False), ("A: QUIT", False), ("B: NEVER MIND", True))):
            rollview._words(screen, 330, 300 + k * 56, line, GREY if grey else WHITE, 3)
        return
    if mode == "play" and player.station:
        st = player.station
        screen.fill(BLACK)
        state = "NO SOUND" if player.failed else "PLAYING" if player.playing else "PAUSED"
        rollview._title_bar(screen, "RADIO", state)
        name = st["name"].upper()
        lines = [name[i:i + 21] for i in range(0, min(len(name), 63), 21)]
        for k, line in enumerate(lines):
            rollview._words(screen, 24, 90 + k * 76, line, WHITE, 6)
        y = 90 + len(lines) * 76 + 24
        rollview._words(screen, 24, y, str(st.get("where", "")).upper()[:41], GREY, 3)
        info = " ".join(x for x in (st.get("codec", ""), "%dK" % st["bitrate"] if st.get("bitrate") else "",
                                    "FAV" if radio.is_favorite(st) else "") if x)
        rollview._words(screen, 24, y + 44, info, GREY, 3)
        hints = ("A: PLAY / PAUSE   X: FAVORITE", "LEFT / RIGHT: THE STATION BEFORE / AFTER", "B: BACK TO THE LIST (IT KEEPS PLAYING)")
        for k, line in enumerate(hints):
            rollview._words(screen, 12, 690 + k * 24, line, GREY if k == 2 else WHITE, 2)
        return
    playing = player.station["url"] if player.station and player.playing else None
    favs = {f["url"] for f in radio.favorites()}
    rows = [[r[0], " ".join(w for w in ("FAV" if r[1] == "rstation" and r[2]["url"] in favs else "",
                                        "PLAYING" if r[1] == "rstation" and r[2]["url"] == playing else "") if w), False] for r in lists.rows]
    foot = "A: OPEN" if lists.rows and lists.rows[lists.pick][1] != "rstation" else "A: PLAY   X: FAVORITE"
    with open(LISTFILE, "w") as fh:
        json.dump({"title": lists.title or "RADIO", "right": "", "rows": rows, "pick": lists.pick, "boxed": False,
                   "foot": foot + "   B: BACK   MENU: QUIT"}, fh)
    rollview.LIST = LISTFILE
    rollview.draw_list(screen)


# ------------------------------------------------------------------ the app
def main():
    pygame.display.init()
    pygame.font.init()
    screen = pygame.display.set_mode((1024, 768), pygame.FULLSCREEN)
    pygame.joystick.init()
    pads = [pygame.joystick.Joystick(i) for i in range(pygame.joystick.get_count())]
    for pad in pads:
        pad.init()
    lists, player = Lists(), Player()
    mode, quit_ask = "list", False
    held, again, stick = (0, 0), 0.0, [0, 0]
    shown, redraw = None, 0.0

    def move(x, y):
        if mode == "play":
            if x:
                step(x)
            return
        if not lists.rows:
            return
        if y:
            lists.pick = max(0, min(len(lists.rows) - 1, lists.pick - y))
        elif x:
            lists.pick = max(0, min(len(lists.rows) - 1, lists.pick + 10 * x))

    def step(d):
        """On the playing screen: the station before / after in the list."""
        st = lists.stations()
        if not st or not player.station:
            return
        at = next((k for k, (_i, s) in enumerate(st) if s["url"] == player.station["url"]), None)
        if at is None:
            return
        i, s = st[(at + d) % len(st)]
        lists.pick = i
        player.play(s)

    def push():
        nonlocal mode
        if not lists.rows:
            return
        label, kind, val = lists.rows[lists.pick]
        if kind == "rfavs":
            lists.favorites()
        elif kind == "rtop":
            lists.load("stations", {}, "TOP")
        elif kind == "rgenres":
            lists.load("genres", None, "GENRES")
        elif kind == "rcountries":
            lists.load("countries", None, "COUNTRIES")
        elif kind == "rtag":
            lists.load("stations", {"tag": val}, label)
        elif kind == "rcountry":
            lists.load("stations", {"country": val}, label)
        elif kind == "rstation":
            player.play(val)
            mode = "play"

    def button(b):
        nonlocal mode, quit_ask
        if b == MENU:
            quit_ask = not quit_ask
        elif quit_ask:
            if b == A_:
                raise SystemExit
            if b == B_:
                quit_ask = False
        elif b == X_ and mode == "play" and player.station:
            lists.toggle(player.station)
        elif b == X_ and mode == "list" and lists.rows and lists.rows[lists.pick][1] == "rstation":
            lists.toggle(lists.rows[lists.pick][2])
        elif mode == "play":
            if b == A_:
                if player.playing:
                    player.stop()
                elif player.station:
                    player.play(player.station)
            elif b == B_:
                mode = "list"
        elif b == A_:
            push()
        elif b == B_:
            lists.back()

    try:
        while True:
            for e in pygame.event.get():
                if e.type == pygame.JOYBUTTONDOWN:
                    button(e.button)
                elif e.type == pygame.JOYHATMOTION and not quit_ask:
                    held, again = e.value, time.time() + 0.35
                    move(*held)
                elif e.type == pygame.JOYAXISMOTION and e.axis < 2 and not quit_ask:
                    way = (e.value > 0.5) - (e.value < -0.5)
                    if e.axis == 1:
                        way = -way
                    if way != stick[e.axis]:
                        stick[e.axis] = way
                        held, again = tuple(stick), time.time() + 0.35
                        if way:
                            move(way if e.axis == 0 else 0, way if e.axis == 1 else 0)
            if held != (0, 0) and time.time() > again and not quit_ask:
                again = time.time() + 0.09
                if mode == "list":
                    move(*held)
            player.check()
            now = (mode, quit_ask, lists.title, lists.pick, tuple(r[0] for r in lists.rows[:3]), len(lists.rows), player.playing,
                   player.failed, player.station["url"] if player.station else "", lists.rev)
            if now != shown or time.time() > redraw:
                shown, redraw = now, time.time() + 0.5
                draw(screen, lists, player, mode, quit_ask)
                pygame.display.flip()
            pygame.time.wait(30)
    except SystemExit:
        pass
    finally:
        player.stop()


if __name__ == "__main__":
    main()
