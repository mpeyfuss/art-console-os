"""Run like test_remove_art.py."""

import os
import runpy
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

try:
    import pygame
except ImportError:
    pygame = None

MENU = Path(__file__).resolve().parents[1] / "board/h700/rootfs-overlay/usr/share/art-console/menu.py"
RED, GREEN, BLUE, WHITE, BLACK = (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255), (0, 0, 0)


@unittest.skipUnless(pygame, "Needs pygame")
class ZoomTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"SDL_VIDEODRIVER": "dummy", "ART_CONSOLE_RUN": str(self.folder)}))
        self.module = runpy.run_path(str(MENU))
        self.menu = self.module["Menu"].__new__(self.module["Menu"])
        self.menu.screen = self.module["Screen"]()
        pygame.event.clear()

    def work(self, size):
        """A still with a color in each corner."""
        w, h = size
        picture = pygame.Surface(size)
        for color, x, y in ((RED, 0, 0), (GREEN, w // 2, 0), (BLUE, 0, h // 2), (WHITE, w // 2, h // 2)):
            picture.fill(color, (x, y, w // 2, h // 2))
        file = self.folder / f"{w}x{h}.png"
        pygame.image.save(picture, str(file))
        return SimpleNamespace(file=file, image=file)

    def hold(self, view, name, seconds=5):
        keys = ("in", "out", "right", "left", "down", "up")
        for _ in range(round(seconds * 60)):
            view.move([key == name for key in keys], 1 / 60)

    def corners(self):
        surface = self.menu.screen.surface
        return [tuple(surface.get_at(at))[:3] for at in ((0, 0), (719, 0), (0, 479), (719, 479))]

    def test_stops_at_the_edges(self):
        work = self.work((1440, 960))
        view = self.menu.draw_work(work)
        self.hold(view, "right")  # all of it is showing
        self.assertEqual(view.at, (0, 0))
        self.hold(view, "in")
        self.assertEqual(view.zoom, 4)
        self.menu.draw_part(work, view)
        self.assertEqual(self.corners(), [RED, GREEN, BLUE, WHITE])
        for name, color in (("right", None), ("down", WHITE), ("left", BLUE), ("up", RED)):
            self.hold(view, name)
            if color:
                self.menu.draw_part(work, view)
                self.assertEqual(self.corners(), [color] * 4)
        self.assertEqual(view.for_mpv(), "set video-zoom 2.0000; set video-align-x -1.0000; set video-align-y -1.0000")
        self.hold(view, "out")
        self.assertEqual((view.zoom, view.at), (1, (0, 0)))

    def test_narrow_work_stays_in_the_middle(self):
        work = self.work((300, 960))  # 150 wide on the screen
        view = self.menu.draw_work(work)
        self.hold(view, "in", 0.5)
        self.assertAlmostEqual(view.zoom, 2)
        self.hold(view, "right")
        self.hold(view, "down")
        self.assertEqual(view.at[0], 0)
        self.menu.draw_part(work, view)
        row = [tuple(self.menu.screen.surface.get_at((x, 479)))[:3] for x in (205, 215, 505, 515)]
        self.assertEqual(row, [BLACK, BLUE, WHITE, BLACK])

    def test_odd_sizes(self):
        self.menu.screen.surface.set_colorkey(BLACK)  # so that get_bounding_rect() leaves it out
        for size in ((1440, 960), (1000, 1000), (98, 62), (1440, 20)):
            work = self.work(size)
            view = self.menu.draw_work(work)
            self.hold(view, "in", 0.25)
            self.menu.draw_part(work, view)
            shown = self.menu.screen.surface.get_bounding_rect()
            for got, whole, screen in zip(shown.size, view.size(), (720, 480), strict=True):
                self.assertAlmostEqual(got, min(whole, screen), delta=1)

    def see(self, work, *steps):
        """Each step is a button to press, and the ones held from then on."""
        steps, held = list(steps), set()

        def events(*_):
            if not steps:
                self.fail("still open")
            key, held_now = steps.pop(0)
            held.clear()
            held.update(held_now)
            return pygame.event.Event(pygame.KEYDOWN, key=key) if key else pygame.event.Event(pygame.KEYUP, key=0)

        pressed = type("Pressed", (), {"__getitem__": lambda _, key: key in held})()
        with (
            patch("pygame.event.wait", events),
            patch("pygame.event.get", lambda: [events()]),
            patch("pygame.key.get_pressed", lambda: pressed),
        ):
            return self.menu.see(work), len(steps)

    def test_buttons(self):
        work, zoom, right = self.work((1440, 960)), pygame.K_s, pygame.K_RIGHT
        self.assertEqual(self.see(work, (right, [right])), (1, 0))
        self.assertEqual(self.see(work, (pygame.K_UP, [])), (-1, 0))
        # Zoomed in, arrows move and B shows all of it first
        zoomed = [(zoom, [zoom]), (None, [zoom]), (None, [])]
        self.assertEqual(self.see(work, *zoomed, (right, [right]), (None, []), (pygame.K_b, []), (pygame.K_b, [])), (0, 0))
        self.assertEqual(self.see(work, *zoomed, (pygame.K_b, []), (right, [])), (1, 0))
        self.assertEqual(self.see(work, *zoomed, (pygame.K_l, [])), (-1, 0))


if __name__ == "__main__":
    unittest.main()
