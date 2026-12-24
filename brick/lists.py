"""The menus and lists, in the same letters at half the size. Console's own list pages only say what is on them
(/tmp/console-list.json) and leave a mark on the Move's screen; the viewer (rollview.draw_list) draws them.
Also puts the instrument menu in order: project, presets, pattern, then settings and update."""
import gc
import json
import os
import sys
import time

LIST = "/tmp/console-list.json"
MARK = (1, 0, 1, 1, 0, 0, 1, 0) * 4                  # along the top of the Move's screen: "the list is in the file"
_said = [None]


def say(f, title, rows, pick, right="", foot="", boxed=False):
    """rows: [words, value, a gap above it]"""
    text = json.dumps({"title": title, "right": right, "rows": rows, "pick": pick, "foot": foot, "boxed": boxed})
    if text != _said[0]:
        _said[0] = text
        with open(LIST + ".new", "w") as fh:
            fh.write(text)
        os.replace(LIST + ".new", LIST)
    f.clear()
    f.px[0, :len(MARK)] = MARK


def ask(f, title, big, small, yes, no):
    """An "are you sure?": a title, the facts in big letters, the small print, and what each button does (its own name)."""
    text = json.dumps({"ask": 1, "title": title, "big": big, "small": small, "yes": yes, "no": no})
    if text != _said[0]:
        _said[0] = text
        with open(LIST + ".new", "w") as fh:
            fh.write(text)
        os.replace(LIST + ".new", LIST)
    f.clear()
    f.px[0, :len(MARK)] = MARK


def _wait(name, what):
    while not hasattr(sys.modules.get(name), what):
        time.sleep(0.01)
    return sys.modules[name]


def install():
    menu = _wait("menu", "Menu")
    kitmenu = _wait("kitmenu", "KitMenu")
    pages = _wait("pages", "text_page")
    _wait("pages", "menu_list_page")
    _scale(menu)
    _order(menu, kitmenu)
    _pages(menu, kitmenu, pages)


def _scale(menu):
    """SETTINGS > KEY and SCALE: of the synth you're on (the notes its pads, buttons and sequencer use)."""
    import notes
    rows = ("KEY", "SCALE")
    at = menu.SETTINGS.index("TRIPLETS") + 1 if "TRIPLETS" in menu.SETTINGS else len(menu.SETTINGS)
    menu.SETTINGS[at:at] = rows
    menu.LABELS.update(KEY="KEY", SCALE="SCALE")
    M = menu.Menu
    change, text, key = M.change, M.setting_text, M.settings_key

    def synth(m):
        e = m.engine
        mid = e.slots[e.slot] if e and e.slot is not None else None
        return e.seqs.get(mid) if mid and e.is_synth(mid) else None

    def brick_change(self, delta, fine=False):
        what = menu.SETTINGS[self.row]
        if what not in rows:
            return change(self, delta, fine)
        seq = synth(self)
        if seq is None:
            return self.say("PICK A SYNTH FIRST")
        if what == "KEY":
            seq.set_scale(root=seq.root + (1 if delta > 0 else -1))
        else:
            seq.set_scale(scale=(seq.scale + (1 if delta > 0 else -1)) % len(notes.SCALES))   # (round and round)
        self.engine.seq_changed()
        self.msg = ""

    def brick_text(self, what):
        if what not in rows:
            return text(self, what)
        seq = synth(self)
        if seq is None:
            return "SYNTHS"
        return notes.NAMES[seq.root] if what == "KEY" else notes.SCALES[seq.scale][0]

    def brick_key(self, name):
        if name in menu.CONFIRM and menu.SETTINGS[self.row] in rows:
            self.editing = not self.editing
            return
        key(self, name)

    M.change, M.setting_text, M.settings_key = brick_change, brick_text, brick_key


def _order(menu, kitmenu):
    kitmenu.MAIN.extend((("EXPORT", "menu_export"), ("UPDATE", "menu_update")))
    kitmenu.MAIN_TEXTS["EXPORT"] = "EXPORT SONG"
    kitmenu.MAIN_TEXTS["UPDATE"] = "UPDATE CONSOLE"
    kitmenu.ALL = len(kitmenu.ITEMS) + len(kitmenu.MAIN)
    at = {("item", w): i for i, (w, _) in enumerate(kitmenu.ITEMS)}
    at.update({("main", w): len(kitmenu.ITEMS) + i for i, (w, _) in enumerate(kitmenu.MAIN)})
    order = [at["main", w] for w in ("NEW", "SAVE", "LOAD")] + \
            [at["item", w] for w in ("SAVE", "LOAD", "COPY", "PASTE", "CLEAR_ALL", "CLEAR")] + \
            [at["main", w] for w in ("SETTINGS", "EXPORT", "UPDATE")]                 # (DRUM MACHINE isn't shown)
    kitmenu.ORDER = order
    kitmenu.GAPS = {at["item", "SAVE"], at["item", "COPY"], at["main", "SETTINGS"]}
    # Console (console/move/app.py) puts its own turn on the menu it makes, so ours goes on that one, after it
    k = None
    while k is None:
        time.sleep(0.05)
        k = next((o for o in gc.get_objects() if type(o).__name__ == "KitMenu" and "show" in vars(o)), None)
    turn = k.turn

    def brick_turn(delta):
        if k.mode != "list":
            return turn(delta)
        here = order.index(k.choice) if k.choice in order else 0
        k.choice = order[max(0, min(len(order) - 1, here + delta))]        # (stops at the ends, as before)
        k.msg = ""

    k.turn, k.choice = brick_turn, order[0]


def _pages(menu, kitmenu, pages):
    def shift(T):
        return bool(getattr(T, "shift_held", lambda: False)())

    def project_list(f, m, T):
        s = shift(T)
        words = {"NEW": "DELETE PROJECT" if s else "NEW PROJECT", "SAVE": "RENAME PROJECT" if s else "SAVE PROJECT",
                 "LOAD": "LOAD PROJECT", "SETTINGS": "SETTINGS", "EXPORT": "EXPORT SONG", "UPDATE": "UPDATE CONSOLE"}
        e = m.engine
        say(f, (e.song or "UNTITLED") if e else "DEMO", [[words[w], "", w == "SETTINGS"] for w, _ in menu.ITEMS],
            m.choice, foot=str(getattr(m, "msg", "") or ""))

    def instrument_list(f, k):
        words = {("item", i): kitmenu.TEXTS[w] for i, (w, _) in enumerate(kitmenu.ITEMS)}
        n = len(kitmenu.ITEMS)
        words.update({("main", n + i): kitmenu.MAIN_TEXTS[w] for i, (w, _) in enumerate(kitmenu.MAIN)})
        rows = [[words["item" if i < n else "main", i].upper(), "", i in kitmenu.GAPS] for i in kitmenu.ORDER]
        say(f, "MENU", rows, kitmenu.ORDER.index(k.choice) if k.choice in kitmenu.ORDER else 0,
            foot=str(getattr(k, "msg", "") or ""))

    def preset_list(f, k):
        say(f, "LOAD PRESET", [[str(n), "", False] for n in k.kits], k.pick, right=str(len(k.kits)),
            foot=str(getattr(k, "msg", "") or "") or "A: LOAD IT   B: CANCEL")

    def project_files(f, m):
        if m.confirm and m.confirm[0] == "open":                          # opening another song over an unsaved one
            return ask(f, "OPEN PROJECT", ["THIS SONG ISN'T SAVED", ("OPEN " + str(m.confirm[1]).upper())[:21]],
                       ["THE UNSAVED SONG IS LOST"], "START: OPEN IT ANYWAY", "B: NO, SAVE MINE FIRST")
        if m.confirm and m.confirm[0] == "delete":
            return ask(f, "DELETE PROJECT", ["ARE YOU SURE?", str(m.confirm[1]).upper()[:21]],
                       ["IT IS GONE FOR GOOD"], "START: YES, DELETE IT", "B: NO, KEEP IT")
        renaming, deleting = getattr(m, "rename_pick", False), getattr(m, "deleting", False)
        rows = [[s, "OPEN" if m.engine and s == m.engine.song else "", False] for s in m.songs]
        say(f, "RENAME WHICH PROJECT?" if renaming else "DELETE WHICH PROJECT?" if deleting else "OPEN PROJECT",
            rows or [["NO SAVED PROJECTS", "", False]], m.pick, right=str(len(m.songs)),
            foot=str(getattr(m, "msg", "") or "") or
            "A: %s   B: CANCEL" % ("RENAME" if renaming else "DELETE" if deleting else "OPEN"))

    def settings(f, m):
        names = {"TIMESIG": "TIME SIGNATURE", "FORMAT": "EXPORT FORMAT", "SCREEN": "EXTERNAL SCREEN"}
        rows = [[names.get(w, menu.LABELS.get(w, w)),
                 str(m.setting_text(w) or "").split("  ")[0].split(": ")[0][:14], False] for w in menu.SETTINGS]
        say(f, "SETTINGS", rows, m.row, right="< >, A: DONE" if m.editing else "A: CHANGE IT",
            foot=str(getattr(m, "msg", "") or "") or str(m.setting_text(menu.SETTINGS[m.row]) or ""), boxed=m.editing)

    def samples(f, sb):
        say(f, sb.title(), [[str(r[0]), "", False] for r in sb.entries] or [["EMPTY", "", False]], sb.pick,
            foot="A: CHOOSE" if sb.stage == "which" else "A: OPEN / CHOOSE   B: UP")

    plain_inst_page = pages.inst_page

    def instrument_popup(f, T):                      # CHANGE INSTRUMENT / REMOVE, and show or hide: the same list look
        ip = T.instp
        if ip.mode not in ("menu", "edit"):
            return plain_inst_page(f, T)
        rows = [[str(c[1] if isinstance(c, (tuple, list)) else c).upper(), "", False] for c in ip.choices]
        say(f, ("SHOW OR HIDE" if ip.mode == "edit" else "SLOT %d" % (ip.row + 1)), rows, ip.pick,
            foot="A: TICK / UNTICK   B: BACK" if ip.mode == "edit" else "A: CHOOSE   B: CANCEL")

    def confirm(f, k):                               # clear pattern / clear locks / paste
        import notes as notes_mod
        synth = isinstance(k.seq, notes_mod.NoteSequencer)
        n = k.seq.current + 1
        if k.mode == "clear_all":
            on = k.on_count()
            ask(f, "CLEAR PATTERN %d?" % n, ["%d %s ON" % (on, ("NOTE" if on == 1 else "NOTES") if synth else ("STEP" if on == 1 else "STEPS"))],
                ["STEPS, LOCKS, LENGTHS, RATES", "ALL BACK TO A NEW PATTERN"], "START: YES", "B: NO, KEEP IT")
        elif k.mode == "clear":
            locks, steps = k.lock_count()
            ask(f, "CLEAR LOCKS?  PATTERN %d" % n, ["%d LOCK%s" % (locks, "" if locks == 1 else "S")],
                ["ON %d %s" % (steps, "NOTES" if synth else "STEPS"), "NOTES STAY, SETTINGS RESET"], "START: YES", "B: NO, KEEP IT")
        else:
            ask(f, "PASTE PATTERN %d?" % (k.pattern_clip[1] + 1), ["ONTO PATTERN %d" % n],
                ["IT HAS NOTES OR STEPS:", "PASTING REPLACES THEM"], "START: YES", "B: NO, KEEP IT")

    pages.confirm_page = confirm
    pages.inst_page = instrument_popup
    pages.menu_list_page, pages.kit_list, pages.preset_list = project_list, instrument_list, preset_list
    pages.delete_page, pages.settings_page, pages.sample_page = project_files, settings, samples
