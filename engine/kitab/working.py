"""The folder a video is made in.

Sound, captions and scenes (often bigger than the video itself) go here and
are removed when the video is done. Only a finished video leaves it, so one
that fails or is stopped never harms the one made before.
"""

from __future__ import annotations

import os
import shutil
from contextlib import contextmanager
from pathlib import Path

from . import paths, safe_file

IN_USE = "in-use"


@contextmanager
def folder():
    # The dot keeps the name apart from any book's folder.
    for old in paths.RENDERS.glob(".working-*"):  # left by a video that was stopped
        try:
            (old / IN_USE).unlink(missing_ok=True)  # Windows refuses while that video is still being made
        except OSError:
            continue
        shutil.rmtree(old, ignore_errors=True)
    here = paths.RENDERS / f".working-{os.getpid()}"
    here.mkdir(parents=True, exist_ok=True)
    try:
        with (here / IN_USE).open("w"):
            yield here
    finally:
        shutil.rmtree(here, ignore_errors=True)


def keep(file: Path, target_folder: Path) -> Path:
    """Moves a finished file out, over the one made before."""
    target_folder.mkdir(parents=True, exist_ok=True)
    safe_file.replace(file, target_folder / file.name)
    return target_folder / file.name
