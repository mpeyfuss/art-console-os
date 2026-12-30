#!/usr/bin/env python3
"""The parts of docker/licenses.sh that run in the container."""

import csv
import hashlib
import json
import os
import shutil
import sys
import tarfile
from pathlib import Path

RELEASES = "https://github.com/mpeyfuss/art-console-os/releases/tag/"
NAMES = {"gcc-final": "gcc runtime", "uboot": "u-boot"}
NOT_NEEDED = "linux-firmware"  # 600 MB, and has no source: its license only asks to be shown


def installed(info: str) -> dict[str, str]:
    """The packages in the system, with their versions. Those without one are Buildroot's own scripts."""
    found = json.loads(Path(info).read_text()).items()
    return {k: v["version"] for k, v in found if v["type"] == "target" and not v.get("virtual") and v.get("version")}


def text(files: list[tuple[str, Path]]) -> str:
    """Several files in one, without repeats."""
    parts, seen = [], set()
    for name, file in files:
        data = file.read_bytes()
        if data not in seen:
            seen.add(data)
            parts.append(f"{'=' * 72}\n{name}\n{'=' * 72}\n\n{data.decode('utf-8', 'replace').strip()}\n")
    return "\n".join(parts)


def crates(folder: Path) -> None:
    """Rust code that's built into a package. Buildroot doesn't list it."""
    for vendor in folder.glob("build/*/VENDOR"):
        to = folder / "legal-info/licenses" / vendor.parent.name / "VENDOR"
        for file in vendor.glob("*/*"):
            if file.is_file() and file.name.upper().startswith(("LICENSE", "LICENCE", "COPYING", "COPYRIGHT", "NOTICE", "UNLICENSE")):
                (to / file.parent.name).mkdir(parents=True, exist_ok=True)
                shutil.copy(file, to / file.parent.name)


def write(legal: Path, out: Path) -> None:
    programs, sources = [], []
    (out / "licenses").mkdir()
    for part in ("os", "tc"):
        info = legal / part / "legal-info"
        with open(info / "manifest.csv", newline="") as f:
            rows = list(csv.DictReader(f))
        for row in rows:
            name, folder = row["PACKAGE"], f"{row['PACKAGE']}-{row['VERSION']}"
            texts = sorted(p for p in (info / "licenses" / folder).rglob("*") if p.is_file())
            files = [p for p in sorted((info / "sources" / folder).rglob("*")) if p.is_file()]
            if not texts or not files:
                sys.exit(f"{folder} has no license text or no source.")
            shown = NAMES.get(name, name)
            file = f"{shown.replace(' ', '-')}.txt"
            (out / "licenses" / file).write_text(text([(str(p.relative_to(info / "licenses" / folder)), p) for p in texts]))
            programs.append({"name": shown, "package": name, "version": row["VERSION"][:24], "license": row["LICENSE"], "file": file})
            if name != NOT_NEEDED:
                sources += [(f"{folder}/{p.name}", p) for p in files]
        missing = set(installed(legal / f"{part}.json")) - {row["PACKAGE"] for row in rows}
        if part == "os" and missing - {"toolchain-external-custom"}:
            sys.exit(f"No license found for: {', '.join(sorted(missing))}")
    sources.append(("buildroot-2026.08.1.tar.gz", Path("dl/buildroot-2026.08.1.tar.gz")))
    sources.sort()
    digest = hashlib.sha256()
    for name, file in sources:
        with open(file, "rb") as f:
            digest.update(f"{name} {hashlib.file_digest(f, 'sha256').hexdigest()}\n".encode())
    name = f"source-{digest.hexdigest()[:10]}"
    with tarfile.open(out / f"{name}.tar.part", "w") as tar:
        for path, file in sources:
            tar.add(file, f"{name}/{path}", filter=lambda i: i.replace(uid=0, gid=0, uname="", gname="", mode=0o644, deep=False))
    os.replace(out / f"{name}.tar.part", out / f"{name}.tar")
    programs.sort(key=lambda p: p["name"].lower())
    (out / "licenses/system.json").write_text(json.dumps({"source": RELEASES + name, "programs": programs}, indent=1) + "\n")
    print(f"{len(programs)} programs, {len(sources)} source files")


def check(info: str, listed: str) -> None:
    """Whether licenses/ is about the programs that are in the system."""
    known = {p["package"]: p["version"] for p in json.loads(Path(listed).read_text())["programs"]}
    now = {k: v[:24] for k, v in installed(info).items() if k != "toolchain-external-custom"}
    wrong = sorted(k for k, v in now.items() if known.get(k) != v)
    if wrong:
        sys.exit(f"licenses/ is not up to date: {', '.join(wrong)}. Run docker/licenses.sh and commit it.")


if __name__ == "__main__":
    what, *rest = sys.argv[1:]
    if what == "packages":
        print("\n".join(rest[1:] or sorted(installed(rest[0]))))
    elif what == "crates":
        crates(Path(rest[0]))
    elif what == "write":
        write(Path(rest[0]), Path(rest[1]))
    elif what == "check":
        check(*rest)
