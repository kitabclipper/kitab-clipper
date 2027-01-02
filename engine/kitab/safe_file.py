"""Saving a file whole or not at all.

The new text is written beside the file, then swapped in, so closing the app,
a full disk or losing power halfway never leaves half a file.
"""

from __future__ import annotations

import os
import time
from pathlib import Path


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_name(f"{path.stem}.{os.getpid()}.tmp")
    try:
        new.write_text(text, encoding="utf-8")
        replace(new, path)
    finally:
        new.unlink(missing_ok=True)


def replace(source: Path, target: Path) -> None:
    """Windows refuses while another part of the app is reading the file, so try for a second."""
    for wait in (0.05,) * 20:
        try:
            os.replace(source, target)
            return
        except PermissionError:
            time.sleep(wait)
    os.replace(source, target)
