"""Update Console, from the Brick's Ports menu: fetches the newest Brick files and says how it went on screen."""
import os
import signal
import subprocess
import sys
import threading

# numpy lives in console-libs, and pygame looks for it the moment it is imported (surfarray): the path has to be there first
sys.path.append("/userdata/console-libs")

import pygame

B = os.environ.get("CONSOLE_HOME", "/userdata/console-brick")
REPO = "briwil/console-mpc"


# the whole repository as a zip, and update.sh reading its files from that instead of from the net
ZIP = ("rm -rf /tmp/console-zip && mkdir /tmp/console-zip && cd /tmp/console-zip && echo getting the zip && "
       "curl -fsSL --connect-timeout 10 --retry 2 --max-time 180 https://github.com/%s/archive/%s.zip -o c.zip && "
       "python3 -m zipfile -e c.zip . && D=$(echo /tmp/console-zip/*/) && "
       "sed \"s#https://raw.githubusercontent.com/%s/\\${1:-main}#file://${D%%/}#g\" ${D}brick/update.sh > u.sh && sh u.sh")


def main():
    pygame.display.init()
    pygame.font.init()
    screen = pygame.display.set_mode((1024, 768), pygame.FULLSCREEN)
    try:                                  # the menu's black and white, with its letters
        # the letters need numpy, which lives here and is only on the path when run.sh starts Console
        sys.path.append("/userdata/console-libs")
        import draw as letters
        from menuview import title_bar

        def draw(title, line):
            title_bar(screen, "UPDATE CONSOLE")
            for words, y, size in ((title, 320, 7), (line, 420, 4)):
                words = words[:1024 // (6 * size)]
                letters._words(screen, 512 - letters.cw(screen, 0, 0, words, 0, 8, size, draw=False) // 2, y, words, letters.MENU_WHITE, size)
            if title.startswith("Updating"):
                letters._words(screen, 12, 730, "B / MENU: CANCEL", (150, 150, 150), 2)
        letters._words(screen, 0, 0, " ", (0, 0, 0))     # (its letters load now, before any update)
    except Exception as ex:               # noqa: BLE001 (updating is how a broken copy gets mended: never stop here)
        print("plain letters:", ex)
        try:                              # (why, for whoever looks: next to the update log)
            import traceback
            with open(os.path.join(B, "updater-error.txt"), "w") as fh:
                fh.write(traceback.format_exc())
        except OSError:
            pass
        big, small = pygame.font.Font(None, 96), pygame.font.Font(None, 48)

        def draw(title, line):
            for font, words, y in ((big, title, 330), (small, line, 430)):
                img = font.render(words[:44], True, (235, 235, 235))
                screen.blit(img, img.get_rect(center=(512, y)))

    def show(title, line=""):
        pygame.event.pump()
        screen.fill((0, 0, 0))
        draw(title, line)
        pygame.display.flip()

    pygame.joystick.init()
    pads = [pygame.joystick.Joystick(i) for i in range(pygame.joystick.get_count())]
    for pad in pads:
        pad.init()
    show("Updating Console", "checking...")
    said = []
    cancelled = []
    with open(os.path.join(B, "update.log"), "w") as log:
        def run(command):
            p = subprocess.Popen(command, shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                 start_new_session=True)

            def read():                   # (the lines come in on their own, so the screen can listen for B / MENU meanwhile)
                for line in p.stdout:
                    log.write(line)
                    log.flush()
                    said.append(line.strip())

            reader = threading.Thread(target=read, daemon=True)
            reader.start()
            shown = None
            while p.poll() is None:
                for e in pygame.event.get():
                    if (e.type == pygame.JOYBUTTONDOWN and e.button in (4, 12)) or \
                            (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE):
                        cancelled.append(1)
                        try:
                            os.killpg(p.pid, signal.SIGKILL)
                        except OSError:
                            pass
                        return False
                last = next((w for w in reversed(list(said)) if w.startswith("getting ")), None)
                if last != shown and last:
                    shown = last
                    show("Updating Console", last)
                pygame.time.wait(50)
            reader.join(2)
            return p.returncode == 0

        # the newest commit's own address: the "main" one can be a few minutes behind
        try:
            sha = subprocess.check_output(["curl", "-fsSL", "--max-time", "30", "-H", "Accept: application/vnd.github.sha",
                                           "https://api.github.com/repos/%s/commits/main" % REPO], text=True).strip()
        except (OSError, subprocess.CalledProcessError):
            sha = "main"
        get = "https://raw.githubusercontent.com/%s/%s/brick/update.sh" % (REPO, sha)
        ok = run("curl -fsSL --connect-timeout 10 --retry 2 --max-time 40 %s -o /tmp/console-update.sh && sh /tmp/console-update.sh %s" % (get, sha))
        if not ok and not cancelled:      # (that server can turn a network away: the same files in a zip come from another)
            said.append("getting the zip")
            ok = run(ZIP % (REPO, sha, REPO))
    if cancelled:
        show("Cancelled")
    elif ok:
        show("Updated", "opening Console..." if os.environ.get("CONSOLE_REOPEN") else "open Console from the Ports menu")
    else:
        show("Update failed", said[-1] if said else "is the Wi-Fi on?")     # (reopens all the same)
    pygame.time.wait(5000)


if __name__ == "__main__":
    main()
