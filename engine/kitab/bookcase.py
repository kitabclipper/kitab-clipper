"""The opening shot: the book coming off a bookcase.

A bookcase fills the screen with the book standing face-out on the middle
shelf. The camera glides in while the book slides out from between its
neighbours, turns so its pages show, and comes forward to exactly where the
cover sits in the video's first shot; the opening fades into it. About 2.4 seconds, played while the title is read, so the video's
length does not change.

The cover is only ever moved, scaled and tilted as one whole picture; it is
never redrawn, cropped or recoloured. The book's page edges and shadow are
separate layers drawn behind it.

The bookcase is drawn by shelves.py (no download, no cost: plain spines, no
writing, no people), or is one of the AI bookcase pictures made in Settings (see
imagegen.py), which are made once and reused, so a video never costs anything.
"""

from __future__ import annotations

import math
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from . import paths, shelves

W, H, FPS = 1080, 1920, 30
SECONDS = 2.4
MIN_SECONDS = 1.6
FADE = 0.4
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

def seed_for(book_id: str) -> int:
    """Each book gets its own bookcase, the same one every time."""
    import hashlib
    return int(hashlib.sha256(book_id.encode("utf-8")).hexdigest()[:8], 16)


# ---------- the bookcase ----------

class Shelf:
    """Where the face-out book stands: its centre x, the shelf top y, and the
    height of the space above the shelf, in background pixels."""

    def __init__(self, x: float, y: float, room: float):
        self.x, self.y, self.room = x, y, room


def draw_bookcase(seed: int, w: int, h: int, gap: float | None = None) -> tuple[Image.Image, Shelf]:
    """The drawn bookcase, with `gap` pixels left free for the face-out book."""
    img, x, y, room = shelves.draw(seed, w, h, gap)
    return img, Shelf(x, y, room)


def picture_bookcase(picture: Path, w: int, h: int) -> tuple[Image.Image, Shelf]:
    """An AI bookcase picture, filling the frame. Its shelves are not known,
    so the book stands a little below the middle, with its own shadow."""
    with Image.open(picture) as im:
        img = ImageOps.fit(ImageOps.exif_transpose(im).convert("RGB"), (w, h), Image.LANCZOS)
    return img, Shelf(w / 2, h * 0.6, h * 0.15)


# ---------- moving the book ----------

def _ease(t: float) -> float:
    """Starts and stops gently, with no jolt at either end."""
    t = min(1.0, max(0.0, t))
    return t * t * t * (t * (6 * t - 15) + 10)


def _quad(cx: float, cy: float, bw: float, bh: float, angle: float, depth: float = 0.0) -> list[tuple[float, float]]:
    """Corners (top-left, top-right, bottom-right, bottom-left) of a book face
    of bw x bh centred at (cx, cy), turned `angle` radians about its upright
    axis (positive: right edge away from the viewer) and `depth` pixels behind."""
    dist = 3.2 * bh
    out = []
    for x, y in ((-bw / 2, -bh / 2), (bw / 2, -bh / 2), (bw / 2, bh / 2), (-bw / 2, bh / 2)):
        z = x * math.sin(angle) + depth * math.cos(angle)
        xr = x * math.cos(angle) - depth * math.sin(angle)
        f = dist / (dist + z)
        out.append((cx + xr * f, cy + y * f))
    return out


def _coeffs(dst: list[tuple[float, float]], src_w: int, src_h: int) -> list[float]:
    """PIL perspective coefficients mapping the quad `dst` back to the source picture."""
    src = [(0, 0), (src_w, 0), (src_w, src_h), (0, src_h)]
    a, b = [], []
    for (x, y), (u, v) in zip(dst, src):
        a.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); b.append(u)
        a.append([0, 0, 0, x, y, 1, -v * x, -v * y]); b.append(v)
    return np.linalg.solve(np.array(a, float), np.array(b, float)).tolist()


def _paste_quad(frame: Image.Image, picture: Image.Image, quad: list[tuple[float, float]]) -> None:
    """Draws the whole picture into the quad (only the box it covers is worked on)."""
    xs = [p[0] for p in quad]; ys = [p[1] for p in quad]
    x0, y0 = max(0, int(min(xs)) - 1), max(0, int(min(ys)) - 1)
    x1, y1 = min(frame.width, int(max(xs)) + 2), min(frame.height, int(max(ys)) + 2)
    if x1 <= x0 or y1 <= y0:
        return
    local = [(x - x0, y - y0) for x, y in quad]
    rgba = picture.convert("RGBA")
    warped = rgba.transform((x1 - x0, y1 - y0), Image.PERSPECTIVE, _coeffs(local, rgba.width, rgba.height),
                            Image.BICUBIC, fillcolor=(0, 0, 0, 0))
    frame.paste(warped, (x0, y0), warped)


def _fore_edge(cover: Image.Image) -> Image.Image:
    """The side of the book: its two boards, in the cover's own edge colour,
    with the pages between them."""
    w, h = 48, 600
    edge = np.asarray(cover.crop((int(cover.width * 0.97), 0, cover.width, cover.height)).resize((1, h), Image.BOX), np.float32)
    lines = np.random.default_rng(1).normal(1.0, 0.07, (1, w, 1)).astype(np.float32)
    side = np.ones((h, w, 3), np.float32) * np.array((206, 188, 154), np.float32) * lines
    across = np.linspace(0, 1, w, dtype=np.float32)[None, :, None]
    side *= 0.62 + 0.38 * np.sin(math.pi * np.clip(across, 0.02, 0.98)) ** 0.6  # the pages sit in, between the boards
    side[:8] *= 0.55; side[-8:] *= 0.45
    for part in (slice(0, 4), slice(w - 4, w)):
        side[:, part] = edge * 0.72
    return Image.fromarray(np.clip(side, 0, 255).astype(np.uint8))


def _soft_dark(frame: Image.Image, shape, blur: float, strength: float, ellipse: bool = False) -> None:
    """Darkens the frame inside a blurred shape: a cast shadow. Worked out at
    a quarter of the size, since it is soft anyway."""
    mask = Image.new("L", (W // 4, H // 4), 0)
    d = ImageDraw.Draw(mask)
    fill = int(255 * min(1.0, max(0.0, strength)))
    d.ellipse([v / 4 for v in shape], fill=fill) if ellipse else d.polygon([(x / 4, y / 4) for x, y in shape], fill=fill)
    mask = mask.filter(ImageFilter.GaussianBlur(max(0.8, blur / 4))).resize((W, H), Image.BILINEAR)
    frame.paste((6, 3, 2), (0, 0), mask)


def make_clip(cover: Path, end_rect: tuple[float, float, float, float], out: Path, seed: int,
              background: Path | None = None, seconds: float = SECONDS) -> Path:
    """Writes the opening as a silent video. `end_rect` (x, y, w, h) is where
    the cover is, at full frame size, the moment the opening ends."""
    with Image.open(cover) as im:
        face = ImageOps.exif_transpose(im).convert("RGB")
    aspect = face.width / face.height
    bg_w, bg_h = int(W * 1.28), int(H * 1.28)

    # On the shelf: as tall as its neighbours, in a gap that just fits it.
    start_h = bg_h * 0.178
    if start_h * aspect > bg_w * 0.30:
        start_h = bg_w * 0.30 / aspect
    start_w = start_h * aspect
    if background:
        back, shelf = picture_bookcase(background, bg_w, bg_h)
    else:
        back, shelf = draw_bookcase(seed, bg_w, bg_h, start_w * 1.14)
    side = _fore_edge(face)
    ex, ey, ew, eh = end_rect
    frames = max(2, round(seconds * FPS))

    ff = subprocess.Popen(
        [str(paths.FFMPEG), "-y", "-hide_banner", "-loglevel", "error",
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p", str(out)],
        stdin=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=_NO_WINDOW,
    )
    try:
        for n in range(frames):
            t = n / FPS / seconds  # 0 to 1 through the opening
            slide = _ease((t - 0.05) / 0.40)  # out from between its neighbours
            fly = _ease((t - 0.26) / 0.64)  # to where the cover sits

            # The camera glides in and a little across; the shelves soften behind the book.
            z = 1.04 + 0.22 * _ease(t * 0.92)
            vw, vh = bg_w / z, bg_h / z
            left = (bg_w - vw) * min(1.0, max(0.0, shelf.x / bg_w - 0.22 + 0.22 * _ease(t)))
            top = (bg_h - vh) * (shelf.y - shelf.room * 0.5) / bg_h
            view = back.resize((W, H), Image.BILINEAR, box=(left, top, left + vw, top + vh))
            if fly > 0.02:
                small = view.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(3.2 * fly))
                view = Image.blend(view, small.resize((W, H), Image.BICUBIC), min(1.0, fly * 2.2))
                view = Image.blend(view, Image.new("RGB", (W, H), (8, 5, 4)), 0.30 * fly)

            scale = W / vw
            sx, sy = (shelf.x - left) * scale, (shelf.y - top) * scale
            s_h = start_h * scale * (1 + 0.13 * slide)
            s_cx, s_cy = sx, sy - s_h / 2 + 0.045 * s_h * slide  # nearer to us, so a little lower on the screen

            # Size grows evenly on a log scale; position follows with a slight arc.
            bh = math.exp(math.log(s_h) + (math.log(eh) - math.log(s_h)) * fly)
            bw = bh * aspect
            cx = s_cx + (ex + ew / 2 - s_cx) * fly
            cy = s_cy + (ey + eh / 2 - s_cy) * fly - math.sin(math.pi * fly) * 46
            angle = -math.radians(34) * slide * (1 - _ease((t - 0.36) / 0.52))
            depth = max(5.0, bh * 0.105)

            quad = _quad(cx, cy, bw, bh, angle)
            # Its shadow falls on the books behind, further off and softer as it comes forward.
            off = 5 + 26 * slide + 60 * fly
            _soft_dark(view, [(x + off * 0.8, y + off) for x, y in quad], 7 + 16 * slide + 34 * fly, 0.42 + 0.30 * slide - 0.22 * fly)
            if fly < 0.6:  # and on the shelf it stands on
                k = 1 - fly / 0.6
                _soft_dark(view, [cx - bw * 0.56, sy - 5, cx + bw * 0.60, sy + 13 + 9 * slide], 7, 0.75 * k, ellipse=True)
            if angle < -0.01:
                far = _quad(cx, cy, bw, bh, angle, depth=depth)
                _paste_quad(view, side, [quad[1], far[1], far[2], quad[2]])
            _paste_quad(view, face, quad)
            ff.stdin.write(view.tobytes())
        ff.stdin.close()
        if ff.wait() != 0:
            raise RuntimeError(f"ffmpeg failed: {ff.stderr.read().decode(errors='replace').strip()}")
    finally:
        if ff.poll() is None:
            ff.kill()
    return out


# ---------- AI bookcase pictures (made in Settings, see imagegen.py) ----------

def pictures_dir() -> Path:
    return paths.DATA / "bookcase"


def pictures() -> list[Path]:
    folder = pictures_dir()
    return sorted(folder.glob("*.jpg")) if folder.is_dir() else []


def choose_background(book_id: str, style: str) -> Path | None:
    """The AI picture for this book (the same one every time), or None for the drawn bookcase."""
    pics = pictures()
    if style != "ai" or not pics:
        return None
    return pics[seed_for(book_id) % len(pics)]
