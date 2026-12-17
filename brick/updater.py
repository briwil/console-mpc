"""Update Console, from the Brick's Ports menu: fetches the newest Brick files and says how it went on screen."""
import os
import subprocess

import pygame

B = os.environ.get("CONSOLE_HOME", "/userdata/console-brick")
REPO = "briwil/console-mpc"


def main():
    pygame.display.init()
    pygame.font.init()
    screen = pygame.display.set_mode((1024, 768), pygame.FULLSCREEN)
    big, small = pygame.font.Font(None, 96), pygame.font.Font(None, 48)

    def show(title, line="", colour=(255, 255, 255)):
        pygame.event.pump()
        screen.fill((0, 0, 0))
        for font, words, y, c in ((big, title, 330, colour), (small, line, 430, (143, 166, 124))):
            img = font.render(words[:44], True, c)
            screen.blit(img, img.get_rect(center=(512, y)))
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
        show("Updated", "opening Console..." if os.environ.get("CONSOLE_REOPEN") else "open Console from the Ports menu", (168, 198, 144))
    else:
        show("Update failed", said[-1] if said else "is the Wi-Fi on?", (232, 185, 35))     # (reopens all the same)
    pygame.time.wait(5000)


if __name__ == "__main__":
    main()
