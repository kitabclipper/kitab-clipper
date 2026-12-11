"""The "On a table" look: the book standing on a wooden table in front of
library shelves out of focus, filmed by a camera that slowly moves round and
in towards it.

The book, the table and the shelves have real places in space, and every frame
is drawn from where the camera is at that moment, so the shelves (far behind)
shift less than the book, and the page edges widen or narrow as the camera
passes: the depth a single zooming picture cannot give.

The front cover is drawn as one whole picture, only scaled and tilted (as the
bookcase opening does it): never redrawn, cropped, recoloured or covered. The
page edges, board edges, shadows and the reflection in the table are separate
layers around it. The one exception is the "light across the cover" option,
off unless chosen, which lets a soft band of light pass over the cover.

Options (see Options): the book's thickness, a low close camera, and the light
across the cover.

Behind the book: an AI bookcase picture when those are chosen in Settings,
otherwise a real library photo from the picture pack (free to use, no people),
otherwise the app's drawn bookcase, blurred the way a camera lens blurs what it
is not focused on.
"""

from __future__ import annotations

import math
import os
import random
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from . import bookcase, paths

W, H, FPS = 1080, 1920, 30
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Library photos from the picture pack that suit the shelves behind the book
# (checked by hand: shelves of books, no people), by their fingerprint, with
# how tall each photo is in book heights, measured from its shelf spacing (a
# real shelf is about 1.4 books apart), so the shelves show at their true size.
LIBRARY_PHOTOS = {
    "4d24b222054fc9500571655c871469a2934aef69286b62734f815a1e9f263133": 2.0,  # warm glass-fronted bookcase
    "d88afb362a3e9831ce3318bb9f069570e23b9a63f7ffb257b2e9b649b11dbcf0": 1.5,  # leather-bound volumes, close
    "f7e275d878323461a93b77103ba32a5a3e31f3907730f306d3fdbaf218bd34f8": 3.3,  # wooden library shelves
}
AI_PICTURE_HEIGHT = 6.0   # an AI bookcase picture shows four or five shelves
DRAWN_HEIGHT = 8.4        # the drawn bookcase has six shelves
TABLE_FAR = 1.5           # the table's far edge, in book heights behind the cover

# The camera's path for each Movement setting: it starts `orbit[0]` degrees
# to the right of the book, ends `orbit[1]` degrees, and comes `dolly` closer.
MOVES = {
    "off": {"orbit": (18.0, 18.0), "dolly": 0.0},
    "gentle": {"orbit": (22.0, 14.0), "dolly": 0.10},
    "strong": {"orbit": (28.0, 12.0), "dolly": 0.20},
    "fast": {"orbit": (36.0, 12.0), "dolly": 0.24},
}

# Where the cover's centre sits on screen, and its largest size there. Kept
# inside TikTok's safe area and above the captions for the whole move.
FOCUS_X = 540
SAFE_LEFT, SAFE_RIGHT, SAFE_TOP, CAPTION_TOP = 90, 910, 220, 1280


@dataclass(frozen=True)
class Options:
    thickness: str = "auto"   # "auto" (from the page count, else the title), "thin", "medium", "thick"
    low: bool = False         # a low, close camera: the book larger, the table nearly edge on
    light: bool = False       # a soft band of light passing over the cover now and then
    moving: bool = False      # the library behind slides steadily, as if the room turns round the book

    @staticmethod
    def parse(raw: dict | None) -> "Options":
        raw = raw or {}
        thickness = str(raw.get("thickness", "auto"))
        if thickness not in ("auto", "thin", "medium", "thick"):
            thickness = "auto"
        return Options(thickness, bool(raw.get("low")), bool(raw.get("light")), raw.get("background") == "library")


def depth_ratio(thickness: str, pages: str = "", title: str = "") -> float:
    """The book's thickness as a share of its width."""
    fixed = {"thin": 0.06, "medium": 0.10, "thick": 0.17}
    if thickness in fixed:
        return fixed[thickness]
    digits = "".join(ch for ch in str(pages) if ch.isdigit())
    if digits:
        return min(0.22, max(0.04, 0.03 + int(digits[:5]) * 0.00022))  # 300 pages: 0.10, 600: 0.16
    return 0.13 if "hardcover" in title.lower() or "hardback" in title.lower() else 0.10


def library_photo(seed: int):
    """The pack's library photo for this book (the same one every time), skipping
    any held back under Pictures; None when the pack has none of them."""
    from . import stock
    import hashlib

    try:
        found = [p for p in stock.library() if p.origin == "pack" and p.path.is_file()
                 and hashlib.sha256(p.path.read_bytes()).hexdigest() in LIBRARY_PHOTOS]
    except (OSError, ValueError):
        return None
    found.sort(key=lambda p: p.file)
    return found[seed % len(found)] if found else None


# For the moving library: the warm, old-wood photos first, like a classical
# candle-lit library; the bright modern shelves last.
MOVING_LIBRARY_ORDER = ("4d24b222", "d88afb36", "f7e275d8")


def moving_library_photo():
    """The pack's library photo for the moving library (the warmest one there
    is), skipping any held back under Pictures; None when the pack has none."""
    from . import stock
    import hashlib

    try:
        found = {hashlib.sha256(p.path.read_bytes()).hexdigest()[:8]: p for p in stock.library()
                 if p.origin == "pack" and p.path.is_file()}
    except (OSError, ValueError):
        return None
    return next((found[h] for h in MOVING_LIBRARY_ORDER if h in found), None)


# ---------- a camera lens ----------

def _disk(radius: float, shape: tuple[int, int]) -> np.ndarray:
    """A round lens kernel, centred at the corner, for FFT blurring."""
    h, w = shape
    yy = np.fft.fftfreq(h, 1 / h)[:, None]
    xx = np.fft.fftfreq(w, 1 / w)[None, :]
    k = np.clip(radius + 0.5 - np.sqrt(xx ** 2 + yy ** 2), 0, 1).astype(np.float32)
    return k / k.sum()


def lens_blur(img: Image.Image, radius: float) -> Image.Image:
    """Out of focus the way a lens does it: light spread into round discs,
    so bright spots become soft round highlights. Worked on a quarter-size
    copy in linear light, then enlarged (the result is smooth anyway)."""
    w, h = img.size
    q = 4
    small = np.asarray(img.convert("RGB").resize((max(8, w // q), max(8, h // q)), Image.BILINEAR), np.float32) / 255
    lin = small ** 2.2
    lum = lin.mean(axis=2, keepdims=True)
    lin = lin * (1 + 1.6 * np.clip((lum - 0.55) / 0.35, 0, 1) ** 2)  # highlights bloom into discs
    r = max(1.0, radius / q)
    pad = int(r * 2) + 2
    padded = np.pad(lin, ((pad, pad), (pad, pad), (0, 0)), mode="reflect")
    kf = np.fft.rfft2(_disk(r, padded.shape[:2]))
    out = np.stack([np.fft.irfft2(np.fft.rfft2(padded[..., c]) * kf, s=padded.shape[:2]) for c in range(3)], axis=2)
    out = np.clip(out[pad:-pad, pad:-pad], 0, None) ** (1 / 2.2)
    return Image.fromarray(np.clip(out * 255, 0, 255).astype(np.uint8)).resize((w, h), Image.BICUBIC)


# ---------- the camera ----------

def _ease(t: float) -> float:
    """Slow in and out, like a camera on a slider."""
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


class Camera:
    """A pinhole camera at `pos` looking at `target`, with focal length `f`
    in screen pixels and the target drawn at screen point (px, py)."""

    def __init__(self, pos, target, f: float, px: float, py: float):
        self.pos = np.array(pos, float)
        fwd = np.array(target, float) - self.pos
        self.fwd = fwd / np.linalg.norm(fwd)
        right = np.cross([0.0, 1.0, 0.0], self.fwd)
        self.right = right / np.linalg.norm(right)
        self.up = np.cross(self.fwd, self.right)
        self.f, self.px, self.py = f, px, py

    def project(self, p) -> tuple[float, float]:
        v = np.array(p, float) - self.pos
        z = max(1e-6, float(v @ self.fwd))
        return (self.px + self.f * float(v @ self.right) / z, self.py - self.f * float(v @ self.up) / z)

    def ray(self, sx: float, sy: float) -> np.ndarray:
        d = self.fwd + self.right * (sx - self.px) / self.f - self.up * (sy - self.py) / self.f
        return d / np.linalg.norm(d)


# ---------- the scene ----------

class Scene:
    """The book on the table and the shelves behind, ready to draw any frame.

    World units: the book is 1 tall, standing on the table (y = 0) with its
    cover facing the camera in the plane z = 0, centred on x = 0; the pages
    run back to z = depth. The camera is in front (negative z)."""

    def __init__(self, cover: Path, seed: int, background: Path | None, seconds: float,
                 motion: str = "gentle", options: Options | None = None, pages: str = "", title: str = "",
                 back: bool = False):
        self.options = options or Options()
        self.seconds = max(0.1, seconds)
        self.seed = seed
        # The back cover: the book seen from behind, so its pages are on the
        # left. The whole scene is drawn mirror-image (with the picture
        # mirrored too) and each finished frame flipped back, so the picture's
        # own pixels come out exactly as they are.
        self.back = back
        self.focus_x = FOCUS_X + ((W - SAFE_RIGHT) - SAFE_LEFT) if back else FOCUS_X
        with Image.open(cover) as im:
            self.face = ImageOps.exif_transpose(im).convert("RGB")
        if back:
            self.face = ImageOps.mirror(self.face)
        aspect = self.face.width / self.face.height
        self.bh, self.bw = 1.0, aspect
        self.depth = self.bw * depth_ratio(self.options.thickness, pages, title)
        self.move = MOVES.get(motion, MOVES["gentle"])

        low = self.options.low
        self.radius = 2.7 if low else 3.4          # camera distance at the start
        self.height = 0.52 if low else 1.06        # camera height (the book is 1 tall): just above its top
        self.target = (0.0, 0.5, 0.0)
        self.py = 760 if low else 770
        # The cover's largest height on screen, at the end of the move.
        end_h = min(1000 if low else 880, (SAFE_RIGHT - SAFE_LEFT - 110) / aspect)
        self.f = 1.0
        cam = self._camera(1.0)
        ys = [cam.project(p)[1] for p in self._front()]
        self.f = end_h / (max(ys) - min(ys))

        self._build_room(background)
        self._cover_rgba = self.face.convert("RGBA")
        self._mirror = self._reflection_picture()
        # Grain and vignette for the room, which is drawn at half size (it is
        # out of focus anyway) and enlarged; the book is drawn at full size.
        self._grain = [np.random.default_rng(seed + k).normal(0, 3.0, (H // 2, W // 2, 1)).astype(np.float32) for k in range(3)]
        yy, xx = np.mgrid[0:H // 2, 0:W // 2].astype(np.float32) * 2
        vig = 1.06 - 0.42 * (((xx - W / 2) / (W * 0.68)) ** 2 + ((yy - H * 0.42) / (H * 0.72)) ** 2)
        self._vignette = np.clip(vig, 0.5, 1.06)[..., None].astype(np.float32)

    # --- where things are ---

    def _camera(self, p: float) -> Camera:
        """The camera `p` of the way through the move (0 to 1)."""
        e = _ease(p)
        a0, a1 = self.move["orbit"]
        angle = math.radians(a0 + (a1 - a0) * e)
        r = self.radius * (1 - self.move["dolly"] * e)
        tx, ty, tz = self.target
        pos = (tx + r * math.sin(angle), self.height, tz - r * math.cos(angle))
        return Camera(pos, self.target, self.f, self.focus_x, self.py)

    def _front(self):
        b, h = self.bw / 2, self.bh
        return [(-b, h, 0.0), (b, h, 0.0), (b, 0.0, 0.0), (-b, 0.0, 0.0)]

    def cover_quad(self, t: float) -> list[tuple[float, float]]:
        cam = self._camera(t / self.seconds)
        return [cam.project(p) for p in self._front()]

    def cover_box(self, t: float) -> tuple[float, float, float, float]:
        """The box round the cover on screen at `t` seconds (x, y, w, h)."""
        q = self.cover_quad(t)
        xs, ys = [p[0] for p in q], [p[1] for p in q]
        if self.back:  # the frame is flipped back, and the box with it
            xs = [W - x for x in xs]
        return (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))

    # --- the room, made once ---

    def _build_room(self, background: Path | None) -> None:
        poses = [self._camera(p) for p in (0.0, 0.0001, 0.5, 1.0)]
        # The shelves: the photo on a wall behind the table, at its true size,
        # set back as far as it can be while still filling every view.
        if background is not None:
            with Image.open(background) as im:
                back = ImageOps.exif_transpose(im).convert("RGB")
            import hashlib
            height = LIBRARY_PHOTOS.get(hashlib.sha256(Path(background).read_bytes()).hexdigest(), AI_PICTURE_HEIGHT)
        else:
            back, _ = bookcase.draw_bookcase(self.seed, 900, 1500)
            height = DRAWN_HEIGHT
        aspect = back.width / back.height
        moving = self.options.moving
        z, need = TABLE_FAR + 0.3, None
        for cand in np.arange(14.0, TABLE_FAR + 0.29, -0.1):
            x0, x1, y0, y1 = self._wall_view(poses, float(cand))
            # A moving library repeats sideways, so only its height has to fill the view.
            if (moving or (x1 - x0) * 1.06 <= height * aspect) and (y1 - y0) * 1.06 <= height:
                z, need = float(cand), (x0, x1, y0, y1)
                break
        if need is None:  # too close to fill: the photo is shown larger than life instead
            need = self._wall_view(poses, z)
            height = max(height, (need[3] - need[2]) * 1.06, 0 if moving else (need[1] - need[0]) * 1.06 / aspect)
        self.wall_z = z
        x0, x1, y0, y1 = need
        cx, spare = (x0 + x1) / 2, height - (y1 - y0)
        bottom = y0 - spare * 0.35
        self.wall = (cx - height * aspect / 2, cx + height * aspect / 2, bottom, bottom + height)

        # Out of focus as a lens would leave it: more the further behind the book.
        tex_h = min(back.height, 900 if moving else 1600)
        back = back.resize((int(tex_h * aspect), tex_h), Image.LANCZOS) if back.height != tex_h else back
        dist = z + self.radius
        screen_r = 38 * z / (z + self.radius)
        if moving:
            screen_r *= 0.5  # the moving library is kept sharper, like the room in the client's clip
        back = lens_blur(back, max(2.0, screen_r * (tex_h / height) / (self.f / dist)))
        arr = np.asarray(back, np.float32) * np.array([1.04, 0.97, 0.88], np.float32) * 0.92
        if arr.mean() > 100:  # bright rooms brought down to the same evening light
            arr *= 100 / arr.mean()
        # Light falls off towards the top and sides of the wall, as from a lamp by the book.
        yy, xx = np.mgrid[0:arr.shape[0], 0:arr.shape[1]].astype(np.float32)
        fall = 1.05 - 0.35 * ((xx / arr.shape[1] - 0.5) * 1.4) ** 2 - 0.30 * (1 - yy / arr.shape[0]) ** 2
        arr *= np.clip(fall, 0.55, 1.05)[..., None]
        self.wall_tex = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
        self.pan = None
        if moving:
            self._make_moving_wall(need, height, aspect, z)

        # The table: from just in front of the lowest view to a little before the wall.
        near = []
        for cam in poses:
            for sx in (0, W):
                d = cam.ray(sx, H)
                if d[1] < -1e-3:
                    near.append(cam.pos + d * (-cam.pos[1] / d[1]))
        near = np.array(near)
        # Wide enough that its sides never show; its far edge about a book and
        # a half behind, so the shelves show above it as in a real room.
        reach = max(abs(near[:, 0]).max(), 3.0) * 1.3
        self.table = (-reach, reach, near[:, 2].min() - 0.3, TABLE_FAR)
        self.table_tex = self._wood()

    # How fast the moving library slides, in screen pixels a second at the wall.
    PAN_SPEED = 46

    def _make_moving_wall(self, need, height: float, aspect: float, z: float) -> None:
        """Make the wall a long strip of the photo and its mirror image in turn
        (so every join matches), wide enough to slide for the whole video
        without its ends coming into view."""
        width = height * aspect                       # one photo, in world units
        speed = self.PAN_SPEED * (z + self.radius) / self.f
        period = 2 * width                            # photo + mirror: the pattern repeats after this
        view = need[1] - need[0]
        tiles = int(math.ceil((view + period) / width)) + 1
        tile = self.wall_tex
        mirror = ImageOps.mirror(tile)
        strip = Image.new("RGB", (tile.width * tiles, tile.height))
        for k in range(tiles):
            strip.paste(tile if k % 2 == 0 else mirror, (k * tile.width, 0))
        self.wall_tex = strip
        left = need[0] - width * 0.03
        self.wall = (left, left + width * tiles, self.wall[2], self.wall[3])
        self.pan = (speed, period)

    def _wall_at(self, t: float) -> tuple[float, float, float, float]:
        """The wall's rectangle at `t` seconds: sliding left when the library moves."""
        if self.pan is None:
            return self.wall
        speed, period = self.pan
        shift = (speed * t) % period
        x0, x1, y0, y1 = self.wall
        return (x0 - shift, x1 - shift, y0, y1)

    def _wall_view(self, poses, z: float) -> tuple[float, float, float, float]:
        """The part of a wall at depth `z` that any of the camera's views can
        see above the table's far edge (x0, x1, y0, y1)."""
        pts = []
        for cam in poses:
            (ax, ay), (bx, by) = cam.project((-1.0, 0.0, TABLE_FAR)), cam.project((1.0, 0.0, TABLE_FAR))
            slope = (by - ay) / (bx - ax)
            y_left = min(H, ay - slope * ax + 80)
            y_right = min(H, ay + slope * (W - ax) + 80)
            for sx, sy in ((0, 0), (W, 0), (0, y_left), (W, y_right)):
                d = cam.ray(sx, sy)
                pts.append(cam.pos + d * ((z - cam.pos[2]) / d[2]))
        pts = np.array(pts)
        return pts[:, 0].min(), pts[:, 0].max(), pts[:, 1].min(), pts[:, 1].max()

    def _wood(self) -> Image.Image:
        """The table top as a picture in table space: x across, from the far
        edge (top row) to the near edge (bottom row). Boards run across, the
        grain along them; the book's shadows and a pool of light are painted
        in, so they move with the table."""
        x0, x1, zn, zf = self.table
        tw, th = 2400, 1400
        rng = np.random.default_rng(self.seed)
        uu = np.linspace(x0, x1, tw, dtype=np.float32)[None, :]
        zz = np.linspace(zf, zn, th, dtype=np.float32)[:, None]
        board_w = 0.30
        board = np.floor(zz / board_w).astype(np.int32) + 50
        within = (zz / board_w) % 1.0
        tones = np.random.default_rng(self.seed + 1).uniform(0.93, 1.07, 400).astype(np.float32)
        tone = tones[np.clip(board, 0, 399)]

        def noise(h, w, blur):
            n = rng.normal(0, 1, (h, w)).astype(np.float32)
            img = Image.fromarray(((n * 40) + 128).clip(0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(blur))
            a = np.asarray(img, np.float32) / 128 - 1
            return a / (a.std() + 1e-6)

        tex = noise(256, 2048, 1.2)
        ti = np.broadcast_to((within * 255).astype(np.int32), (th, tw))
        tj = ((uu * 260 + board * 137) % 2048).astype(np.int32)
        grain = tex[ti, tj]
        streaks = np.sin(within * 40 + grain * 1.6 + board * 1.7)
        shade = tone * (1 + 0.11 * streaks + 0.08 * grain)
        seam = np.clip(1 - np.minimum(within, 1 - within) * 60, 0, 1)
        shade = shade * (1 - 0.22 * seam * tones[np.clip(board + 7, 0, 399)])
        # Light: a warm pool round the book, falling off towards the camera and sides.
        pool = np.exp(-(uu / 2.2) ** 2 - ((zz - 0.4) / 2.6) ** 2)
        arr = np.array([132, 84, 50], np.float32) * (shade * (0.40 + 0.80 * pool))[..., None]
        img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))

        # The book's shadows, painted onto the table: dark right under it, a
        # soft one cast back and to the right (light from the front left).
        to_px = lambda x, z: ((x - x0) / (x1 - x0) * tw, (zf - z) / (zf - zn) * th)
        b, d = self.bw / 2, self.depth
        sh = Image.new("L", (tw, th), 0)
        sd = ImageDraw.Draw(sh)
        sd.polygon([to_px(-b, 0), to_px(b, 0), to_px(b + 0.35, d + 0.9), to_px(-b + 0.45, d + 0.9)], fill=150)
        sh = sh.filter(ImageFilter.GaussianBlur(tw * 0.012))
        ao = Image.new("L", (tw, th), 0)
        ImageDraw.Draw(ao).rectangle([*to_px(-b - 0.012, d + 0.03), *to_px(b + 0.012, -0.008)], fill=200)
        ao = ao.filter(ImageFilter.GaussianBlur(tw * 0.0018))
        dark = Image.new("RGB", (tw, th), (14, 7, 3))
        img.paste(dark, (0, 0), sh)
        img.paste(dark, (0, 0), ao)

        # Out of focus far from the book (the far end, and the part nearest the camera).
        soft = img.filter(ImageFilter.GaussianBlur(5))
        softer = img.filter(ImageFilter.GaussianBlur(11))
        dist = np.abs(zz - d / 2)
        img.paste(soft, (0, 0), Image.fromarray((np.clip((dist - 0.6) / 1.2, 0, 1) * 255).astype(np.uint8).repeat(tw, 1)))
        img.paste(softer, (0, 0), Image.fromarray((np.clip((dist - 2.0) / 2.0, 0, 1) * 255).astype(np.uint8).repeat(tw, 1)))
        return img

    def _reflection_picture(self) -> Image.Image:
        """The cover upside down and fading out, for its faint reflection in the table."""
        w = 400
        h = max(8, int(w / self.bw))
        flipped = ImageOps.flip(self.face.resize((w, h), Image.BILINEAR)).filter(ImageFilter.GaussianBlur(3)).convert("RGBA")
        a = (np.clip(1 - np.arange(h, dtype=np.float32) / (h * 0.32), 0, 1) ** 2 * 0.22 * 255).astype(np.uint8)
        flipped.putalpha(Image.fromarray(a[:, None].repeat(w, 1)))
        return flipped

    # --- drawing ---

    @staticmethod
    def _warp(frame: Image.Image, picture: Image.Image, quad, resample=Image.BILINEAR) -> None:
        xs = [p[0] for p in quad]; ys = [p[1] for p in quad]
        x0, y0 = max(0, int(min(xs)) - 1), max(0, int(min(ys)) - 1)
        x1, y1 = min(frame.width, int(max(xs)) + 2), min(frame.height, int(max(ys)) + 2)
        if x1 <= x0 or y1 <= y0:
            return
        local = [(x - x0, y - y0) for x, y in quad]
        warped = picture.transform((x1 - x0, y1 - y0), Image.PERSPECTIVE,
                                   bookcase._coeffs(local, picture.width, picture.height), resample, fillcolor=(0, 0, 0, 0))
        frame.alpha_composite(warped, (x0, y0))

    def _draw_table(self, room: Image.Image, project) -> None:
        """The table top. Its near corners can be behind the camera when it is
        low and close, so the mapping comes from four points by the book
        (always in front) and the table is cut off at its far edge on screen."""
        x0, x1, zn, zf = self.table
        tw, th = self.table_rgba.size
        to_tex = lambda x, z: ((x - x0) / (x1 - x0) * tw, (zf - z) / (zf - zn) * th)
        world = [(-0.5, 0.0, 0.0), (0.5, 0.0, 0.0), (0.5, 0.0, -0.6), (-0.5, 0.0, -0.6)]
        screen = [project(p) for p in world]
        tex = [to_tex(p[0], p[2]) for p in world]
        a, b = [], []
        for (x, y), (u, v) in zip(screen, tex):
            a.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); b.append(u)
            a.append([0, 0, 0, x, y, 1, -v * x, -v * y]); b.append(v)
        coeffs = np.linalg.solve(np.array(a, float), np.array(b, float)).tolist()
        # The far edge on screen, extended to the sides of the picture.
        (ax, ay), (bx, by) = project((-1.0, 0.0, zf)), project((1.0, 0.0, zf))
        slope = (by - ay) / (bx - ax)
        y_left, y_right = ay - slope * ax, ay + slope * (room.width - ax)
        top = max(0, int(min(y_left, y_right)) - 1)
        if top >= room.height:
            return
        size = (room.width, room.height - top)
        # The same mapping for a picture starting `top` rows down: PIL's
        # u = (a x + b y + c) / (g x + h y + 1), with y moved by `top`, rescaled
        # so the denominator's constant stays 1.
        g, h = coeffs[6], coeffs[7]
        k = 1 + h * top
        shift = [coeffs[0] / k, coeffs[1] / k, (coeffs[2] + coeffs[1] * top) / k,
                 coeffs[3] / k, coeffs[4] / k, (coeffs[5] + coeffs[4] * top) / k, g / k, h / k]
        warped = self.table_rgba.transform(size, Image.PERSPECTIVE, shift, Image.BILINEAR, fillcolor=(0, 0, 0, 0))
        mask = Image.new("L", size, 0)
        ImageDraw.Draw(mask).polygon([(0, y_left - top), (size[0], y_right - top), size, (0, size[1])], fill=255)
        alpha = Image.fromarray(np.minimum(np.asarray(warped.getchannel("A")), np.asarray(mask)))
        warped.putalpha(alpha)
        room.alpha_composite(warped, (0, top))
        ImageDraw.Draw(room).line([(0, y_left), (room.width, y_right)], fill=(168, 118, 78, 200), width=1)

    @staticmethod
    def _poly(frame: Image.Image, pts, rgba) -> None:
        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
        x0, y0 = max(0, int(min(xs)) - 1), max(0, int(min(ys)) - 1)
        x1, y1 = min(frame.width, int(max(xs)) + 2), min(frame.height, int(max(ys)) + 2)
        if x1 <= x0 or y1 <= y0:
            return
        layer = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
        ImageDraw.Draw(layer).polygon([(x - x0, y - y0) for x, y in pts], fill=rgba)
        frame.alpha_composite(layer, (x0, y0))

    def _board(self) -> tuple[int, int, int]:
        arr = np.asarray(self.face.resize((40, 60), Image.BILINEAR), np.float32)
        edge = np.concatenate([arr[:, -3:].reshape(-1, 3), arr[:3].reshape(-1, 3), arr[-3:].reshape(-1, 3)])
        return tuple(int(c * 0.78) for c in edge.mean(0))

    def _light_band(self, t: float) -> Image.Image | None:
        """A soft band of light sliding across the cover: once every 9 seconds, taking 3."""
        phase = (t % 9.0) / 3.0
        if not self.options.light or phase >= 1.0:
            return None
        w, h = 360, max(8, int(360 / self.bw))
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        pos = -0.4 + 1.8 * _ease(phase)  # from off the left edge to off the right
        diag = xx / w + (yy / h) * 0.35
        a = np.exp(-((diag - pos) / 0.12) ** 2) * 0.20
        band = Image.new("RGBA", (w, h), (255, 246, 228, 0))
        band.putalpha(Image.fromarray((a * 255).astype(np.uint8)))
        return band

    def frame(self, t: float) -> Image.Image:
        cam = self._camera(t / self.seconds)
        P = cam.project
        half = lambda p: tuple(v / 2 for v in P(p))

        # The room, at half size: shelves, table, the book's reflection.
        room = Image.new("RGBA", (W // 2, H // 2), (20, 12, 8, 255))
        x0, x1, y0, y1 = self._wall_at(t)
        z = self.wall_z
        self._warp(room, self.wall_tex, [half((x0, y1, z)), half((x1, y1, z)), half((x1, y0, z)), half((x0, y0, z))])
        self._draw_table(room, half)
        b, h, d = self.bw / 2, self.bh, self.depth
        self._warp(room, self._mirror, [half((-b, 0, 0)), half((b, 0, 0)), half((b, -h, 0)), half((-b, -h, 0))])
        room = room.convert("RGB").filter(ImageFilter.GaussianBlur(0.7))  # smooth edges before enlarging
        arr = np.asarray(room, np.float32) * self._vignette + self._grain[int(t * FPS) % len(self._grain)]
        img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).resize((W, H), Image.BILINEAR).convert("RGBA")

        # The book, at full size: the fore-edge and the top where the camera
        # can see them, then the cover.
        board = self._board_rgb
        dark = tuple(int(c * 0.62) for c in board)
        rim = 0.14
        if cam.pos[0] > b:
            self._poly(img, [P((b, h, 0)), P((b, h, d)), P((b, 0, d)), P((b, 0, 0))], dark + (255,))
            inset = 0.012
            span = 1 - rim - 0.06
            for k in range(12):
                za, zb = d * (0.06 + span * k / 12), d * (0.06 + span * (k + 1) / 12)
                f = 0.80 - 0.24 * k / 11
                self._poly(img, [P((b, h - inset, za)), P((b, h - inset, zb)), P((b, inset, zb)), P((b, inset, za))],
                           (int(226 * f), int(214 * f), int(188 * f), 255))
            draw = ImageDraw.Draw(img)
            for zline in self._page_lines:
                zl = d * (0.06 + span * zline)
                draw.line([P((b, h - inset, zl)), P((b, inset, zl))], fill=(132, 120, 98, 255), width=1)
        if cam.pos[1] > h:
            self._poly(img, [P((-b, h, 0)), P((b, h, 0)), P((b, h, d)), P((-b, h, d))], board + (255,))
            self._poly(img, [P((-b + 0.02, h, 0.06 * d)), P((b - 0.012, h, 0.06 * d)), P((b - 0.012, h, (1 - rim) * d)),
                             P((-b + 0.02, h, (1 - rim) * d))], (218, 207, 182, 255))
        # A dark contact line where the book meets the table.
        ImageDraw.Draw(img).line([P((-b, 0, 0)), P((b, 0, 0)), P((b, 0, d))], fill=(10, 5, 2, 255), width=3)

        quad = [P(p) for p in self._front()]
        self._warp(img, self._cover_rgba, quad, Image.BICUBIC)
        band = self._light_band(t)
        if band is not None:
            self._warp(img, band, quad)
        img = img.convert("RGB")
        return ImageOps.mirror(img) if self.back else img

    def prepare(self) -> "Scene":
        self.table_rgba = self.table_tex.convert("RGBA")
        self.wall_tex = self.wall_tex.convert("RGBA")
        self._board_rgb = self._board()
        rng = random.Random(self.seed)
        self._page_lines = sorted(rng.uniform(0.03, 0.97) for _ in range(22))
        return self


def make_scene(cover: Path, seed: int, background: Path | None, seconds: float, motion: str = "gentle",
               options: Options | None = None, pages: str = "", title: str = "", back: bool = False) -> Scene:
    return Scene(cover, seed, background, seconds, motion, options, pages, title, back).prepare()


def make_clip(scene: Scene, out: Path, workers: int | None = None) -> Path:
    """Writes the scene as a silent video of scene.seconds. The frames are
    shared out between a few threads, each with its own encoder, and the
    pieces joined at the end (no re-encoding)."""
    frames = max(1, round(scene.seconds * FPS))
    workers = workers or max(1, min(4, (os.cpu_count() or 2) // 2))
    bounds = [round(frames * k / workers) for k in range(workers + 1)]
    parts = [out.with_name(f"{out.stem}-part{k}.mp4") for k in range(workers)]
    errors: list[str] = []

    def run(k: int) -> None:
        ff = subprocess.Popen(
            [str(paths.FFMPEG), "-y", "-hide_banner", "-loglevel", "error",
             "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
             "-x264-params", "no-fast-pskip=1:deadzone-inter=0", str(parts[k])],
            stdin=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=_NO_WINDOW,
        )
        try:
            for n in range(bounds[k], bounds[k + 1]):
                ff.stdin.write(scene.frame(n / FPS).tobytes())
            ff.stdin.close()
            if ff.wait() != 0:
                errors.append(ff.stderr.read().decode(errors="replace").strip())
        except Exception as e:  # noqa: BLE001 - reported below
            errors.append(str(e))
        finally:
            if ff.poll() is None:
                ff.kill()

    threads = [threading.Thread(target=run, args=(k,)) for k in range(workers)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    if errors:
        raise RuntimeError(f"making the On a table scene failed: {errors[0]}")
    listing = out.with_name(f"{out.stem}-parts.txt")
    listing.write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
    subprocess.run([str(paths.FFMPEG), "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0",
                    "-i", str(listing), "-c", "copy", str(out)], check=True, capture_output=True,
                   creationflags=_NO_WINDOW, cwd=out.parent)
    for p in parts:
        p.unlink(missing_ok=True)
    listing.unlink(missing_ok=True)
    return out
