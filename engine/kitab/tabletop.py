"""The "On a table" look: the book standing on a wooden table in front of
softly blurred library shelves, while the camera slowly moves in.

One still picture is made here, larger than the screen, and the renderer moves
in on it (see render._push_in). The front cover is pasted in as one whole
picture, only scaled: never redrawn, cropped, recoloured or covered. The page
edges, the cover's board edges and the shadows are separate shapes drawn
around it.

The shelves are the drawn bookcase (no download, no cost, no writing, no
people), or one of the AI bookcase pictures made in Settings, blurred as if
by a camera focused on the book.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from . import bookcase

W, H = 1080, 1920
SCALE = 1.25  # the still is this much larger than the screen, so moving in stays sharp
SW, SH = int(W * SCALE), int(H * SCALE)

# Where the book stands on screen before the camera moves in. It sits inside
# TikTok's safe area and above the captions even at the strongest zoom.
BOOK_MAX_W, BOOK_MAX_H = 600, 820
BOOK_BOTTOM = 1170
TABLE_TOP = 1000  # the far edge of the table on screen

ZOOM = {"off": 1.0, "gentle": 1.10, "strong": 1.20}


@dataclass(frozen=True)
class Placement:
    """The cover's rectangle on screen (x, y, w, h) before any zoom, and the
    point the camera moves in on (the cover's centre)."""
    x: float
    y: float
    w: float
    h: float

    @property
    def focus(self) -> tuple[float, float]:
        return self.x + self.w / 2, self.y + self.h / 2


def placement(cover: Path) -> Placement:
    with Image.open(cover) as im:
        w, h = ImageOps.exif_transpose(im).size
    r = min(BOOK_MAX_W / w, BOOK_MAX_H / h)
    bw, bh = w * r, h * r
    return Placement((W - bw) / 2, BOOK_BOTTOM - bh, bw, bh)


def zoomed_rect(place: Placement, zoom: float) -> tuple[float, float, float, float]:
    """The cover's rectangle once the camera has moved in by `zoom` (the focus stays put)."""
    fx, fy = place.focus
    return (fx + (place.x - fx) * zoom, fy + (place.y - fy) * zoom, place.w * zoom, place.h * zoom)


# ---------- drawing ----------

def _shelves(seed: int, background: Path | None) -> Image.Image:
    """The library behind the book, out of focus and warmly lit."""
    if background is not None:
        back, _ = bookcase.picture_bookcase(background, SW, SH)
    else:
        back, _ = bookcase.draw_bookcase(seed, SW, SH)
    # Out of focus: blurred at a quarter size (much faster, same look).
    small = back.resize((SW // 4, SH // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(4.5))
    arr = np.asarray(small.resize((SW, SH), Image.BICUBIC), np.float32)
    arr *= np.array([1.06, 0.97, 0.84], np.float32) * 0.82  # warm, a little darker than the book

    # A few warm lamp glows in the distance.
    rng = random.Random(seed ^ 0x5EED)
    glow = Image.new("L", (SW, SH), 0)
    d = ImageDraw.Draw(glow)
    for _ in range(9):
        x = rng.uniform(0.05, 0.95) * SW
        y = rng.uniform(0.08, 0.45) * SH
        r = rng.uniform(0.025, 0.06) * SW
        d.ellipse([x - r, y - r, x + r, y + r], fill=rng.randint(40, 90))
    glow = np.asarray(glow.filter(ImageFilter.GaussianBlur(SW * 0.012)), np.float32)[..., None] / 255
    arr = arr + (255 - arr) * glow * np.array([1.0, 0.82, 0.55], np.float32)

    # Darker towards the edges, so the eye goes to the book.
    yy, xx = np.mgrid[0:SH, 0:SW].astype(np.float32)
    v = ((xx - SW / 2) / (SW * 0.7)) ** 2 + ((yy - SH * 0.4) / (SH * 0.62)) ** 2
    arr *= np.clip(1.08 - 0.55 * v, 0.45, 1.08)[..., None]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def _table(seed: int, top: int) -> Image.Image:
    """A warm wooden table top from `top` down: grain along its length,
    lighter and softer at the far edge, darker towards the camera."""
    h = SH - top
    rng = np.random.default_rng(seed)
    grain = rng.normal(0, 1, (h // 3 + 1, 24)).astype(np.float32)
    grain = np.asarray(Image.fromarray(((grain * 40) + 128).clip(0, 255).astype(np.uint8)).resize((SW, h), Image.BICUBIC),
                       np.float32) / 128 - 1
    fine = rng.normal(0, 1, (h, SW // 6)).astype(np.float32)
    fine = np.asarray(Image.fromarray(((fine * 30) + 128).clip(0, 255).astype(np.uint8)).resize((SW, h), Image.BILINEAR),
                      np.float32) / 128 - 1
    t = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    light = 1.05 - 0.55 * t ** 0.8
    base = np.array([128, 82, 48], np.float32)
    arr = base * (light * (1 + 0.10 * grain + 0.05 * fine))[..., None]
    xx = np.linspace(-1, 1, SW, dtype=np.float32)[None, :]
    arr *= np.clip(1 - 0.28 * xx ** 2, 0, 1)[..., None]
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    # The far part of the table is a little out of focus too.
    soft = img.filter(ImageFilter.GaussianBlur(5))
    mask = Image.fromarray((np.clip(1 - t / 0.25, 0, 1) * 255).astype(np.uint8).repeat(SW, 1))
    img.paste(soft, (0, 0), mask)
    # A thin lit far edge.
    ImageDraw.Draw(img).rectangle([0, 0, SW, 3], fill=(176, 124, 80))
    return img


def _board_colour(face: Image.Image) -> tuple[int, int, int]:
    """The cover's own edge colour, read (never changed) for the board edges."""
    small = face.resize((40, 60), Image.BILINEAR)
    arr = np.asarray(small, np.float32)
    edge = np.concatenate([arr[:, -3:].reshape(-1, 3), arr[:3].reshape(-1, 3), arr[-3:].reshape(-1, 3)])
    return tuple(int(c * 0.8) for c in edge.mean(0))


def _poly(img: Image.Image, pts, rgba) -> None:
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).polygon(pts, fill=rgba)
    img.alpha_composite(layer)


def _lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def compose(cover: Path, out: Path, seed: int, background: Path | None = None) -> Placement:
    """Writes the still (SW x SH) to `out` and returns where the cover sits on screen."""
    with Image.open(cover) as im:
        face = ImageOps.exif_transpose(im).convert("RGB")
    place = placement(cover)
    s = SCALE
    x, y, w, h = place.x * s, place.y * s, place.w * s, place.h * s

    img = _shelves(seed, background).convert("RGBA")
    top = int(TABLE_TOP * s)
    img.paste(_table(seed, top), (0, top))

    # The book's depth, seen from a little above and to the right: the top
    # and the fore-edge (pages) show, receding up and to the right.
    depth = (w * 0.065, -w * 0.03)
    TL, TR, BR, BL = (x, y), (x + w, y), (x + w, y + h), (x, y + h)
    back = lambda p: (p[0] + depth[0], p[1] + depth[1])

    # Shadows on the table: a long soft one falling back and to the right,
    # and a dark contact line where the book stands.
    shadow = Image.new("L", img.size, 0)
    sd = ImageDraw.Draw(shadow)
    sd.polygon([BL, BR, (BR[0] + w * 0.30, BR[1] - h * 0.10), (BL[0] + w * 0.38, BL[1] - h * 0.10)], fill=150)
    shadow = shadow.filter(ImageFilter.GaussianBlur(w * 0.06))
    img.paste(Image.new("RGBA", img.size, (18, 8, 4, 255)), (0, 0), shadow)
    contact = Image.new("L", img.size, 0)
    ImageDraw.Draw(contact).line([(BL[0] - 4, BL[1] + 2), (back(BR)[0], back(BR)[1] + 2)], fill=220, width=int(w * 0.025))
    img.paste(Image.new("RGBA", img.size, (10, 4, 2, 255)), (0, 0), contact.filter(ImageFilter.GaussianBlur(w * 0.012)))

    board = _board_colour(face)
    dark_board = tuple(int(c * 0.7) for c in board)
    rim = 0.14  # how much of the depth the back board takes

    # Fore-edge (right side): back board, then the pages, a little shaded.
    _poly(img, [TR, back(TR), back(BR), BR], dark_board + (255,))
    p0, p1 = _lerp(TR, back(TR), 0.08), _lerp(TR, back(TR), 1 - rim)
    q0, q1 = _lerp(BR, back(BR), 0.08), _lerp(BR, back(BR), 1 - rim)
    inset = h * 0.012
    pages = [(p0[0], p0[1] + inset), (p1[0], p1[1] + inset), (q1[0], q1[1] - inset), (q0[0], q0[1] - inset)]
    # The pages, in shade (the light comes from the front left), darker
    # towards the back, with faint page lines.
    for k in range(12):
        a0, a1 = _lerp(pages[0], pages[1], k / 12), _lerp(pages[0], pages[1], (k + 1) / 12)
        b0, b1 = _lerp(pages[3], pages[2], k / 12), _lerp(pages[3], pages[2], (k + 1) / 12)
        f = 0.80 - 0.22 * k / 11
        _poly(img, [a0, a1, b1, b0], (int(226 * f), int(214 * f), int(188 * f), 255))
    lines = ImageDraw.Draw(img)
    for k in range(1, 8):
        a = _lerp(pages[0], pages[1], k / 8)
        b = _lerp(pages[3], pages[2], k / 8)
        lines.line([a, b], fill=(140, 128, 106, 255), width=1)

    # Top: back board, then the page tops, lit a little brighter.
    _poly(img, [TL, back(TL), back(TR), TR], board + (255,))
    t0, t1 = _lerp(TL, back(TL), 0.08), _lerp(TL, back(TL), 1 - rim)
    u0, u1 = _lerp(TR, back(TR), 0.08), _lerp(TR, back(TR), 1 - rim)
    tops = [(t0[0] + w * 0.02, t0[1]), (t1[0] + w * 0.02, t1[1]), (u1[0] - w * 0.01, u1[1]), (u0[0] - w * 0.01, u0[1])]
    _poly(img, tops, (214, 204, 180, 255))

    # The cover itself, whole and untouched, only scaled.
    img.alpha_composite(face.resize((round(w), round(h)), Image.LANCZOS).convert("RGBA"), (round(x), round(y)))
    out.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out, quality=95)
    return place
