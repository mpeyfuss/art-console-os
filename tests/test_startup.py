"""Run with python3 -m unittest discover -s tests. No devices, mounts or Docker needed."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "board/h700/rootfs-overlay"
INIT = OVERLAY / "etc/init.d"


class StartupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def shell(self, script, *args):
        return subprocess.run(["sh", "-c", script, "test", *args], cwd=self.folder, text=True, capture_output=True)

    def test_build_modes(self):
        script = (ROOT / "docker/build.sh").read_text()
        select = script[script.index('case "${ART_RELEASE') : script.index("docker/content.sh\n")]
        for flag, name in (("", "art-console-sdcard"), ("0", "art-console-sdcard"), ("1", "art-console-sdcard-release")):
            result = self.shell('ART_RELEASE=$1\n' + select + 'echo "$name"', flag)
            self.assertEqual(result.stdout.strip(), name)
        self.assertNotEqual(self.shell('ART_RELEASE=true\n' + select).returncode, 0)

    def test_partition_initialization(self):
        script = (OVERLAY / "usr/sbin/data-partition").read_text()
        prepare = script[script.index("prepare() {") : script.index("# A fourth partition")]
        mocks = """
        part=partition
        LABEL=ART-DATA
        log() { :; }
        blkid() { echo "$probe"; return "$status"; }
        mke2fs() { echo format; }
        sync() { :; }
        probe=$1
        status=$2
        """
        blank = bytes(1 << 20)
        for probe, status, data, outcome in (
            ('LABEL="ART-DATA" TYPE="ext4"', 0, blank, "keep"),
            ('LABEL="OTHER" TYPE="ext4"', 0, blank, "refuse"),
            ("", 1, blank, "refuse"),
            ("", 0, blank[:1024], "refuse"),
            ("", 0, blank[:1080] + b"\x53\xef" + blank[1082:], "refuse"),
            ("", 0, blank, "format"),
            ("", 0, b"\xff" * len(blank), "format"),
        ):
            with self.subTest(probe=probe, status=status, length=len(data), outcome=outcome):
                (self.folder / "partition").write_bytes(data)
                result = self.shell(mocks + prepare + "\nprepare", probe, str(status))
                self.assertEqual(result.returncode == 0, outcome != "refuse", result.stderr)
                self.assertEqual(result.stdout.strip(), "format" if outcome == "format" else "")

    def test_services_require_data_mount(self):
        for service in ("S22menu", "S60page"):
            guard = (INIT / service).read_text().split("start)\n")[1].splitlines()[0]
            for mounted in (False, True):
                (self.folder / "mounts").write_text("/dev/test /userdata ext4 rw 0 0\n" if mounted else "")
                result = self.shell(guard.replace("/proc/mounts", "mounts"))
                self.assertEqual(result.returncode == 0, mounted)

    def test_same_live_menu_and_listening_page(self):
        script = (INIT / "S95boot-ok").read_text().split('case "$1"')[0]
        script = script.replace("/boot/new-update", "new").replace("/proc/net/tcp", "tcp")
        script = script.replace("/run/art-console/", "").replace("python3 -B /usr/share/art-console/boot_ok.py", "echo confirmed")
        (self.folder / "new").touch()
        (self.folder / "menu.pid").write_text(str(os.getpid()))
        (self.folder / "menu-ready").write_text(str(os.getpid()))
        (self.folder / "tcp").write_text(" 0: 0A0A0A0A:0050 00000000:0000 0A 0\n")

        def check(sleep=":"):
            return self.shell(script + '\nsleep() { ' + sleep + '; }\ncheck').stdout.strip()

        self.assertEqual(check(), "confirmed")
        (self.folder / "tcp").write_text(" 0: 0A0A0A0A:0050 090A0A0A:1234 01 0\n")
        self.assertNotEqual(check(), "confirmed")
        (self.folder / "new").unlink()
        self.assertEqual(check(), "confirmed")
        self.assertNotEqual(check('echo $$ > menu.pid; echo $$ > menu-ready'), "confirmed")
        (self.folder / "menu-ready").write_text("99999999")
        (self.folder / "menu.pid").write_text("99999999")
        self.assertNotEqual(check(), "confirmed")
