"""The opening shot: the book coming off a bookcase.

A bookcase fills the screen with the book standing face-out on the middle
shelf. The book lifts off the shelf, turns to face the camera and flies to
exactly where the cover sits in the video's first shot, and the opening fades
into it. About 2.4 seconds, played while the title is read, so the video's
length does not change.

The cover is only ever moved, scaled and tilted as one whole picture; it is
never redrawn, cropped or recoloured. The book's page edges and shadow are
separate layers drawn behind it.

The bookcase is drawn here (no download, no cost: plain spines, no writing,
no people), or is one of the AI bookcase pictures made in Settings (see
imagegen.py), which are made once and reused, so a video never costs anything.
"""

from __future__ import annotations

import math
import random
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from . import paths

W, H, FPS = 1080, 1920, 30
SECONDS = 2.4
MIN_SECONDS = 1.6
FADE = 0.4
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Muted cloth and leather colours for the drawn spines.
_SPINES = [(110, 32, 38), (38, 52, 92), (34, 70, 52), (150, 110, 48), (92, 58, 38), (58, 64, 72),
           (196, 184, 156), (28, 28, 32), (120, 78, 96), (70, 96, 110), (140, 64, 40)]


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


def draw_bookcase(seed: int, w: int, h: int) -> tuple[Image.Image, Shelf]:
    rng = random.Random(seed)
    img = Image.new("RGB", (w, h), (34, 24, 18))
    d = ImageDraw.Draw(img)
    wood = rng.choice([(92, 60, 36), (70, 44, 28), (110, 74, 44), (56, 38, 26)])
    post = int(w * 0.06)
    shelves = 6
    top, bottom = int(h * 0.04), int(h * 0.98)
    gap = (bottom - top) / shelves
    board = int(gap * 0.09)
    middle = shelves // 2  # the face-out book's shelf
    gap_w = int(w * 0.30)
    face_x = w // 2 + rng.randint(-int(w * 0.04), int(w * 0.04))

    for s in range(shelves):
        y0 = int(top + s * gap)
        y1 = int(top + (s + 1) * gap) - board
        # The back of the bookcase, darker towards the top of each shelf.
        for y in range(y0, y1):
            k = 0.55 + 0.45 * (y - y0) / max(1, y1 - y0)
            d.line([(post, y), (w - post, y)], fill=tuple(int(c * 0.45 * k) for c in wood))
        x = post + rng.randint(0, 12)
        while x < w - post - 20:
            if s == middle and face_x - gap_w // 2 < x < face_x + gap_w // 2:
                x = face_x + gap_w // 2  # room for the face-out book
                continue
            bw = rng.randint(int(w * 0.024), int(w * 0.058))
            bh = int((y1 - y0) * rng.uniform(0.62, 0.93))
            if rng.random() < 0.07:
                x += rng.randint(10, 40)  # a small gap now and then
                continue
            base = rng.choice(_SPINES)
            col = tuple(max(0, min(255, int(c * rng.uniform(0.8, 1.15)))) for c in base)
            bx1 = min(x + bw, w - post)
            for i, xx in enumerate(range(x, bx1)):
                f = 0.7 + 0.3 * math.sin(math.pi * i / max(1, bw - 1))  # rounded spine
                d.line([(xx, y1 - bh), (xx, y1)], fill=tuple(int(c * f) for c in col))
            if rng.random() < 0.55:
                gold = (176, 142, 72) if sum(col) < 400 else (90, 70, 40)
                for yy in (y1 - bh + int(bh * 0.1), y1 - int(bh * 0.1)):
                    d.rectangle([x + 3, yy, bx1 - 3, yy + 3], fill=gold)
            x = bx1 + rng.randint(0, 3)
        # The shelf board, lit along its front edge.
        d.rectangle([0, y1, w, y1 + board], fill=wood)
        d.rectangle([0, y1, w, y1 + 3], fill=tuple(min(255, int(c * 1.35)) for c in wood))
        d.rectangle([0, y1 + board - 4, w, y1 + board], fill=tuple(int(c * 0.6) for c in wood))
    # The sides of the bookcase.
    for x0 in (0, w - post):
        for i in range(post):
            f = 0.75 + 0.25 * math.sin(math.pi * i / post)
            d.line([(x0 + i, 0), (x0 + i, h)], fill=tuple(int(c * f) for c in wood))

    # Fine grain and a warm light from above, darker at the edges.
    arr = np.asarray(img).astype(np.float32)
    arr *= np.random.default_rng(seed).normal(1.0, 0.025, (h, w, 1)).astype(np.float32)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    light = 1.15 - 0.55 * (((xx - w / 2) / (w * 0.75)) ** 2 + ((yy - h * 0.42) / (h * 0.7)) ** 2)
    arr *= np.clip(light, 0.35, 1.15)[..., None]
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    shelf_top = int(top + (middle + 1) * gap) - board
    return img, Shelf(face_x, shelf_top, gap - board)


def picture_bookcase(picture: Path, w: int, h: int) -> tuple[Image.Image, Shelf]:
    """An AI bookcase picture, filling the frame. Its shelves are not known,
    so the book stands a little below the middle, with its own shadow."""
    with Image.open(picture) as im:
        img = ImageOps.fit(ImageOps.exif_transpose(im).convert("RGB"), (w, h), Image.LANCZOS)
    return img, Shelf(w / 2, h * 0.6, h * 0.15)


# ---------- moving the book ----------

def _ease(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return 4 * t ** 3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


def _quad(cx: float, cy: float, bw: float, bh: float, angle: float, depth: float = 0.0) -> list[tuple[float, float]]:
    """Corners (top-left, top-right, bottom-right, bottom-left) of a book face
    of bw x bh centred at (cx, cy), turned `angle` radians about its upright
    axis (right edge away from the viewer) and `depth` pixels behind."""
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


def _polygon(frame: Image.Image, quad, fill) -> None:
    layer = Image.new("RGBA", frame.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).polygon(quad, fill=fill)
    frame.alpha_composite(layer)


def _shadow(size: tuple[int, int], cx: float, cy: float, rw: float, rh: float, alpha: int) -> Image.Image:
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).ellipse([cx - rw, cy - rh, cx + rw, cy + rh], fill=(0, 0, 0, alpha))
    return layer.filter(ImageFilter.GaussianBlur(max(4, rh * 0.8)))


def make_clip(cover: Path, end_rect: tuple[float, float, float, float], out: Path, seed: int,
              background: Path | None = None, seconds: float = SECONDS) -> Path:
    """Writes the opening as a silent video. `end_rect` (x, y, w, h) is where
    the cover is, at full frame size, the moment the opening ends."""
    with Image.open(cover) as im:
        face = ImageOps.exif_transpose(im).convert("RGB")
    bg_w, bg_h = int(W * 1.12), int(H * 1.12)
    back, shelf = picture_bookcase(background, bg_w, bg_h) if background else draw_bookcase(seed, bg_w, bg_h)
    aspect = face.width / face.height

    # Start: face-out on the shelf, leaning back a little.
    start_h = shelf.room * 0.86
    start_w = start_h * aspect
    if start_w > bg_w * 0.26:
        start_w = bg_w * 0.26; start_h = start_w / aspect
    ex, ey, ew, eh = end_rect
    thick = max(6.0, start_w * 0.09)
    frames = max(2, round(seconds * FPS))
    cam_zoom = 1.06

    ff = subprocess.Popen(
        [str(paths.FFMPEG), "-y", "-hide_banner", "-loglevel", "error",
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", str(out)],
        stdin=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=_NO_WINDOW,
    )
    try:
        for n in range(frames):
            t = n / FPS
            pull = _ease((t - 0.3) / 0.45)  # comes off the shelf
            fly = _ease((t - 0.6) / max(0.3, seconds - 0.75))  # to where the cover sits

            # The camera eases in towards the shelf; the bookcase softens behind the book.
            z = 1 + (cam_zoom - 1) * _ease(t / seconds)
            vw, vh = bg_w / z, bg_h / z  # same shape as the frame
            left = (bg_w - vw) * (shelf.x / bg_w)
            top = (bg_h - vh) * (shelf.y / bg_h)
            view = back.crop((int(left), int(top), int(left + vw), int(top + vh))).resize((W, H), Image.BILINEAR)
            blur = 7 * fly
            if blur > 0.3:
                small = view.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(blur / 4))
                view = Image.blend(view, small.resize((W, H), Image.BILINEAR), min(1.0, fly * 1.4))
            frame = view.convert("RGBA")

            # Shelf position in frame pixels.
            sx = (shelf.x - left) * W / vw
            sy = (shelf.y - top) * H / vh
            scale = W / vw
            s_w, s_h = start_w * scale * (1 + 0.08 * pull), start_h * scale * (1 + 0.08 * pull)
            s_cx, s_cy = sx, sy - s_h / 2 - 0.10 * s_h * pull

            # Size grows evenly on a log scale; position follows with a slight arc.
            bh = math.exp(math.log(s_h) + (math.log(eh) - math.log(s_h)) * fly)
            bw = bh * aspect
            cx = s_cx + (ex + ew / 2 - s_cx) * fly
            cy = s_cy + (ey + eh / 2 - s_cy) * fly - math.sin(math.pi * fly) * 60
            angle = math.radians(24) * (1 - fly) * (0.4 + 0.6 * pull)

            on_shelf = 1 - fly
            frame.alpha_composite(_shadow(frame.size, cx + 6, cy + bh / 2 + 4, bw * 0.55, max(6, bh * 0.04),
                                          int(150 * on_shelf + 60 * fly)))
            if fly < 0.995:
                # The fore-edge: the pages, seen on the side turned away.
                d = thick * bh / start_h  # the book's thickness grows with it
                outer = _quad(cx, cy, bw, bh, angle, depth=d)
                inner = _quad(cx, cy, bw, bh, angle)
                pages = [inner[1], outer[1], outer[2], inner[2]]
                _polygon(frame, pages, (232, 224, 204, 255))
                for k in range(1, 6):  # faint page lines
                    a = k / 6
                    p0 = (inner[1][0] + (outer[1][0] - inner[1][0]) * a, inner[1][1] + (outer[1][1] - inner[1][1]) * a)
                    p1 = (inner[2][0] + (outer[2][0] - inner[2][0]) * a, inner[2][1] + (outer[2][1] - inner[2][1]) * a)
                    ImageDraw.Draw(frame).line([p0, p1], fill=(200, 190, 168, 255), width=1)
            _paste_quad(frame, face, _quad(cx, cy, bw, bh, angle))
            ff.stdin.write(frame.convert("RGB").tobytes())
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
