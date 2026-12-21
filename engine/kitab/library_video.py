"""Library videos: moving shots of bookshelves, behind the cover or full screen.

Two kinds of source, used the same way:
  - real library clips, from the app's pack (stock/library-videos) or added
    by the person (data/library-videos)
  - the picture pack's library photos, each filmed by a slow camera move

Real clips come first when there are any.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

from . import machine, paths

FORMATS = {".mp4", ".mov", ".webm", ".mkv", ".m4v"}
SHOT_SECONDS = 7.0
FADE = 0.8
MIN_CLIP_SECONDS = 3.0
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Inside libraries only: shelves of books, no buildings from outside, no people.
# The pack's library photos that hold up full screen, each with the views to
# film: (centre x, centre y, share of the largest portrait view). Several views of one photo make several shots.
PHOTOS = {
    "090.jpg": [(0.5, 0.35, 0.92), (0.5, 0.75, 0.8)],  # leather volumes in an archive, tall
    "032.jpg": [(0.42, 0.5, 1.0)],                      # warm glass-fronted bookcase
    "099.jpg": [(0.3, 0.5, 1.0)],                       # wooden library shelves
    "068.jpg": [(0.3, 0.5, 1.0)],                       # an aisle of shelves
}


@dataclass(frozen=True)
class Source:
    path: Path
    view: tuple[float, float, float] | None = None  # None for a real clip

    @property
    def is_clip(self) -> bool:
        return self.view is None


def _own_dir() -> Path:
    return paths.DATA / "library-videos"


def _pack_dir() -> Path:
    return paths.ROOT / "stock" / "library-videos"


def _probe(path: Path) -> tuple[int, int, float]:
    r = subprocess.run([str(paths.FFPROBE), "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height:format=duration", "-of", "json", str(path)],
                       capture_output=True, text=True, creationflags=_NO_WINDOW)
    try:
        d = json.loads(r.stdout)
        return int(d["streams"][0]["width"]), int(d["streams"][0]["height"]), float(d["format"]["duration"])
    except (ValueError, KeyError, IndexError):
        raise ValueError(f"{path.name} is not a video Kitab Clipper can open.") from None


def clips() -> list[Path]:
    """Real library clips: the person's own first, then the pack's."""
    return [p for d in (_own_dir(), _pack_dir()) if d.is_dir() for p in sorted(d.iterdir()) if p.suffix.lower() in FORMATS]


def own() -> list[dict]:
    if not _own_dir().is_dir():
        return []
    return [{"name": p.name, "path": str(p)} for p in sorted(_own_dir().iterdir()) if p.suffix.lower() in FORMATS]


def add(files: list[Path]) -> dict:
    problems, added = [], 0
    for src in files:
        try:
            if src.suffix.lower() not in FORMATS:
                raise ValueError(f"{src.name} is not a video. Use MP4, MOV or WebM.")
            w, h, seconds = _probe(src)
            if seconds < MIN_CLIP_SECONDS:
                raise ValueError(f"{src.name} is shorter than {MIN_CLIP_SECONDS:.0f} seconds.")
            if min(w, h) < 700:
                raise ValueError(f"{src.name} is only {w}×{h}; it would look blurry full screen.")
            digest = hashlib.sha256(src.read_bytes()).hexdigest()[:8]
            _own_dir().mkdir(parents=True, exist_ok=True)
            target = _own_dir() / f"{src.stem[:60]}-{digest}{src.suffix.lower()}"
            if target.exists():
                raise ValueError(f"{src.name} is already added.")
            target.write_bytes(src.read_bytes())
            added += 1
        except (ValueError, OSError) as e:
            problems.append(str(e))
    return {"videos": own(), "added": added, "problems": problems}


def remove(name: str) -> dict:
    target = _own_dir() / Path(name).name
    if target.is_file() and target.suffix.lower() in FORMATS:
        target.unlink()
    return {"videos": own()}


def sources(seed: int = 0) -> list[Source]:
    """Shots in the order to use them. The seed picks where a book starts, so
    two books do not open on the same shelf. Held-back photos are skipped."""
    found = [Source(p) for p in clips()]
    if not found:
        from . import stock

        try:
            photos = {p.path.name: p.path for p in stock.library() if p.origin == "pack" and p.path.is_file()}
        except (OSError, ValueError):
            photos = {}
        views = [[Source(photos[n], v) for v in vs] for n, vs in PHOTOS.items() if n in photos]
        # One view of each photo in turn, so the same shelf never comes twice in a row.
        found = [v[k] for k in range(max(map(len, views), default=0)) for v in views if k < len(v)]
    if not found:
        return []
    at = seed % len(found)
    return found[at:] + found[:at]


def _still(source: Source, out: Path) -> Path:
    """The photo's view as a portrait picture, a little larger than the screen."""
    from PIL import Image, ImageFilter, ImageOps

    from .render import DRIFT, HEIGHT, WIDTH

    x, y, share = source.view
    with Image.open(source.path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
    w = min(im.width, im.height * WIDTH / HEIGHT) * share
    h = w * HEIGHT / WIDTH
    left = min(max(0, im.width * x - w / 2), im.width - w)
    top = min(max(0, im.height * y - h / 2), im.height - h)
    im = im.resize((round(WIDTH * DRIFT), round(HEIGHT * DRIFT)), Image.LANCZOS, box=(left, top, left + w, top + h))
    im.filter(ImageFilter.UnsharpMask(3, 60, 2)).save(out, "JPEG", quality=93)
    return out


def _chain(i: int, source: Source, seconds: float, k: int, look: str, move: dict) -> str:
    from .render import FPS, HEIGHT, WIDTH, _stock

    if source.is_clip:
        return (f"[{i}:v]setpts=PTS-STARTPTS,scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase:flags=bicubic,"
                f"crop={WIDTH}:{HEIGHT},fps={FPS},{look},trim=duration={seconds:.3f}")
    return _stock(i, seconds, k, look, move)


# Behind the cover: a touch soft and dark, so the cover stays the subject but
# the shelves still read clearly as a library. Full screen: as filmed.
BEHIND = "gblur=sigma=2.2,eq=brightness=-0.10:saturation=1.05,colorbalance=rm=0.04:bm=-0.04,vignette=angle=PI/5"
FULL = "eq=brightness=-0.03:saturation=1.05"


def make(seconds: float, out: Path, seed: int = 0, look: str = BEHIND, one_shot: bool = False) -> Path | None:
    """A silent portrait library video of `seconds`, or None with no sources."""
    from .render import FPS, _run

    found = sources(seed)
    if not found:
        return None
    count = 1 if one_shot else max(1, round(seconds / SHOT_SECONDS))
    each = (seconds + FADE * (count - 1)) / count
    # The library always moves, whatever the Movement setting of the book.
    move = {"grow_from": 1.0, "zoom_to": 1.10}
    inputs, parts, stills = [], [], []
    for k in range(count):
        s = found[k % len(found)]
        if s.is_clip:
            inputs += ["-stream_loop", "-1", "-t", f"{each + 0.5:.3f}", "-i", str(s.path)]
        else:
            stills.append(_still(s, out.with_name(f"{out.stem}-shot{k}.jpg")))
            inputs += ["-i", str(stills[-1])]
        parts.append(_chain(k, s, each, seed + k, look, move) + f",fps={FPS},format=yuv420p,setsar=1,settb=AVTB[s{k}]")
    now = "s0"
    for k in range(1, count):
        parts.append(f"[{now}][s{k}]xfade=transition=fade:duration={FADE}:offset={k * (each - FADE):.3f}[x{k}]")
        now = f"x{k}"
    _run([str(paths.FFMPEG), "-hide_banner", "-loglevel", "error", "-y", *machine.ffmpeg_limits(), *inputs,
          "-filter_complex", ";".join(parts), "-map", f"[{now}]", "-t", f"{seconds:.3f}", "-an",
          "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", *machine.encoder_limits(), str(out)])
    for s in stills:
        s.unlink(missing_ok=True)
    return out
