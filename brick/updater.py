"""Update Console, from the Brick's Ports menu: fetches the newest Brick files and says how it went on screen."""
import os
import subprocess
import sys

import pygame

B = os.environ.get("CONSOLE_HOME", "/userdata/console-brick")
REPO = "briwil/console-mpc"


def main():
    pygame.display.init()
    pygame.font.init()
    screen = pygame.display.set_mode((1024, 768), pygame.FULLSCREEN)
    try:                                  # the menu's black and white, with its letters
        # the letters need numpy, which lives here and is only on the path when run.sh starts Console
        sys.path.append("/userdata/console-libs")
        import rollview

        def draw(title, line):
            rollview._title_bar(screen, "UPDATE CONSOLE")
            for words, y, size in ((title, 320, 7), (line, 420, 4)):
                words = words[:1024 // (6 * size)]
                rollview._words(screen, 512 - len(words) * 3 * size, y, words, rollview.MENU_WHITE, size)
        rollview._words(screen, 0, 0, " ", (0, 0, 0))     # (its letters load now, before any update)
    except Exception as ex:               # noqa: BLE001 (updating is how a broken copy gets mended: never stop here)
        print("plain letters:", ex)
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

    show("Updating Console", "checking...")
    said = []
    with open(os.path.join(B, "update.log"), "w") as log:
        def run(command):
            p = subprocess.Popen(command, shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            for line in p.stdout:
                log.write(line)
                log.flush()
                said.append(line.strip())
                if line.startswith("getting "):
                    show("Updating Console", line.strip())
            return p.wait() == 0

        # the newest commit's own address: the "main" one can be a few minutes behind
        try:
            sha = subprocess.check_output(["curl", "-fsSL", "--max-time", "30", "-H", "Accept: application/vnd.github.sha",
                                           "https://api.github.com/repos/%s/commits/main" % REPO], text=True).strip()
        except (OSError, subprocess.CalledProcessError):
            sha = "main"
        get = "https://raw.githubusercontent.com/%s/%s/brick/update.sh" % (REPO, sha)
        ok = run("curl -fsSL --retry 2 --max-time 120 %s -o /tmp/console-update.sh && sh /tmp/console-update.sh %s" % (get, sha))
    if ok:
        show("Updated", "opening Console..." if os.environ.get("CONSOLE_REOPEN") else "open Console from the Ports menu")
    else:
        show("Update failed", said[-1] if said else "is the Wi-Fi on?")     # (reopens all the same)
    pygame.time.wait(5000)


if __name__ == "__main__":
    main()
