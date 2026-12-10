"""The "On a table" look: the book standing on a wooden table in front of
library shelves softly out of focus, while the camera slowly moves in.

One still picture is made here, larger than the screen, and the renderer moves
in on it (see render._push_in). The front cover is pasted in as one whole
picture, only scaled: never redrawn, cropped, recoloured or covered. The page
edges, board edges, shadows and the faint reflection in the table are separate
layers drawn around it.

Behind the book: an AI bookcase picture when those are chosen in Settings,
otherwise a real library photo from the picture pack (free to use, no people),
otherwise the app's drawn bookcase. Whichever it is, it is blurred the way a
camera lens blurs what it is not focused on.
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

# Library photos from the picture pack that suit the shelves behind the book
# (checked by hand: shelves of books, no people), by their fingerprint.
LIBRARY_PHOTOS = (
    "4d24b222054fc9500571655c871469a2934aef69286b62734f815a1e9f263133",  # warm glass-fronted bookcase
    "d88afb362a3e9831ce3318bb9f069570e23b9a63f7ffb257b2e9b649b11dbcf0",  # leather-bound volumes
    "c485008d15e10a3374798817a5f37137e8aa9dd3de486fd1f2f429a3a1b71027",  # library aisle
    "f7e275d878323461a93b77103ba32a5a3e31f3907730f306d3fdbaf218bd34f8",  # wooden library shelves
)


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


def library_photo(seed: int):
    """The pack's library photo for this book (the same one every time), skipping
    any held back under Pictures; None when the pack has none of them."""
    from . import stock

    try:
        import hashlib
        found = []
        for p in stock.library():
            if p.origin == "pack" and p.path.is_file():
                if hashlib.sha256(p.path.read_bytes()).hexdigest() in LIBRARY_PHOTOS:
                    found.append(p)
    except (OSError, ValueError):
        return None
    found.sort(key=lambda p: p.file)
    return found[seed % len(found)] if found else None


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
    small = np.asarray(img.convert("RGB").resize((w // q, h // q), Image.BILINEAR), np.float32) / 255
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


# ---------- the room ----------

def _backdrop(seed: int, background: Path | None, height: int) -> Image.Image:
    """The shelves behind the table, out of focus and warmly lit."""
    if background is not None:
        with Image.open(background) as im:
            back = ImageOps.fit(ImageOps.exif_transpose(im).convert("RGB"), (SW, height), Image.LANCZOS,
                                centering=(0.5, 0.45))
    else:
        back, _ = bookcase.draw_bookcase(seed, SW, height)
    back = lens_blur(back, SW * 0.028)
    arr = np.asarray(back, np.float32)
    # Warm lamp light, a little darker than the book so the book stands out.
    arr = arr * np.array([1.04, 0.97, 0.86], np.float32) * 0.86
    # Bright rooms are brought down to the same evening light as the rest.
    mean = arr.mean()
    if mean > 95:
        arr *= 95 / mean
    yy, xx = np.mgrid[0:height, 0:SW].astype(np.float32)
    v = ((xx - SW / 2) / (SW * 0.75)) ** 2 + ((yy - height * 0.62) / (height * 0.9)) ** 2
    arr *= np.clip(1.1 - 0.6 * v, 0.4, 1.1)[..., None]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def _noise(rng: np.random.Generator, h: int, w: int, blur: float) -> np.ndarray:
    n = rng.normal(0, 1, (h, w)).astype(np.float32)
    img = Image.fromarray(((n * 40) + 128).clip(0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(blur))
    a = np.asarray(img, np.float32) / 128 - 1
    return a / (a.std() + 1e-6)


def _table(seed: int, top: int, base_y: float, centre_x: float) -> Image.Image:
    """A wooden table seen in perspective from just above: boards running
    left to right, their seams closer together towards the far edge, the grain
    flowing along each board, a warm pool of light behind the book, and the
    far and near parts softly out of focus."""
    h = SH - top
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:SW].astype(np.float32)
    # Perspective: distance into the table from the row's height above the horizon.
    horizon = -SH * 0.10  # the vanishing line, a little above the table's far edge
    depth = 1.0 / (yy - horizon) * SH  # larger far away
    across = (xx - SW / 2) / SW * depth * 0.6  # along the boards

    board_w = 0.62
    board = np.floor(depth / board_w).astype(np.int32)
    within = (depth / board_w) % 1.0
    rows = np.random.default_rng(seed + 1).uniform(0.82, 1.12, 400).astype(np.float32)
    tone = rows[np.clip(board, 0, 399)]

    tex = _noise(rng, 256, 2048, 1.2)  # the grain texture, long along the boards
    ti = (np.clip(within * 255, 0, 255)).astype(np.int32)
    tj = ((across * 380 + board * 137) % 2048).astype(np.int32)
    grain = tex[ti, tj]
    streaks = np.sin(within * 40 + grain * 1.6 + board * 1.7)
    knots = _noise(rng, 64, 512, 3)[(within * 63).astype(np.int32), ((across * 90 + board * 53) % 512).astype(np.int32)]

    wood = np.array([132, 84, 50], np.float32)
    shade = tone * (1 + 0.11 * streaks + 0.08 * grain + 0.06 * knots)
    seam = np.clip(1 - np.minimum(within, 1 - within) * depth * 0.9 / board_w * 18, 0, 1)  # dark gap between boards
    shade *= 1 - 0.32 * seam * rows[np.clip(board + 7, 0, 399)]  # some seams tighter than others

    # Light: a warm pool behind the book, falling off towards the camera and the sides.
    by = base_y - top
    pool = np.exp(-((xx - centre_x) / (SW * 0.55)) ** 2 - ((yy - by * 0.75) / (h * 0.55)) ** 2)
    light = 0.38 + 0.82 * pool
    arr = wood * (shade * light)[..., None]
    # A faint sheen from the light above, near the far edge.
    sheen = np.exp(-((yy) / (h * 0.10)) ** 2) * 0.10
    arr = arr + (255 - arr) * sheen[..., None]
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))

    # Out of focus away from where the book stands: the far edge and the near part.
    soft = img.filter(ImageFilter.GaussianBlur(6))
    softer = img.filter(ImageFilter.GaussianBlur(12))
    dist = np.abs(yy[:, :1] - by) / h
    m1 = Image.fromarray((np.clip((dist - 0.05) / 0.25, 0, 1) * 255).astype(np.uint8).repeat(SW, 1))
    m2 = Image.fromarray((np.clip((dist - 0.40) / 0.35, 0, 1) * 255).astype(np.uint8).repeat(SW, 1))
    img.paste(soft, (0, 0), m1)
    img.paste(softer, (0, 0), m2)
    return img


def _board_colour(face: Image.Image) -> tuple[int, int, int]:
    """The cover's own edge colour, read (never changed) for the board edges."""
    arr = np.asarray(face.resize((40, 60), Image.BILINEAR), np.float32)
    edge = np.concatenate([arr[:, -3:].reshape(-1, 3), arr[:3].reshape(-1, 3), arr[-3:].reshape(-1, 3)])
    return tuple(int(c * 0.78) for c in edge.mean(0))


def _poly(img: Image.Image, pts, rgba) -> None:
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).polygon(pts, fill=rgba)
    img.alpha_composite(layer)


def _soft(img: Image.Image, mask: Image.Image, rgb, blur: float) -> None:
    img.paste(Image.new("RGBA", img.size, rgb + (255,)), (0, 0), mask.filter(ImageFilter.GaussianBlur(blur)))


def _lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


# ---------- the still ----------

def compose(cover: Path, out: Path, seed: int, background: Path | None = None) -> Placement:
    """Writes the still (SW x SH) to `out` and returns where the cover sits on screen."""
    with Image.open(cover) as im:
        face = ImageOps.exif_transpose(im).convert("RGB")
    place = placement(cover)
    s = SCALE
    x, y, w, h = place.x * s, place.y * s, place.w * s, place.h * s
    top = int(TABLE_TOP * s)
    TL, TR, BR, BL = (x, y), (x + w, y), (x + w, y + h), (x, y + h)

    img = Image.new("RGBA", (SW, SH), (0, 0, 0, 255))
    back = _backdrop(seed, background, top + 40)
    img.paste(back, (0, 0))
    table = _table(seed, top, BL[1], x + w / 2)

    # The table is lightly glossy: the shelves and the book show faintly in it.
    mirror = ImageOps.flip(back.crop((0, top + 40 - 220, SW, top + 40))).filter(ImageFilter.GaussianBlur(10))
    fade = np.clip(1 - np.arange(220, dtype=np.float32) / 220, 0, 1) ** 1.5 * 0.16
    table.paste(mirror, (0, 0), Image.fromarray((fade[:, None] * 255).astype(np.uint8).repeat(SW, 1)))
    img.paste(table, (0, top))
    # The table's far edge: a thin lit line and a shadow just under it on the backdrop.
    edge = Image.new("L", img.size, 0)
    ImageDraw.Draw(edge).rectangle([0, top - 10, SW, top], fill=120)
    _soft(img, edge, (10, 5, 2), 6)
    ImageDraw.Draw(img).rectangle([0, top, SW, top + 2], fill=(168, 118, 78, 255))

    # The book's reflection in the table: a flipped copy below its base,
    # blurred and fading quickly. A separate layer; the cover is not touched.
    rh = int(h * 0.30)
    refl = ImageOps.flip(face.resize((round(w), round(h)), Image.LANCZOS)).crop((0, 0, round(w), rh))
    refl = refl.filter(ImageFilter.GaussianBlur(4)).convert("RGBA")
    a = (np.clip(1 - np.arange(rh, dtype=np.float32) / rh, 0, 1) ** 2 * 0.22 * 255).astype(np.uint8)
    refl.putalpha(Image.fromarray(a[:, None].repeat(round(w), 1)))
    img.alpha_composite(refl, (round(x), round(BL[1]) + 2))

    # The book's depth, seen from a little above and to the right: the top
    # and the fore-edge (pages) show, receding up and to the right.
    depth = (w * 0.065, -w * 0.03)
    back_of = lambda p: (p[0] + depth[0], p[1] + depth[1])

    # Shadows: a soft one cast back and to the right (light from the front
    # left), ambient darkness all round the base, and a tight contact line.
    cast = Image.new("L", img.size, 0)
    ImageDraw.Draw(cast).polygon([BL, BR, (BR[0] + w * 0.34, BR[1] - h * 0.07), (BL[0] + w * 0.42, BL[1] - h * 0.07)], fill=170)
    _soft(img, cast, (16, 8, 4), w * 0.05)
    ao = Image.new("L", img.size, 0)
    ImageDraw.Draw(ao).ellipse([BL[0] - w * 0.08, BL[1] - h * 0.035, back_of(BR)[0] + w * 0.08, BL[1] + h * 0.03], fill=170)
    _soft(img, ao, (12, 6, 3), w * 0.035)
    contact = Image.new("L", img.size, 0)
    ImageDraw.Draw(contact).line([(BL[0] - 2, BL[1] + 1), (back_of(BR)[0] + 2, back_of(BR)[1] + 1)], fill=235, width=max(3, int(w * 0.012)))
    _soft(img, contact, (6, 3, 1), w * 0.006)

    board = _board_colour(face)
    dark_board = tuple(int(c * 0.62) for c in board)
    rim = 0.14  # how much of the depth the back board takes

    # Fore-edge (right side): the back board, then the pages in shade.
    _poly(img, [TR, back_of(TR), back_of(BR), BR], dark_board + (255,))
    p0, p1 = _lerp(TR, back_of(TR), 0.08), _lerp(TR, back_of(TR), 1 - rim)
    q0, q1 = _lerp(BR, back_of(BR), 0.08), _lerp(BR, back_of(BR), 1 - rim)
    inset = h * 0.012
    pages = [(p0[0], p0[1] + inset), (p1[0], p1[1] + inset), (q1[0], q1[1] - inset), (q0[0], q0[1] - inset)]
    for k in range(12):
        a0, a1 = _lerp(pages[0], pages[1], k / 12), _lerp(pages[0], pages[1], (k + 1) / 12)
        b0, b1 = _lerp(pages[3], pages[2], k / 12), _lerp(pages[3], pages[2], (k + 1) / 12)
        f = 0.78 - 0.24 * k / 11
        _poly(img, [a0, a1, b1, b0], (int(226 * f), int(214 * f), int(188 * f), 255))
    rng = random.Random(seed)
    lines = ImageDraw.Draw(img)
    for _ in range(26):  # uneven page lines, as real page edges are
        t = rng.uniform(0.04, 0.96)
        a, b = _lerp(pages[0], pages[1], t), _lerp(pages[3], pages[2], t)
        lines.line([a, b], fill=(132, 120, 98, rng.randint(70, 150)), width=1)

    # Top: the back board, then the page tops, lit from above.
    _poly(img, [TL, back_of(TL), back_of(TR), TR], board + (255,))
    t0, t1 = _lerp(TL, back_of(TL), 0.08), _lerp(TL, back_of(TL), 1 - rim)
    u0, u1 = _lerp(TR, back_of(TR), 0.08), _lerp(TR, back_of(TR), 1 - rim)
    tops = [(t0[0] + w * 0.02, t0[1]), (t1[0] + w * 0.02, t1[1]), (u1[0] - w * 0.01, u1[1]), (u0[0] - w * 0.01, u0[1])]
    _poly(img, tops, (218, 207, 182, 255))

    # Fine film grain and a soft vignette over the whole room (not the cover).
    arr = np.asarray(img.convert("RGB"), np.float32)
    yy, xx = np.mgrid[0:SH, 0:SW].astype(np.float32)
    vig = 1.06 - 0.42 * (((xx - SW / 2) / (SW * 0.68)) ** 2 + ((yy - SH * 0.42) / (SH * 0.72)) ** 2)
    arr *= np.clip(vig, 0.5, 1.06)[..., None]
    arr += np.random.default_rng(seed).normal(0, 3.2, (SH, SW, 1)).astype(np.float32)
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).convert("RGBA")

    # A faint dark line just outside the cover's edge, where the board meets
    # the room, so it does not look cut out. Drawn around the cover, not on it.
    outline = Image.new("L", img.size, 0)
    ImageDraw.Draw(outline).rectangle([x - 2, y - 1, x + w + 1, y + h + 1], outline=150, width=3)
    _soft(img, outline, (14, 8, 6), 1.5)

    # The cover itself, whole and untouched, only scaled.
    img.alpha_composite(face.resize((round(w), round(h)), Image.LANCZOS).convert("RGBA"), (round(x), round(y)))
    out.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out, quality=95)
    return place
