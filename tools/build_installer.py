"""Builds "Kitab Clipper Setup <version>.exe" in dist\\.

    .venv\\Scripts\\python.exe tools\\build_installer.py

Needs the release build first (cargo build --release --target-dir target-next
in src-tauri). The setup file is the small Setup program with every file of
the app packed onto its end:

    [Setup program][file 1][file 2]...[index JSON][index length, 8 bytes][b"KCSETUP1"]

Packed:  the app, the engine, a Python of its own (this machine's Python 3.12
plus the project's installed packages, nothing else), FFmpeg, the CLIP and
Kokoro models and the stock picture pack. Never packed: data\\ (books,
videos, recordings, settings and keys), tests, caches.
"""

from __future__ import annotations

import json
import os
import stat
import shutil
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / "src-tauri" / "target-next" / "release"
DIST = ROOT / "dist"
STAGE = DIST / "stage"
MAGIC = b"KCSETUP1"

# The base Python the project's .venv was made from.
BASE_PY = Path(sys.base_prefix)
SITE = ROOT / ".venv" / "Lib" / "site-packages"

SKIP_BASE_DIRS = {"Doc", "include", "libs", "Scripts", "tcl", "share", "Tools"}
SKIP_LIB = {"test", "idlelib", "tkinter", "turtledemo", "ensurepip", "site-packages", "__pycache__"}
SKIP_DLLS = {"_tkinter.pyd", "tcl86t.dll", "tk86t.dll"}
SKIP_SITE = {"pip", "setuptools", "_distutils_hack", "__pycache__"}
# Already compressed: storing them as they are is as small and much faster.
STORED = {".jpg", ".jpeg", ".png", ".webp", ".mp4", ".zip", ".gz", ".whl", ".ico"}


def ignore(names_to_skip: set[str]):
    def inner(_dir, names):
        return [n for n in names if n in names_to_skip or n == "__pycache__" or n.endswith(".pyc")]
    return inner


def stage() -> None:
    if STAGE.exists():
        # Some copied folders keep a read-only flag: clear it, then retry.
        def writable(func, path, _exc):
            os.chmod(path, stat.S_IWRITE)
            func(path)
        shutil.rmtree(STAGE, onexc=writable)
    STAGE.mkdir(parents=True)

    app = RELEASE / "kitab-clipper.exe"
    if not app.exists():
        sys.exit("Build the app first: cargo build --release --target-dir target-next")
    shutil.copy2(app, STAGE / "Kitab Clipper.exe")
    shutil.copy2(ROOT / "THIRD-PARTY-NOTICES.txt", STAGE / "THIRD-PARTY-NOTICES.txt")

    shutil.copytree(ROOT / "engine" / "kitab", STAGE / "engine" / "kitab", ignore=ignore(set()))

    shutil.copytree(ROOT / "skill", STAGE / "skill", ignore=ignore(set()))

    py = STAGE / "python"
    py.mkdir()
    for item in BASE_PY.iterdir():
        if item.name in SKIP_BASE_DIRS:
            continue
        if item.is_dir():
            skip = SKIP_LIB if item.name == "Lib" else SKIP_DLLS if item.name == "DLLs" else set()
            shutil.copytree(item, py / item.name, ignore=ignore(skip))
        elif item.suffix.lower() in {".exe", ".dll"} or item.name in {"LICENSE.txt"}:
            shutil.copy2(item, py / item.name)
    shutil.copytree(SITE, py / "Lib" / "site-packages", ignore=ignore(SKIP_SITE))

    for name in ("vendor", "models", "stock"):
        shutil.copytree(ROOT / name, STAGE / name, ignore=ignore(set()))
    print("staged", STAGE)


def version() -> str:
    return json.loads((ROOT / "src-tauri" / "tauri.conf.json").read_text(encoding="utf-8"))["version"]


def pack() -> Path:
    setup = RELEASE / "kitab-setup.exe"
    if not setup.exists():
        sys.exit("Build the setup program first (it is built with the app).")
    out = DIST / f"Kitab Clipper Setup {version()}.exe"
    files = sorted(p for p in STAGE.rglob("*") if p.is_file())
    total = sum(p.stat().st_size for p in files)
    index = {"version": version(), "total": total, "files": []}
    with open(out, "wb") as dst:
        dst.write(setup.read_bytes())
        index["setup_len"] = dst.tell()
        for n, path in enumerate(files, 1):
            rel = path.relative_to(STAGE).as_posix()
            raw_size = path.stat().st_size
            offset = dst.tell()
            compress = path.suffix.lower() not in STORED and raw_size > 256
            with open(path, "rb") as src:
                if compress:
                    z = zlib.compressobj(6)
                    while chunk := src.read(1 << 20):
                        dst.write(z.compress(chunk))
                    dst.write(z.flush())
                else:
                    shutil.copyfileobj(src, dst, 1 << 20)
            packed = dst.tell() - offset
            if compress and packed >= raw_size:
                # Did not shrink: store it as it is instead.
                dst.seek(offset)
                dst.truncate()
                with open(path, "rb") as src:
                    shutil.copyfileobj(src, dst, 1 << 20)
                packed, compress = raw_size, False
            index["files"].append({"p": rel, "o": offset, "c": packed, "r": raw_size, "z": compress})
            if n % 500 == 0:
                print(f"  {n} of {len(files)} files")
        data = json.dumps(index, separators=(",", ":")).encode("utf-8")
        dst.write(data)
        dst.write(struct.pack("<Q", len(data)))
        dst.write(MAGIC)
    print(f"wrote {out.name}: {len(files)} files, {total / 1e6:.0f} MB unpacked, {out.stat().st_size / 1e6:.0f} MB packed")
    return out


if __name__ == "__main__":
    stage()
    pack()
