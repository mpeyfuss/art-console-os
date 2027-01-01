"""The menu: Art, Games and Meet, and showing the art.

Everything draws straight to the screen, so only one program can have it at a time. The menu
lets go of it while a game or a video runs, and takes it back afterward.
"""

import math
import os
import select
import signal
import socket
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pygame

HERE = Path(__file__).resolve().parent
RUN = Path(os.environ.get("ART_CONSOLE_RUN", "/run/art-console"))
USERDATA = Path(os.environ.get("ART_CONSOLE_USERDATA", "/userdata"))
ART = USERDATA / "roms/art"
GAMES = HERE / "games"
SHOWING = RUN / "showing"  # there while a work is up, so keys.py leaves the screen on for longer
EMPTY = "add-your-art.png"  # what the owner page puts in Art when there's none

SIZE = (720, 480)
PAPER, INK, HIGHLIGHT = (255, 255, 255), (0, 0, 0), (255, 229, 0)
FIGURE = pygame.Rect(280, 23, 418, 350)
ROWS = 10  # in a list
ROW = 35.8
MOST_ZOOM = 4  # stills are kept at up to twice the screen, so they're sharp up to 2
ZOOM_SPEED = 2  # doublings a second
PAN_SPEED = 480  # pixels a second
# What moves a work while it's held: in, out, right, left, down and up. R2 is S and L2 is M.
STEER = (pygame.K_s, pygame.K_m, pygame.K_RIGHT, pygame.K_LEFT, pygame.K_DOWN, pygame.K_UP)
FACES = {
    "display": "HostGrotesk-Display.ttf",
    "bold": "HostGrotesk-SemiBold.ttf",
    "mono": "GeistMono-Regular.ttf",
}


class Item:
    def __init__(self, title, file, image=None, by="", year="", kind="", bluetooth=False):
        self.title, self.file, self.image = title, file, image
        self.by, self.year, self.kind, self.bluetooth = by, year, kind, bluetooth


def read_art():
    try:
        games = ET.parse(ART / "gamelist.xml").getroot().findall("game")
    except (OSError, ET.ParseError) as error:
        print("art:", error, flush=True)
        return []
    found = []
    for game in games:
        file = ART / (game.findtext("path") or "").removeprefix("./")
        if not file.is_file():
            continue
        image = game.findtext("image")
        item = Item(
            game.findtext("name") or file.stem,
            file,
            ART / image.removeprefix("./") if image else None,
            game.findtext("developer") or "",
            (game.findtext("releasedate") or "")[:4],
            game.findtext("genre") or "",
        )
        found.append((game.findtext("sortname") or "~", file.name, item))
    return [item for _, _, item in sorted(found, key=lambda f: f[:2])]


def remove_art(item):
    """Take a work off the console for good, the way the owner page does. Returns whether it did."""
    if (page := str(HERE / "page")) not in sys.path:
        sys.path.append(page)
    try:
        from server import Library, Problem  # only now, because the menu has to start quickly
    except ImportError as error:
        print("remove:", error, flush=True)
        return False
    try:
        Library(USERDATA).remove([item.file.relative_to(ART).as_posix()])
    except Problem:  # The owner page already removed it
        return True
    except (OSError, ET.ParseError) as error:
        print("remove:", error, flush=True)
        return False
    return True


def sections():
    art = read_art()
    count = sum(item.file.name != EMPTY for item in art)
    games = [
        Item("name that xcopy", GAMES / "name that xcopy.pygame", GAMES / "name-that-xcopy/cover.png", "Art Console", "2026", "Game"),
        Item("One Line", GAMES / "one line.pygame", GAMES / "one-line/cover.png", "Art Console", "2026", "Game"),
        Item("Swing", GAMES / "swing.pygame", GAMES / "swing/cover.png", "Art Console", "2026", "Game"),
        Item("Paper Cut", GAMES / "paper cut.pygame", GAMES / "paper-cut/cover.png", "Art Console", "2026", "Game"),
    ]
    meet = [
        Item("Shake hands", GAMES / "shake hands.pygame", GAMES / "meet/cover.png", "Art Console", "2026", "Friends", True),
        Item("Edit", GAMES / "edit.pygame", GAMES / "meet/you.png", "Art Console", "2026", "Portrait"),
    ]
    games = [g for g in games if g.file.is_file()]
    meet = [m for m in meet if m.file.is_file()]
    return [
        ("Art", art, f"{count} work{'' if count == 1 else 's'}"),
        ("Games", games, f"{len(games)} game{'' if len(games) == 1 else 's'}"),
        ("Meet", meet, ""),
    ]


def battery():
    """How full it is, and whether it's charging."""
    for folder in Path("/sys/class/power_supply").glob("*"):
        try:
            return int((folder / "capacity").read_text()), (folder / "status").read_text().strip() == "Charging"
        except (OSError, ValueError):
            continue
    return None, False


class View:
    """How far into a work the screen is, and where. size is the work's, in any unit."""

    def __init__(self, size):
        k = min(SIZE[0] / size[0], SIZE[1] / size[1])
        self.fit = (size[0] * k, size[1] * k)
        self.reset()

    def reset(self):
        self.zoom = 1.0
        self.at = (0.0, 0.0)  # the middle of the screen, from the work's middle, as a part of its size

    def size(self):
        return self.fit[0] * self.zoom, self.fit[1] * self.zoom

    def room(self):
        """How far it can go from the middle each way. None if all of it fits."""
        return [max(0, size - screen) / 2 / size for size, screen in zip(self.size(), SIZE)]

    def move(self, held, seconds):
        """held is whether each button in STEER is. Returns whether that changed anything."""
        before = self.zoom, self.at
        closer, right, down = (a - b for a, b in zip(held[::2], held[1::2]))
        self.zoom = min(max(self.zoom * 2 ** (closer * ZOOM_SPEED * seconds), 1.0), MOST_ZOOM)
        self.at = tuple(
            min(max(at + step * PAN_SPEED * seconds / size, -room), room)
            for at, step, size, room in zip(self.at, (right, down), self.size(), self.room())
        )
        return (self.zoom, self.at) != before

    def for_mpv(self):
        """The same, as mpv's commands. Its align goes from -1 to 1, from one edge to the other."""
        x, y = (at / room if room else 0 for at, room in zip(self.at, self.room()))
        return f"set video-zoom {math.log2(self.zoom):.4f}; set video-align-x {x:.4f}; set video-align-y {y:.4f}"


class Screen:
    def __init__(self):
        self.fonts, self.pictures = {}, {}
        self.open()

    def open(self):
        pygame.display.init()
        for _ in range(20):  # the last program can take a moment to let go
            try:
                self.surface = pygame.display.set_mode(SIZE, pygame.FULLSCREEN | pygame.SCALED)
                break
            except pygame.error as error:
                print("screen:", error, flush=True)
                time.sleep(0.25)
        else:
            raise SystemExit("couldn't open the screen")
        pygame.mouse.set_visible(False)

    def close(self):
        """Let go of the screen."""
        self.leave(self.surface)
        # A drawing surface that isn't the screen's, to draw what comes next on
        self.surface = pygame.Surface(SIZE, 0, 32)
        pygame.display.quit()

    def leave(self, surface):
        """The system's own screen shows whenever no program has it, so put this picture there
        instead of the startup logo."""
        try:
            size = Path("/sys/class/graphics/fb0/virtual_size").read_text().strip()
            if size == "%d,%d" % SIZE:
                Path("/dev/fb0").write_bytes(pygame.image.tobytes(surface, "BGRA"))
        except OSError as error:
            print("base screen:", error, flush=True)

    def text(self, words, face, px, x, y, right=False, width=None):
        """y is the middle of the line."""
        if (face, px) not in self.fonts:
            self.fonts[face, px] = pygame.font.Font(str(HERE / "fonts" / FACES[face]), px)
        image = self.fonts[face, px].render(words, True, INK)
        area = pygame.Rect(0, 0, min(image.get_width(), width or SIZE[0]), image.get_height())
        self.surface.blit(image, (x - area.w if right else x, round(y - area.h / 2)), area)

    def rule(self, x, y, w, h):
        pygame.draw.rect(self.surface, INK, (x, y, w, h))

    def sheet(self):
        self.surface.fill(PAPER)
        pygame.draw.rect(self.surface, INK, (8, 8, 704, 464), 2)

    def picture(self, file, size):
        """The picture, fitted to that size, or as it is for None. None if it can't be read.
        Keeps the last few."""
        try:
            key = (file, file.stat().st_mtime_ns, size)
            if key not in self.pictures:
                image = pygame.image.load(str(file))
                if image.get_bitsize() < 24:  # which can't be scaled smoothly
                    # Not convert_alpha(), which needs the screen
                    deep = pygame.Surface(image.get_size(), pygame.SRCALPHA, 32)
                    deep.blit(image, (0, 0))
                    image = deep
                if size:
                    k = min(size[0] / image.get_width(), size[1] / image.get_height())
                    new = (max(1, round(image.get_width() * k)), max(1, round(image.get_height() * k)))
                    if new != image.get_size():
                        image = pygame.transform.smoothscale(image, new)
                while len(self.pictures) >= 6:
                    self.pictures.pop(next(iter(self.pictures)))
                self.pictures[key] = image
            return self.pictures[key]
        except (OSError, pygame.error, AttributeError) as error:
            print(f"{file}: {error}", flush=True)
            return None

    def show(self):
        pygame.display.flip()


class Reload:
    """The owner page asks for this after changing the art. page/server.py has the address."""

    def __init__(self):
        self.wanted = threading.Event()
        wanted = self.wanted

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                wanted.set()
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args):
                pass

        try:
            threading.Thread(target=HTTPServer(("127.0.0.1", 1234), Handler).serve_forever, daemon=True).start()
        except OSError as error:
            print("reload:", error, flush=True)


class Menu:
    def __init__(self):
        pygame.font.init()
        self.screen = Screen()
        self.sections, self.section, self.at = sections(), 0, [0, 0, 0]
        self.inside = False
        self.removing = None  # the work it's asking about
        self.failed = False
        self.reload = Reload()
        self.power = battery()
        self.bluetooth_off = None  # turning it off, which takes a moment
        SHOWING.unlink(missing_ok=True)

    # -- drawing

    def draw(self):
        (self.draw_list if self.inside else self.draw_home)()
        self.screen.show()

    def draw_home(self):
        s = self.screen
        s.sheet()
        s.text("Art", "display", 144, 22, 80)
        s.text("Console", "display", 144, 22, 200)
        level, charging = self.power
        if level is not None:
            s.text(f"{'+' if charging else ''}{level}%", "mono", 26, 698, 273, right=True)
        s.rule(8, 296, 704, 2)
        for i, (name, _, count) in enumerate(self.sections):
            y = 298 + 43 * i
            if i == self.section:
                pygame.draw.rect(s.surface, HIGHLIGHT, (10, y, 700, 41))
            s.text(name, "bold", 31, 22, y + 21)
            s.text(count, "mono", 26, 698, y + 21, right=True)
            s.rule(10, y + 41, 700, 2)

    def draw_list(self):
        s = self.screen
        name, items, _ = self.sections[self.section]
        at = self.at[self.section]
        s.sheet()
        for x, y, w, h in ((264, 8, 2, 416), (8, 62, 256, 2), (264, 388, 448, 2), (8, 422, 704, 2)):
            s.rule(x, y, w, h)
        for x, y, w, h in ((488, 8, 2, 12), (488, 376, 2, 12), (264, 197, 12, 2), (700, 197, 12, 2)):
            s.rule(x, y, w, h)
        s.rule(396, 424, 2, 48)
        s.rule(496, 424, 2, 48)
        s.text(name, "display", 47, 20, 37)
        if self.can_remove():
            s.text("X  Remove", "bold", 20, 250, 38, right=True)
        first = min(max(0, at - ROWS // 2), max(0, len(items) - ROWS))
        for row, item in enumerate(items[first : first + ROWS]):
            y = 64 + round(ROW * row)
            if first + row == at:
                pygame.draw.rect(s.surface, HIGHLIGHT, (10, y, 254, 36))
            s.text(item.title, "bold", 26, 20, y + 18, width=242)
        if not items:
            return
        item = items[at]
        image = s.picture(item.image, FIGURE.size) if item.image else None
        if image:
            s.surface.blit(image, image.get_rect(center=FIGURE.center))
        if self.removing:
            pygame.draw.rect(s.surface, HIGHLIGHT, (266, 390, 444, 32))
            s.text("Couldn't remove it. Try again?" if self.failed else "Remove it for good?", "bold", 24, 278, 406)
            pygame.draw.rect(s.surface, PAPER, (10, 424, 700, 46))
            s.rule(359, 424, 2, 48)
            s.text("A   Remove", "bold", 24, 20, 448)
            s.text("B   Keep", "bold", 24, 373, 448)
            return
        s.text(item.title, "mono", 23, 278, 406, width=424)
        s.text(item.by, "mono", 23, 20, 448, width=370)
        s.text(item.year, "mono", 23, 408, 448, width=86)
        s.text(item.kind, "mono", 23, 508, 448, width=196)

    # -- opening things

    def lend_screen(self, command, wait):
        """Run a program that needs the screen. wait gets it, and returns once it has ended."""
        self.screen.close()
        env = os.environ | {"PYTHONDONTWRITEBYTECODE": "1"}
        try:
            with open("/var/log/app.log" if os.geteuid() == 0 else os.devnull, "w") as log:
                app = subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
                (RUN / "app.pid").write_text(str(app.pid))
                try:
                    return wait(app)
                finally:
                    if app.poll() is None:
                        app.terminate()
                    try:
                        app.wait(5)
                    except subprocess.TimeoutExpired:
                        app.kill()
                        app.wait()
                    (RUN / "app.pid").unlink(missing_ok=True)
        except OSError as error:
            print(f"{command[0]}: {error}", flush=True)
        finally:
            self.screen.open()
            pygame.event.clear()

    def play(self, item):
        if item.bluetooth:
            if self.bluetooth_off:
                self.bluetooth_off.wait()
            subprocess.run(["/usr/sbin/bluetooth", "on"], check=False, stdout=subprocess.DEVNULL)
        try:
            self.lend_screen([sys.executable, str(item.file)], lambda app: app.wait())
            self.refresh()  # A game can add a drawing to Art.
        finally:
            if item.bluetooth:
                self.bluetooth_off = subprocess.Popen(["/usr/sbin/bluetooth", "off"], stdout=subprocess.DEVNULL)

    def look(self):
        """Show the works full screen. Left and right go through them, and B goes back. R2 and L2
        zoom in and out. While zoomed in, the arrows move around, and B shows all of it again."""
        items = self.sections[self.section][1]
        SHOWING.touch()
        try:
            while True:
                at = self.at[self.section]
                step = (self.watch if items[at].file.suffix == ".mp4" else self.see)(items[at])
                if not step:
                    return
                self.at[self.section] = (at + step) % len(items)
        finally:
            SHOWING.unlink(missing_ok=True)

    def draw_work(self, item):
        """The work on black. For a video, how it starts. Returns a view of all of it."""
        s = self.screen
        s.surface.fill(INK)
        file = item.image if item.file.suffix == ".mp4" else item.file
        image = s.picture(file, SIZE) if file else None
        if image:
            s.surface.blit(image, image.get_rect(center=(360, 240)))
        return View(image.get_size() if image else SIZE)

    def draw_part(self, item, view):
        """The part of a still that's in view, from the file's own pixels."""
        s = self.screen
        image = s.picture(item.file, None) if view.zoom > 1 else None
        if not image:
            self.draw_work(item)
            return
        parts, sizes, corners = [], [], []
        for pixels, size, at, screen in zip(image.get_size(), view.size(), view.at, SIZE):
            k = size / pixels
            corner = screen / 2 - (0.5 + at) * size  # where the whole work would start
            first = max(0, math.floor(-corner / k))
            last = min(pixels, math.ceil((screen - corner) / k))
            parts.append((first, last - first))
            start = round(corner + first * k)
            corners.append(start)
            sizes.append(max(1, round(corner + last * k) - start))
        part = image.subsurface((parts[0][0], parts[1][0], parts[0][1], parts[1][1]))
        s.surface.fill(INK)
        s.surface.blit(pygame.transform.smoothscale(part, sizes), corners)

    def see(self, item):
        view = self.draw_work(item)
        self.screen.show()
        clock, moving = pygame.time.Clock(), False
        while True:
            for event in pygame.event.get() if moving else [pygame.event.wait()]:
                if event.type == pygame.QUIT:
                    raise SystemExit
                if event.type != pygame.KEYDOWN:
                    continue
                if event.key == pygame.K_r:
                    return 1
                if event.key == pygame.K_l:
                    return -1
                if event.key in (pygame.K_b, pygame.K_ESCAPE):
                    if view.zoom == 1:
                        return 0
                    view.reset()
                    self.draw_work(item)
                    self.screen.show()
                elif view.zoom > 1 or moving:  # moving, in case it just zoomed out with an arrow held
                    continue
                elif event.key in (pygame.K_RIGHT, pygame.K_DOWN):
                    return 1
                elif event.key in (pygame.K_LEFT, pygame.K_UP):
                    return -1
            pressed = pygame.key.get_pressed()
            held = [pressed[key] for key in STEER]
            if not any(held):
                moving = False
                continue
            # The time since the last step, but not since before the button, or while a file is read
            seconds = clock.tick(60) / 1000
            if view.move(held, min(seconds, 0.05) if moving else 1 / 60):
                self.draw_part(item, view)
                self.screen.show()
            moving = True

    def watch(self, item):
        """A video, played by mpv. mpv can't see the buttons, so this reads them for it."""
        control = RUN / "mpv"
        control.unlink(missing_ok=True)
        command = [
            "mpv", "--no-config", "--vo=gpu", "--gpu-context=drm", "--profile=fast", "--hwdec=no",
            "--loop-file=inf", "--osd-level=0", "--no-input-terminal", "--no-input-default-bindings",
            "--video-recenter=yes", "--background-color=#000000", "--msg-level=all=warn,vo=info",
            f"--input-ipc-server={control}", "--", str(item.file),
        ]  # fmt: skip

        def buttons(app):
            from evdev import InputDevice, ecodes

            keyboard = InputDevice((RUN / "keyboard").read_text())
            steps = {ecodes.KEY_R: 1, ecodes.KEY_L: -1}
            arrows = {ecodes.KEY_RIGHT: 1, ecodes.KEY_DOWN: 1, ecodes.KEY_LEFT: -1, ecodes.KEY_UP: -1}
            steer = [ecodes.KEY_S, ecodes.KEY_M, ecodes.KEY_RIGHT, ecodes.KEY_LEFT, ecodes.KEY_DOWN, ecodes.KEY_UP]
            shown, then, moving = view.for_mpv(), 0, False
            while app.poll() is None:
                # Often while something is moving, or mpv wasn't ready to hear about it
                wait = 1 / 30 if moving or view.for_mpv() != shown else 0.25
                ready = select.select([keyboard], [], [], wait)[0]
                for event in keyboard.read() if ready else ():
                    if event.type != ecodes.EV_KEY or event.value != 1:
                        continue
                    step = steps.get(event.code)
                    if view.zoom == 1:
                        step = arrows.get(event.code, step)
                    if event.code == ecodes.KEY_B:
                        if view.zoom == 1:
                            step = 0
                        view.reset()
                    if step is not None:
                        self.draw_after(step)
                        return step
                    if event.code == ecodes.KEY_A:
                        self.tell(control, "cycle pause")
                down, now = keyboard.active_keys(), time.monotonic()
                held = [key in down for key in steer]
                if any(held):
                    view.move(held, min(now - then, 0.1) if moving else 1 / 30)
                moving, then = any(held), now
                if (wanted := view.for_mpv()) != shown and self.tell(control, wanted):
                    shown = wanted
            return 0

        view = self.draw_work(item)
        self.screen.show()
        return self.lend_screen(command, buttons) or 0

    def draw_after(self, step):
        """What comes after a video, on the system's screen, which shows for a moment as it ends."""
        if step:
            items = self.sections[self.section][1]
            self.draw_work(items[(self.at[self.section] + step) % len(items)])
        else:
            self.draw_list()
        self.screen.leave(self.screen.surface)

    def tell(self, control, commands):
        """Have mpv do this. Returns whether it has, because it takes a moment to start."""
        try:
            with socket.socket(socket.AF_UNIX) as s:
                s.settimeout(1)
                s.connect(str(control))
                # It does a line of commands in one go, but only answers JSON, so ask it something after
                s.sendall(commands.encode() + b'\n{"command": ["get_property", "pause"]}\n')
                answer = b""
                while b'"error"' not in answer:  # also there when it worked. Events come first
                    if not (more := s.recv(4096)):
                        return False
                    answer += more
                return True
        except (FileNotFoundError, ConnectionRefusedError):
            return False
        except OSError as error:
            print("mpv:", error, flush=True)
            return False

    # -- buttons

    def can_remove(self):
        name, items, _ = self.sections[self.section]
        return self.inside and name == "Art" and bool(items) and items[self.at[self.section]].file.name != EMPTY

    def answer(self, key):
        """To whether to remove a work. Start doesn't count as yes, unlike elsewhere."""
        if key == pygame.K_a:
            if remove_art(self.removing):
                self.refresh()
            else:
                self.failed = True
        elif key in (pygame.K_b, pygame.K_ESCAPE):
            self.removing = None

    def move(self, step):
        if self.inside:
            items = self.sections[self.section][1]
            if items:
                self.at[self.section] = (self.at[self.section] + step) % len(items)
        else:
            self.section = (self.section + step) % len(self.sections)

    def press(self, key):
        if self.removing:
            self.answer(key)
        elif key == pygame.K_x and self.can_remove():
            self.removing, self.failed = self.sections[self.section][1][self.at[self.section]], False
        elif key == pygame.K_UP:
            self.move(-1)
        elif key == pygame.K_DOWN:
            self.move(1)
        elif self.inside and key in (pygame.K_b, pygame.K_ESCAPE, pygame.K_LEFT):
            self.inside = False
        elif key in (pygame.K_a, pygame.K_RETURN, pygame.K_RIGHT):
            name, items, _ = self.sections[self.section]
            if not self.inside:
                self.inside = bool(items)
            elif key != pygame.K_RIGHT and items:
                self.look() if name == "Art" else self.play(items[self.at[self.section]])

    def refresh(self):
        self.reload.wanted.clear()
        self.removing = None  # the list may have changed under the question
        self.sections = sections()
        self.at = [min(at, max(0, len(items) - 1)) for at, (_, items, _) in zip(self.at, self.sections)]
        if not self.sections[self.section][1]:
            self.inside = False

    def run(self):
        pygame.key.set_repeat(350, 110)
        self.draw()
        (RUN / "menu-ready").write_text(str(os.getpid()))
        while True:
            event = pygame.event.wait(1000)
            changed = self.reload.wanted.is_set()
            if changed:
                self.refresh()
            if (power := battery()) != self.power:
                self.power, changed = power, True
            while event.type != pygame.NOEVENT:
                if event.type == pygame.QUIT:
                    return
                if event.type == pygame.KEYDOWN:
                    self.press(event.key)
                    # Opening the screen again forgets it. Off for a question, so that holding A to
                    # remove a work doesn't go on to open the next one.
                    pygame.key.set_repeat(*(() if self.removing else (350, 110)))
                changed = True
                event = pygame.event.poll()
            if changed:
                self.draw()


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    Menu().run()
