"""Small preview copies of pictures, for grids and lists.

A grid of full-size photos makes a laptop decode gigabytes of pixels just to
draw small squares. Previews are made once and kept; the originals are never
touched (book pictures and covers stay exactly as they came).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from PIL import Image, ImageOps

from . import paths

CACHE = paths.DATA / "thumbs"
# Tall enough for a sharp 9:16 grid cell on a high-DPI laptop screen.
MAX_SIDE = 360


def thumb(src: Path, ready: Path | None = None) -> Path:
    """A preview of `src`. `ready` is a prebuilt one (the stock pack ships
    its own); otherwise one is made in the cache, named by the file's path,
    size and change time so an edited file gets a fresh preview."""
    if ready is not None and ready.exists():
        return ready
    st = src.stat()
    key = hashlib.sha1(f"{src.resolve()}|{st.st_size}|{st.st_mtime_ns}".encode("utf-8")).hexdigest()[:20]
    out = CACHE / f"{key}.jpg"
    if not out.exists():
        make(src, out)
    return out


def make(src: Path, out: Path) -> None:
    with Image.open(src) as im:
        im.draft("RGB", (MAX_SIDE * 2, MAX_SIDE * 2))  # JPEGs decode at reduced size: much faster
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".tmp")
        im.save(tmp, "JPEG", quality=82, optimize=True)
        tmp.replace(out)
