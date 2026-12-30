"""Tell U-Boot that the system that's running starts properly.

U-Boot gives each of the two systems three tries and takes one off at every start
(board/h700/uboot.fragment). This puts them back. Without it, the fourth start would try the
other system, which is how a broken update undoes itself.

U-Boot keeps its settings twice on ART-BOOT: a CRC32, a counter, then name=value entries. The
copy with the higher counter is current, and the other is written, so a power cut can't lose both.
The owner page's update.py uses this to switch to the system it installed.
"""

import os
import re
import subprocess
import tempfile
import zlib
from contextlib import contextmanager
from pathlib import Path

SIZE = 0x10000  # CONFIG_ENV_SIZE
FILES = ("uboot.env", "uboot-redund.env")
RUN = Path("/run/art-console")


def parse(data):
    if len(data) != SIZE or zlib.crc32(data[5:]) != int.from_bytes(data[:4], "little"):
        return None
    entries = data[5:].split(b"\0\0", 1)[0].split(b"\0")
    return data[4], dict(entry.split(b"=", 1) for entry in entries if b"=" in entry)


def pack(counter, values):
    data = b"".join(name + b"=" + value + b"\0" for name, value in sorted(values.items()))
    if len(data) >= SIZE - 5:
        raise ValueError("too many settings")
    data = data.ljust(SIZE - 5, b"\0")
    return zlib.crc32(data).to_bytes(4, "little") + bytes([counter]) + data


def newest(copies):
    """Which copy U-Boot uses, as its own env_check_redund decides."""
    good = [i for i, copy in enumerate(copies) if copy]
    if len(good) < 2:
        return good[0] if good else None
    a, b = copies[0][0], copies[1][0]
    if (a, b) in ((255, 0), (0, 255)):
        return int(a == 255)
    return int(b > a)


def change(folder, wanted):
    """Set these values. Returns whether anything changed, or None if there are no settings yet."""
    copies = [parse(p.read_bytes()) if (p := folder / name).is_file() else None for name in FILES]
    now = newest(copies)
    if now is None:
        return None
    counter, values = copies[now]
    wanted = values | {name.encode(): value.encode() for name, value in wanted.items()}
    if wanted == values:
        return False
    file = folder / FILES[1 - now]
    with open(file, "wb") as f:
        f.write(pack((counter + 1) % 256, wanted))
        f.flush()
        os.fsync(f.fileno())
    return True


@contextmanager
def settings():
    """ART-BOOT, where they are."""
    listed = subprocess.run(["blkid"], capture_output=True, text=True, check=False).stdout
    device = next(line.split(":")[0] for line in listed.splitlines() if 'LABEL="ART-BOOT"' in line)
    folder = Path(tempfile.mkdtemp(prefix="boot-", dir=RUN))
    try:
        subprocess.run(["mount", "-t", "vfat", device, folder], check=True)
        try:
            yield folder
        finally:
            subprocess.run(["umount", folder], check=True)
    finally:
        folder.rmdir()


def main():
    found = re.search(r"root=PARTUUID=41525443-0([23])", Path("/proc/cmdline").read_text())
    if not found:
        raise SystemExit("can't tell which system this is")
    slot, other = ("A", "B") if found[1] == "2" else ("B", "A")
    with settings() as folder:
        changed = change(folder, {"BOOT_ORDER": f"{slot} {other}", f"BOOT_{slot}_LEFT": "3"})
    if changed is None:
        raise SystemExit("U-Boot has no settings here yet")
    print(f"system {slot} {'marked as starting properly' if changed else 'was already marked'}")


if __name__ == "__main__":
    main()
