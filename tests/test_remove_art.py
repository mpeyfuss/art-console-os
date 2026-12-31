"""Run with the pygame that the console has, and art-console beside this folder (or in ART_CONSOLE):

uv run --no-project --python 3.13 --with pygame-ce==2.5.9 python -m unittest discover -s tests
"""

import os
import runpy
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

try:
    import pygame
except ImportError:
    pygame = None

ROOT = Path(__file__).resolve().parents[1]
MENU = ROOT / "board/h700/rootfs-overlay/usr/share/art-console/menu.py"
ART_CONSOLE = Path(os.environ.get("ART_CONSOLE", ROOT.parent / "art-console"))


@unittest.skipUnless(pygame and (ART_CONSOLE / "page/server.py").is_file(), "Needs pygame and art-console")
class RemoveArtTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        # As on the console: the page and fonts beside the menu
        self.share = folder / "share"
        (self.share / "page").mkdir(parents=True)
        for name in ("server.py", "update.py"):
            (self.share / "page" / name).write_bytes((ART_CONSOLE / "page" / name).read_bytes())
        (self.share / "fonts").symlink_to(ART_CONSOLE / "fonts")
        (self.share / "menu.py").write_bytes(MENU.read_bytes())
        self.art = folder / "userdata/roms/art"
        (self.art / "images").mkdir(parents=True)
        (folder / "run").mkdir()
        picture = pygame.Surface((30, 20))
        pygame.image.save(picture, str(self.share / "page/add-your-art.png"))
        works = []
        for i, name in enumerate(("one.png", "two.mp4", "three.png"), 1):
            image = name if name.endswith(".png") else "images/two.jpg"
            pygame.image.save(picture, str(self.art / image))
            (self.art / name).touch()
            works.append(
                f"<game><path>./{name}</path><name>{name}</name><image>./{image}</image><sortname>{i:03}</sortname></game>"
            )
        (self.art / "gamelist.xml").write_text(f"<gameList>{''.join(works)}</gameList>")
        env = {
            "SDL_VIDEODRIVER": "dummy",
            "ART_CONSOLE_RUN": str(folder / "run"),
            "ART_CONSOLE_USERDATA": str(folder / "userdata"),
        }
        self.enterContext(patch.dict(os.environ, env))
        # Each test has its own copy of the page
        self.enterContext(patch.dict(sys.modules))
        self.enterContext(patch.object(sys, "path", sys.path[:]))
        module = runpy.run_path(str(self.share / "menu.py"))
        self.menu = module["Menu"].__new__(module["Menu"])
        # Without the real one's web server
        module["Menu"].__init__.__globals__["Reload"] = lambda: SimpleNamespace(wanted=threading.Event())
        self.menu.__init__()
        self.press("a")

    def press(self, *keys):
        for key in keys:
            self.menu.press(getattr(pygame, f"K_{key}"))
            self.menu.draw()

    def titles(self):
        return [item.title for item in self.menu.sections[0][1]]

    def test_ask_first(self):
        self.press("x", "RETURN", "DOWN", "x", "b")
        self.assertEqual(self.titles(), ["one.png", "two.mp4", "three.png"])
        self.assertTrue(self.menu.inside)
        self.assertEqual(self.menu.at[0], 0)

    def test_remove_down_to_none(self):
        self.press("DOWN", "x", "a")
        self.assertEqual(self.titles(), ["one.png", "three.png"])
        self.assertFalse((self.art / "two.mp4").exists() or (self.art / "images/two.jpg").exists())
        self.press("x", "a")
        self.assertEqual(self.menu.at[0], 0)
        self.press("x", "a")
        self.assertEqual(self.titles(), ["Add your art"])
        self.assertEqual(self.menu.sections[0][2], "0 works")
        self.press("x")  # not the instructions
        self.assertIsNone(self.menu.removing)

    def test_failure_and_changes_from_the_page(self):
        self.press("x")
        with patch("os.replace", side_effect=OSError("disk")), patch("builtins.print"):
            self.press("a")
        self.assertTrue(self.menu.failed)
        self.assertEqual(len(list(self.art.glob("*.png"))), 2)
        self.menu.refresh()  # The page changed the list meanwhile
        self.assertIsNone(self.menu.removing)
        self.press("x")
        from server import Library

        Library(self.art.parents[1]).remove(["one.png"])
        self.press("a")
        self.assertEqual(self.titles(), ["two.mp4", "three.png"])

    def test_only_art(self):
        self.press("b", "DOWN")
        self.menu.inside = True
        self.press("x")
        self.assertIsNone(self.menu.removing)


if __name__ == "__main__":
    unittest.main()
