"""The menu (R3): projects, this instrument's presets and pattern,
settings, export and update. Black and white, with a white title bar.

Up / down picks, A chooses, B goes back. Select held: delete / rename a project. Typing a name: A types the key, B rubs
out, X is a space, L1 / R1 move in the name, Start is OK. In SETTINGS left / right changes the row."""
import os
import shutil
import threading
import time

import pygame

import carry
import projects
import relink
import sound
from draw import cw

WHITE, BLACK, GREY = (235, 235, 235), (0, 0, 0), (150, 150, 150)
SETTINGS = ("SYNC", "TEMPO", "TIME SIGNATURE", "TRIPLETS", "KEY", "SCALE", "EXPORT FORMAT", "METRONOME", "COUNT IN",
            "NO ANIMATION", "REC TIMING", "INPUT")
AT_ONCE = ("METRONOME", "COUNT IN", "NO ANIMATION", "REC TIMING", "INPUT")       # (A turns these, instead of opening them)
FORMATS = {"wav": "WAV  (24-BIT)", "aiff": "AIFF  (24-BIT)", "flac": "FLAC  (24-BIT, SMALLER)", "m4a": "M4A  (AAC 256K, SMALLEST)"}
KEYS = ("1234567890", "QWERTYUIOP", "ASDFGHJKL-", "ZXCVBNM_.'")
BOTTOM = ("SPACE", "DELETE", "CANCEL", "OK")


def _words(screen, x, y, words, colour, s=4):
    cw(screen, x, y + s, words, colour, 8, s)


def _width(words, s=4):
    return cw(None, 0, 0, words, 0, 8, s, draw=False)


def title_bar(screen, title, right=""):
    screen.fill(WHITE, (0, 0, 1024, 48))
    _words(screen, 12, 10, str(title)[:40 - len(right)], BLACK)
    _words(screen, 1016 - _width(right), 10, right, BLACK)


def draw_list(screen, title, rows, pick, right="", foot="", boxed=False):
    screen.fill(BLACK)
    title_bar(screen, title, right[:18])
    fit = 13
    first = max(0, min(pick - fit // 2, len(rows) - fit))
    while first < pick and 64 + 48 * (pick - first) + 24 * sum(bool(r[2]) for r in rows[first + 1:pick + 1]) + 40 > 716:
        first += 1                                          # (the gaps take room too: the picked one is always in sight)
    y = 64
    for i in range(first, min(len(rows), first + fit)):
        words, value, gap = rows[i]
        if gap and i != first:
            y += 24
        if y + 40 > 716:
            break
        on = i == pick
        ink = BLACK if on and not boxed else WHITE
        if on and not boxed:
            screen.fill(WHITE, (0, y, 1024, 44))
        _words(screen, 12, y + 8, str(words)[:41 - len(value)], ink)
        if value:
            vw = _width(value)
            x = 1012 - vw
            if on and boxed:
                screen.fill(WHITE, (x - 8, y, vw + 12, 44))
                ink = BLACK
            _words(screen, x, y + 8, value, ink)
        y += 48
    if foot:
        _words(screen, 12, 730, str(foot)[:56], WHITE, 3)


class Menu:
    def __init__(self, app):
        self.app, self.e = app, app.sound.e
        self.projects = projects.Projects(app.sound)
        self.open = False
        self.mode = "list"
        self.pick, self.row = 2, 0                              # (LOAD PROJECT; after that, the row it was left on)
        self.left = {False: 2, True: 0}                         # ... in the project's menu, and in an instrument's
        self.msg, self.msg_until, self.close_at = "", 0.0, 0.0
        self.sure = None                        # the thing waiting for a second press
        self.inst = False                       # opened on an instrument's page: its presets and pattern too
        self.clip = None                        # COPY PATTERN
        self.files, self.load_for = [], "open"
        self.name, self.cursor, self.naming, self.renaming = [], 0, "", ""
        self.key = (1, 0)
        self.editing = False
        self.select = False
        self.exported = None
        self.browser, self.taking = None, None  # IMPORT PROJECT: its list, and what the import says when it is done

    # ---- opening, closing

    def show(self, inst=False):
        import songs
        if songs.DECK.namer is None:
            self.app.leave()
        self.open, self.mode, self.inst, self.sure, self.editing = True, "list", bool(inst), None, False
        self.msg, self.close_at, self.pick = "", 0.0, self.left[bool(inst)]

    def close(self):
        if self.open:
            self.left[self.inst] = self.pick
        if self.mode == "name" and self.naming == "piece":
            self.piece_done("FILE")
        self.open, self.mode, self.close_at, self.sure = False, "list", 0.0, None

    def say(self, words, seconds=4.0):
        self.msg, self.msg_until = words, time.monotonic() + seconds

    def back_to(self, words):
        """Done, and back on the menu, with what happened along the bottom."""
        self.mode, self.sure = "list", None
        self.say(words)

    def message(self):
        return self.msg if time.monotonic() < self.msg_until else ""

    # ---- the main list

    def items(self):
        """[(id, words, a gap above it)]"""
        d = self.select
        out = [("new", "DELETE PROJECT" if d else "NEW PROJECT", False),
               ("save", "RENAME PROJECT" if d else "SAVE PROJECT", False), ("load", "LOAD PROJECT", False)]
        if self.inst and self.projects.machine() is not None:
            out += [("save_preset", "SAVE PRESET", True), ("load_preset", "LOAD PRESET", False),
                    ("copy", "COPY PATTERN", True), ("paste", "PASTE PATTERN", False),
                    ("clear", "CLEAR PATTERN", False), ("locks", "CLEAR LOCKS + STEPS", False)]
        out += [("settings", "SETTINGS", True), ("export", "EXPORT SONG", False), ("pack", "EXPORT PROJECT", False),
                ("import", "IMPORT PROJECT", False), ("update", "UPDATE CONSOLE", False)]
        return out

    def name_it(self, naming, name):
        self.mode, self.naming, self.name, self.cursor, self.key = "name", naming, list(name), len(name), (1, 0)
        self.msg, self.sure = "", None

    def project_list(self, why):
        self.files = self.projects.names()
        if not self.files:
            return self.say({"delete": "NO SAVED PROJECTS TO DELETE", "rename": "NO SAVED PROJECTS TO RENAME"}.get(why, "NO SAVED SONGS YET"))
        self.mode, self.load_for, self.sure, self.msg = "load", why, None, ""
        self.row = self.files.index(self.e.song) if why == "open" and self.e.song in self.files else 0

    def choose(self, what):
        e, p = self.e, self.projects
        if what == "new":
            if self.select:
                return self.project_list("delete")
            if e.song is None and e.has_audio() and self.sure != "new":
                self.sure = "new"
                return self.say("THIS SONG ISN'T SAVED. NEW AGAIN THROWS IT AWAY, OR SAVE IT FIRST")
            p.new()
            self.close()
            self.app.opened(new=True)
        elif what == "save":
            if self.select:
                return self.project_list("rename")
            if e.song is None:
                return self.name_it("save", p.next_name())
            p.save()
            self.close()
        elif what == "load":
            e.save(wait=True)
            self.project_list("open")
        elif what == "settings":
            self.mode, self.row, self.msg, self.editing = "settings", 0, "", False
        elif what == "export":
            self.export(self.export_song)
        elif what == "pack":
            self.export(lambda: carry.export(self.app.sound))
        elif what == "import" and self.taking is None:
            self.mode, self.browser, self.msg = "import", carry.Browser(), ""
        elif what == "update":
            self.update()
        elif what == "save_preset":
            self.name_it("preset", p.next_preset())
        elif what == "load_preset":
            self.files = p.preset_names()
            if not self.files:
                return self.say("NO SAVED PRESETS YET: SAVE ONE FIRST")
            self.mode, self.row, self.msg = "presets", 0, ""
        elif what == "copy":
            if p.pattern_empty():
                return self.say("PATTERN %d IS EMPTY: NOTHING TO COPY" % (p.seq().current + 1))
            self.clip = p.copy_pattern()
            self.close()
        elif what == "paste":
            if not self.clip:
                return self.say("NOTHING COPIED YET: COPY A PATTERN FIRST")
            if self.clip[0] != p.machine().machine:
                return self.say("THAT PATTERN IS FROM ANOTHER INSTRUMENT")
            if p.pattern_empty():
                p.paste_pattern(self.clip)
                return self.close()
            self.mode = "ask_paste"
        elif what == "clear":
            if p.pattern_empty():
                return self.say("PATTERN %d IS ALREADY EMPTY" % (p.seq().current + 1))
            self.mode = "ask_clear"
        elif what == "locks":
            if not p.lock_count()[1]:
                return self.say("THIS PATTERN HAS NO LOCKS OR CHANGED STEPS")
            self.mode = "ask_locks"

    def update(self):
        if self.sure != "update":
            self.sure = "update"
            return self.say("PRESS AGAIN")
        with open("/tmp/console-update-wanted", "w"):
            pass
        self.app.quit = True                    # it saves and closes; run.sh updates and opens it again

    def export_song(self):
        name = self.e.export()
        _to_card()
        return name

    def export(self, make):
        if self.exported is not None:
            return
        self.say("EXPORTING...", 600)
        self.exported = []

        def work():
            try:
                name = make()
                self.exported.append("EXPORTED TO EXPORTS / %s" % name.upper() if name else "NOTHING RECORDED YET")
            except Exception as ex:             # noqa: BLE001
                print("export: %s: %s" % (type(ex).__name__, ex), flush=True)
                self.exported.append("COULDN'T EXPORT")
        threading.Thread(target=work, daemon=True).start()

    def bring(self, path):
        """IMPORT PROJECT: what was picked becomes one of the projects."""
        if self.taking is not None:
            return
        self.taking, old = [], relink.files_now(self.e)
        self.mode = "list"
        self.say("IMPORTING...", 600)

        def work():
            try:
                self.taking.append((carry.bring(path, sound.DATA), "", old))
            except carry.NotAProject:
                self.taking.append((None, "THAT ISN'T A CONSOLE PROJECT", old))
            except Exception as ex:             # noqa: BLE001
                print("import: %s: %s" % (type(ex).__name__, ex), flush=True)
                self.taking.append((None, "COULDN'T IMPORT IT", old))
        threading.Thread(target=work, daemon=True).start()

    def brought(self):
        """It is in: the list of projects, on the new one."""
        (name, why, old), self.taking = self.taking[0], None
        if name is not None:
            relink.relist(self.e, old)
        if name is None or not self.open or self.mode != "list":
            return self.say(why or "IMPORTED %s" % name.upper())
        self.project_list("open")
        self.row = self.files.index(name) if name in self.files else 0

    # ---- the lists of projects and presets

    def pick_file(self):
        e = self.e
        name = self.files[self.row]
        if self.load_for == "delete":
            if name == e.song:
                return self.say("THAT PROJECT IS OPEN: OPEN ANOTHER ONE FIRST")
            self.sure, self.mode = name, "ask_delete"
        elif self.load_for == "rename":
            self.renaming = name
            self.name_it("rename", name)
        elif name == e.song:
            self.close()
        elif e.song is None and e.has_audio():
            self.sure, self.mode = name, "ask_open"
        else:
            self.open_project(name)

    def open_project(self, name):
        self.projects.open(name)
        self.close()
        self.app.opened()

    def yes(self):
        p = self.projects
        if self.mode == "ask_delete":
            p.delete(self.sure)
            self.back_to("DELETED %s" % self.sure.upper())
        elif self.mode == "ask_open":
            self.open_project(self.sure)
        elif self.mode == "ask_paste":
            p.paste_pattern(self.clip)
            self.close()
        elif self.mode == "ask_clear":
            p.clear_pattern()
            self.close()
        elif self.mode == "ask_locks":
            p.clear_locks()
            self.close()

    # ---- typing a name

    def piece_done(self, how):
        """The name of a piece of a song: OK saves it, CANCEL drops it."""
        import songs
        namer = songs.DECK.namer
        if namer is not None:
            namer.name = list(self.name)
            namer.name_key(how)
        self.naming = ""

    def type(self, ch):
        most = 40 if self.naming == "piece" else projects.MAX_NAME
        if ch not in '/\\:*?"<>|' and len(self.name) < most:
            self.name.insert(self.cursor, ch)
            self.cursor += 1
            self.sure = None

    def rub(self):
        if self.cursor > 0:
            del self.name[self.cursor - 1]
            self.cursor -= 1
            self.sure = None

    def entered(self):
        name, p = "".join(self.name).strip(), self.projects
        if not name:
            return self.say("GIVE IT A NAME FIRST")
        if name.startswith("."):
            return self.say("A NAME CAN'T START WITH A DOT")
        if self.naming == "piece":
            self.piece_done("PLAY")
            return self.close()
        try:
            if self.naming == "preset":
                if name.lower() in (n.lower() for n in p.preset_names()) and self.sure != name:
                    self.sure = name
                    return self.say("ALREADY THERE: OK AGAIN TO REPLACE IT")
                p.save_preset(name)
                self.app.presets_changed()
                return self.close()
            if self.naming == "rename" and name == self.renaming:
                self.mode = "list"
                return
            if p.exists(name) and not (self.naming == "rename" and name.lower() == self.renaming.lower()):
                return self.say("THERE'S ALREADY A PROJECT CALLED %s" % name.upper())
            if self.naming == "rename":
                p.rename(self.renaming, name)
                self.back_to("RENAMED TO %s" % name.upper())
            else:
                p.save_as(name)
                self.close()
        except OSError as ex:
            self.say("COULDN'T SAVE: %s" % str(ex).upper()[:30])

    def press_key(self):
        row, col = self.key
        if row < len(KEYS):
            return self.type(KEYS[row][col])
        what = BOTTOM[col]
        if what == "SPACE":
            self.type(" ")
        elif what == "DELETE":
            self.rub()
        elif what == "CANCEL":
            if self.naming == "piece":
                return self.close()
            self.mode, self.msg = "list", ""
        else:
            self.entered()

    # ---- settings

    def synth_seq(self):
        e = self.e
        mid = e.slots[e.slot] if e.slot is not None else None
        return e.seqs.get(mid) if mid and e.is_synth(mid) else None

    def setting(self, what):
        """What it is on, in full (the bottom line); the row itself shows the first words of it."""
        e = self.e
        if what == "SYNC":
            peers = self.app.link.peers if self.app.link else 0
            return {"external": "EXTERNAL  (FOLLOW MIDI CLOCK)", "internal": "INTERNAL  (CONSOLE LEADS)",
                    "link": "LINK  (ABLETON LINK: %s)" % ("%d OTHER%s" % (peers, "" if peers == 1 else "S") if peers else "NOBODY ELSE YET")
                            if self.app.link else "LINK  (NOT INSTALLED YET)"}.get(e.sync_mode, "")
        if what == "TEMPO":
            return "%.1f BPM" % e.bpm
        if what == "TIME SIGNATURE":
            n, d = e.time_sig
            return "%d/%d%s" % (n, d, "  (%s BEATS OF AN EIGHTH NOTE)" % n if d == 8 else "")
        if what == "TRIPLETS":
            return "ON  (STEPS 4, 8, 12, 16 OFF)" if e.triplets else "OFF"
        if what in ("KEY", "SCALE"):
            import notes
            q = self.synth_seq()
            if q is None:
                return "SYNTHS"
            return notes.NAMES[q.root] if what == "KEY" else notes.SCALES[q.scale][0]
        if what == "EXPORT FORMAT":
            return FORMATS.get(e.export_format, e.export_format.upper())
        click = self.app.click
        if what == "METRONOME":
            return "%s   VOLUME %d%%   (A: ON / OFF, LEFT / RIGHT: VOLUME)" % ("ON" if click.on else "OFF", click.vol)
        if what == "COUNT IN":
            return "%d BAR%s   (CLICKS BEFORE RECORDING STARTS)" % (click.count, "" if click.count == 1 else "S") if click.count else "OFF"
        if what == "NO ANIMATION":
            return "ON  (NO MAP BETWEEN PAGES)" if self.app.map.off else "OFF  (THE MAP PLAYS BETWEEN PAGES)"
        if what == "INPUT":
            return self.app.usb.text()
        import freerec
        return "FREE  (SEQUENCER RECORDING KEEPS YOUR TIMING)" if freerec.STATE["free"] else "GRID  (SEQUENCER RECORDING SNAPS TO THE STEPS)"

    def value(self, what):
        return self.setting(what).split("  ")[0].split(": ")[0][:14]

    def change(self, way, fine=False):
        e, what = self.e, SETTINGS[self.row]
        self.msg = ""
        if what == "SYNC":
            modes = ["external", "internal", "link"]
            e.set_sync_mode(modes[(modes.index(e.sync_mode) + way) % 3])
            if e.sync_mode == "link" and not self.app.link:
                self.say("LINK NEEDS INSTALLING")
        elif what == "TEMPO":
            if e.playing:
                self.say("STOP FIRST TO CHANGE THE TEMPO")
            else:
                e.set_bpm(round(min(300.0, max(30.0, e.bpm + way * (0.1 if fine else 1.0))), 1))
        elif what == "TIME SIGNATURE":
            import tape
            sigs, now = tape.SIGNATURES, tuple(e.time_sig)
            i = sigs.index(now) if now in sigs else sigs.index((4, 4))
            e.set_time_sig(*sigs[(i + way) % len(sigs)])
        elif what == "TRIPLETS":
            e.set_triplets(way > 0)
        elif what in ("KEY", "SCALE"):
            import notes
            q = self.synth_seq()
            if q is None:
                return self.say("PICK A SYNTH FIRST")
            if what == "KEY":
                q.set_scale(root=q.root + way)
            else:
                q.set_scale(scale=(q.scale + way) % len(notes.SCALES))
            e.seq_changed()
        elif what == "EXPORT FORMAT":
            import audio
            fs = audio.EXPORT_FORMATS
            e.remember("export_format", fs[(fs.index(e.export_format) + way) % len(fs)])
        elif what == "METRONOME":
            self.app.click.louder(way)
        elif what == "COUNT IN":
            self.app.click.step_count(way)
        elif what == "NO ANIMATION":
            self.app.map.flip()
        elif what == "INPUT":
            self.app.usb.flip()
        elif what == "REC TIMING":
            import freerec
            freerec.STATE["free"] = not freerec.STATE["free"]
            freerec.save()

    # ---- the buttons

    def picking(self):
        return relink.PICKER.active

    def button(self, name, down):
        if name == "select":
            self.select = down
            return
        if not down or self.close_at:
            return
        if self.picking():                                  # samples are missing: pick the folder they are in
            if name in ("a", "start"):
                relink.PICKER.push()
            elif name == "b":
                relink.PICKER.back()
            if not relink.PICKER.active:
                self.close()
            return
        m = self.mode
        if m == "name":
            if name == "a":
                self.press_key()
            elif name == "b":
                self.rub()
            elif name == "x":
                self.type(" ")
            elif name == "start":
                self.entered()
            elif name in ("l1", "r1"):
                self.cursor = max(0, min(len(self.name), self.cursor + (1 if name == "r1" else -1)))
            elif name == "r3":
                self.close()
        elif name == "r3":                                  # (the button that opens it)
            self.close()
        elif m.startswith("ask_"):
            if name == "start":
                self.yes()
            elif name == "b":
                self.mode, self.sure = "list", None
        elif name == "b":
            if m == "list":
                self.close()
            elif m == "import" and self.browser.up():
                pass
            elif m == "settings" and self.editing:
                self.editing = False
            else:
                self.mode, self.msg, self.sure = "list", "", None
        elif name in ("a", "start"):
            if m == "list":
                items = self.items()
                self.choose(items[min(self.pick, len(items) - 1)][0])
            elif m == "import":
                path = self.browser.push()
                if path:
                    self.bring(path)
            elif m == "load":
                self.pick_file()
            elif m == "presets":
                preset = self.files[self.row]
                missing = self.projects.load_preset(preset)
                self.app.presets_changed()
                if missing:                                        # (worth knowing; else straight back to the page)
                    self.say("PRESET LOADED: %s  (%d SAMPLE%s MISSING)" % (preset.upper(), missing, "" if missing == 1 else "S"))
                    self.mode, self.close_at = "list", time.monotonic() + 2.5
                else:
                    self.close()
            elif m == "settings":
                if SETTINGS[self.row] == "METRONOME":
                    self.app.click.toggle()
                elif SETTINGS[self.row] in AT_ONCE:
                    self.change(1)
                else:
                    self.editing = not self.editing

    def dpad(self, x, y, select=False):
        if self.close_at or not self.open:
            return
        if self.picking():
            if y:
                relink.PICKER.turn(-y)
            return
        m = self.mode
        if m == "name":
            row, col = self.key
            wide = lambda r: len(BOTTOM) if r == len(KEYS) else len(KEYS[r])
            if y:
                to = (row - y) % (len(KEYS) + 1)
                row, col = to, min(wide(to) - 1, int((col + 0.5) * wide(to) / wide(row)))
            if x:
                col = (col + x) % wide(row)
            self.key = (row, col)
        elif m == "list":
            if y:
                self.pick = max(0, min(len(self.items()) - 1, self.pick - y))
                self.msg, self.sure = "", None
        elif m == "import":
            self.browser.move(y)
        elif m in ("load", "presets"):
            if y:
                self.row = max(0, min(len(self.files) - 1, self.row - y))
                self.msg = ""
        elif m == "settings":
            if y:
                self.row = max(0, min(len(SETTINGS) - 1, self.row - y))
                self.editing, self.msg, self.sure = False, "", None
            elif x:
                self.change(x, fine=select)

    # ---- the screen

    def tick(self):
        if self.exported:
            self.say(self.exported[0], 6)
            self.exported = None
        if self.taking:
            self.brought()
        if self.close_at and time.monotonic() >= self.close_at:
            self.close()

    def state(self):
        p = relink.PICKER
        return ("menu", self.mode, self.pick, self.row, self.message(), self.editing, self.select, self.inst,
                "".join(self.name), self.cursor, self.key, self.sure, len(self.files), self.mode == "import" and (self.browser.at, self.browser.row), p.active, p.pick, len(p.entries),
                self.mode == "settings" and tuple(self.setting(w) for w in SETTINGS))

    def draw(self, screen, what=None):
        screen.fill(BLACK)
        m = self.mode
        if self.picking():
            p = relink.PICKER
            return draw_list(screen, p.title(), [[r[0], "", False] for r in p.entries], p.pick,
                                  foot="A: OPEN / CHOOSE   B: UP")
        if m == "list":
            e = self.e
            items = self.items()
            return draw_list(screen, "MENU" if self.inst else (e.song or "UNTITLED").upper(), [[w, "", gap] for _i, w, gap in items],
                                  min(self.pick, len(items) - 1), foot=self.message())
        if m == "load":
            title = {"open": "OPEN PROJECT", "rename": "RENAME WHICH PROJECT?", "delete": "DELETE WHICH PROJECT?"}[self.load_for]
            rows = [[n, "OPEN" if n == self.e.song else "", False] for n in self.files]
            return draw_list(screen, title, rows, self.row, right=str(len(rows)), foot=self.message() or
                                  "A: %s   B: CANCEL" % self.load_for.upper())
        if m == "import":
            b = self.browser
            return draw_list(screen, b.title().upper(), [[w, "PROJECT" if kind == "project" else "", False] for w, kind, _p in b.rows], b.row,
                                  foot="A: OPEN / IMPORT   B: UP")
        if m == "presets":
            return draw_list(screen, "LOAD PRESET", [[n, "", False] for n in self.files], self.row,
                                  right=str(len(self.files)), foot=self.message() or "A: LOAD IT   B: CANCEL")
        if m == "settings":
            rows = [[w, self.value(w), False] for w in SETTINGS]
            return draw_list(screen, "SETTINGS", rows, self.row, right="< >, A: DONE" if self.editing else "A: CHANGE IT",
                                  foot=self.message() or self.setting(SETTINGS[self.row]), boxed=self.editing)
        if m == "name":
            return self.draw_keys(screen)
        self.draw_ask(screen)

    def draw_ask(self, screen):
        p, m = self.projects, self.mode
        kind = "NOTE" if self.synth_seq() is not None else "STEP"
        if m == "ask_delete":
            title, big, small, yes, no = ("DELETE PROJECT", ["ARE YOU SURE?", self.sure.upper()[:21]], ["IT IS GONE FOR GOOD"],
                                          "START: YES, DELETE IT", "B: NO, KEEP IT")
        elif m == "ask_open":
            title, big, small, yes, no = ("OPEN PROJECT", ["THIS SONG ISN'T SAVED", ("OPEN " + self.sure.upper())[:21]], ["THE UNSAVED SONG IS LOST"],
                                          "START: OPEN IT ANYWAY", "B: NO, SAVE MINE FIRST")
        elif m == "ask_paste":
            title, big, small, yes, no = ("PASTE PATTERN %d?" % (self.clip[1] + 1), ["ONTO PATTERN %d" % (p.seq().current + 1)],
                                          ["IT HAS NOTES OR STEPS:", "PASTING REPLACES THEM"], "START: YES", "B: NO, KEEP IT")
        elif m == "ask_clear":
            title, big, small, yes, no = ("CLEAR PATTERN %d?" % (p.seq().current + 1), ["%d %s ON" % (p.on_count(), kind + ("" if p.on_count() == 1 else "S"))],
                                          ["STEPS, LOCKS, LENGTHS, RATES", "ALL BACK TO A NEW PATTERN"], "START: YES",
                                          "B: NO, KEEP IT")
        else:
            locks, steps = p.lock_count()
            title, big, small, yes, no = ("CLEAR LOCKS?  PATTERN %d" % (p.seq().current + 1),
                                          ["%d LOCK%s" % (locks, "" if locks == 1 else "S")],
                                          ["ON %d %sS" % (steps, kind), "NOTES STAY, SETTINGS RESET"], "START: YES", "B: NO, KEEP IT")
        title_bar(screen, title)
        y = 80
        for line in big:
            _words(screen, 12, y, line[:21], WHITE, 7)
            y += 80
        y += 20
        for line in small:
            _words(screen, 12, y, line[:41], GREY, 4)
            y += 48
        _words(screen, 12, 640, yes, WHITE, 3)
        _words(screen, 12, 690, no, GREY, 3)

    def draw_keys(self, screen):
        title = {"save": "NAME THIS PROJECT", "rename": "RENAME %s" % self.renaming, "preset": "NAME THIS PRESET",
                 "piece": "NAME THE PIECE"}
        title_bar(screen, title[self.naming].upper())
        name, cur = "".join(self.name), self.cursor
        size = 7 if len(name) <= 23 else 4
        left = 512 - max(len(name), 1) * 6 * size // 2
        _words(screen, left, 108, name, WHITE, size)
        screen.fill(WHITE, (left + cur * 6 * size - size, 108 + 9 * size, 6 * size, size))
        if self.message():
            _words(screen, 12, 196, self.message()[:56], WHITE, 3)
        for r, keys in enumerate(KEYS):
            for c, ch in enumerate(keys):
                box = pygame.Rect(17 + c * 100, 252 + r * 90, 90, 80)
                here = (r, c) == self.key
                if here:
                    screen.fill(WHITE, box)
                _words(screen, box.centerx - 15, box.centery - 21, ch, BLACK if here else WHITE, 6)
        for c, words in enumerate(BOTTOM):
            box = pygame.Rect(c * 256, 642, 256, 60)
            here = (len(KEYS), c) == self.key
            if here:
                screen.fill(WHITE, box)
            _words(screen, box.centerx - len(words) * 12 + 2, box.centery - 14, words, BLACK if here else WHITE)


def _to_card():
    """Exports end up in the card's top folder, "exports", where they are easy to find from a computer."""
    import audio
    inside, outside = os.path.join(audio.DATA, "exports"), os.environ.get("CONSOLE_EXPORTS", "/userdata/exports")
    for name in os.listdir(inside) if os.path.isdir(inside) else []:
        src, to = os.path.join(inside, name), os.path.join(outside, name)
        os.makedirs(to, exist_ok=True)
        for f in os.listdir(src):
            shutil.move(os.path.join(src, f), os.path.join(to, f))       # (the phone's folder is on another disk)
        os.rmdir(src)
