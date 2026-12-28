"""Console, made for the TrimUI Brick: one program that makes the sound, reads the buttons and draws the screen.
(run.sh starts it.) MENU asks to quit."""
import faulthandler
import os
import signal
import subprocess
import sys
import time
import traceback

faulthandler.enable(all_threads=True)
sys.path.append("/userdata/console-libs")

import sound                      # noqa: E402

A, B, X, Y, L1, R1, MENU, START, SELECT = 5, 4, 6, 7, 8, 9, 12, 13, 14
PAGE_BUTTONS = {A: "a", B: "b", X: "x", Y: "y", L1: "l1", R1: "r1"}
WHITE, GREY = (235, 235, 235), (150, 150, 150)


def volume_asker():
    """A little helper, started before the sound is, that asks the system for the volume: once the sound runs, no more
    programs are started (it hung the Brick)."""
    script = ("while read x; do v=$(knulli-audio getSystemVolume 2>/dev/null || batocera-audio getSystemVolume 2>/dev/null); "
              "echo ${v:-x}; done")
    try:
        p = subprocess.Popen(["sh", "-c", script], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    except OSError:
        return lambda: None

    def ask():
        try:
            p.stdin.write("\n")
            p.stdin.flush()
            return max(0, min(100, int(p.stdout.readline().split()[0])))
        except (OSError, ValueError, IndexError):
            return None
    return ask


class App:
    def __init__(self, screen, snd):
        import songpage
        self.screen, self.sound = screen, snd
        self.page = songpage.SongPage(snd)
        self.select = False
        self.asking_quit = False
        self.quit = False
        self.held, self.again = (0, 0), 0.0

    def button(self, b, down):
        if b == MENU:
            if down:
                self.asking_quit = not self.asking_quit
            return
        if self.asking_quit:
            if down and b == A:
                self.quit = True
            elif down and b == B:
                self.asking_quit = False
            return
        if b == SELECT:
            self.select = down
        elif b == START:
            if down:
                self.sound.stop() if self.sound.playing else self.sound.play()
        elif b in PAGE_BUTTONS:
            self.page.button(PAGE_BUTTONS[b], down)

    def dpad(self, x, y, repeat=False):
        if not self.asking_quit and (x or y):
            self.page.move(x, y, self.select, repeat)

    def hat(self, x, y):
        self.held, self.again = (x, y), time.time() + 0.35
        self.dpad(x, y)

    def frame(self):
        """Once round the loop, apart from the buttons: the song moves on, and what there is to draw."""
        if self.held != (0, 0) and time.time() > self.again:
            self.again = time.time() + 0.09
            self.dpad(*self.held, repeat=True)
        self.sound.song.tick()
        import bounce
        bounce.tick(self.sound)
        self.sound.tick()
        return ("quit",) if self.asking_quit else self.page.state()

    def draw(self, what):
        import draw
        if what == ("quit",):
            draw.message(self.screen, [("QUIT CONSOLE?", WHITE, 3), ("A: QUIT", WHITE, 3), ("B: NEVER MIND", GREY, 3)], 300)
        else:
            self.page.draw(self.screen, what)


def main():
    import pygame
    import volume
    ask_volume = volume_asker()
    sound.copy_song()
    sound.prepare()
    volume.ask = ask_volume
    pygame.display.init()
    pygame.joystick.init()
    pygame.font.init()
    screen = pygame.display.set_mode((1024, 768), pygame.FULLSCREEN)
    import draw
    draw.message(screen, [("CONSOLE IS STARTING", WHITE, 5)])
    pygame.display.flip()
    pads = [pygame.joystick.Joystick(i) for i in range(pygame.joystick.get_count())]
    stopping = []
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stopping.append(1))
    snd = sound.Sound()
    import song
    snd.song = song.Song(snd)
    app = App(screen, snd)
    volume.install()
    volume.start()
    stick, shown, redraw = [0, 0], None, 0.0
    try:
        while not (app.quit or stopping):
            volume.tick()
            for ev in pygame.event.get():
                try:
                    if ev.type == pygame.JOYDEVICEADDED:
                        pads.append(pygame.joystick.Joystick(ev.device_index))
                    elif ev.type in (pygame.JOYBUTTONDOWN, pygame.JOYBUTTONUP):
                        app.button(ev.button, ev.type == pygame.JOYBUTTONDOWN)
                    elif ev.type == pygame.JOYHATMOTION:
                        app.hat(*ev.value)
                    elif ev.type == pygame.JOYAXISMOTION and ev.axis < 2:
                        way = (ev.value > 0.5) - (ev.value < -0.5)
                        way = -way if ev.axis == 1 else way
                        if way != stick[ev.axis]:
                            stick[ev.axis] = way
                            app.hat(*stick)
                except Exception:                     # noqa: BLE001 (a fault in one press never takes the sound down)
                    print(traceback.format_exc(), flush=True)
            try:
                what = app.frame()
                if what != shown or time.time() > redraw:
                    shown, redraw = what, time.time() + 0.5
                    app.draw(what)
                    pygame.display.flip()
            except Exception:                         # noqa: BLE001
                print(traceback.format_exc(), flush=True)
                time.sleep(0.5)
            pygame.time.wait(8 if snd.playing else 20)
    finally:
        draw.message(screen, [("CONSOLE IS CLOSING", WHITE, 5)])
        pygame.display.flip()
        snd.close()


if __name__ == "__main__":
    main()
