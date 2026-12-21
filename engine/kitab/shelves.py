"""Draws the bookcase for the opening: old leather and cloth books on lit wooden shelves.

Everything is worked out here with numpy: no download, no cost, no writing on
the spines and no people. Each spine is shaded as a rounded surface, then the
shelf adds what makes it look deep: dark creases between books, the shadow of
the board above, and one warm lamp.
"""

from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageFilter

# Leather and cloth as they look under a lamp, in linear light. (colour, how often)
LEATHER = [((0.150, 0.026, 0.020), 5), ((0.120, 0.050, 0.022), 6), ((0.060, 0.026, 0.014), 5), ((0.022, 0.048, 0.030), 4),
           ((0.018, 0.028, 0.056), 4), ((0.200, 0.100, 0.042), 4), ((0.030, 0.022, 0.018), 3), ((0.300, 0.210, 0.115), 2)]
CLOTH = [((0.100, 0.034, 0.030), 3), ((0.034, 0.050, 0.072), 3), ((0.052, 0.066, 0.044), 3), ((0.150, 0.110, 0.060), 3),
         ((0.075, 0.060, 0.050), 3), ((0.260, 0.215, 0.145), 1)]
LABELS = [(0.095, 0.012, 0.010), (0.014, 0.012, 0.011), (0.016, 0.034, 0.022)]
GOLD = np.array((0.62, 0.40, 0.13), np.float32)
WOODS = [(0.120, 0.052, 0.022), (0.092, 0.040, 0.018), (0.145, 0.070, 0.031)]
EYE = 0.44  # eye level, as a share of the height


def _noise(rng, h: int, w: int, cell_y: float, cell_x: float) -> np.ndarray:
    """Smooth noise, about -1 to 1, with blobs of cell_y x cell_x pixels."""
    small = rng.normal(0, 1, (max(2, math.ceil(h / cell_y) + 1), max(2, math.ceil(w / cell_x) + 1))).astype(np.float32)
    im = Image.fromarray(small, "F").resize((max(1, w), max(1, h)), Image.BICUBIC)
    return np.clip(np.asarray(im), -2.5, 2.5) / 1.6


def _pick(rng, options):
    weights = np.array([n for _, n in options], float)
    return np.array(options[rng.choice(len(options), p=weights / weights.sum())][0], np.float32)


def _wood(rng, h: int, w: int, colour, u: float) -> np.ndarray:
    """Planed wood with the grain running left to right."""
    y = np.arange(h, dtype=np.float32)[:, None] / u
    warp = _noise(rng, h, w, 60 * u, 420 * u) * 9
    rings = 0.5 + 0.5 * np.sin((y + warp) * 0.55 + _noise(rng, h, w, 26 * u, 700 * u) * 3)
    fibre = _noise(rng, h, w, max(1.0, 1.4 * u), 110 * u)
    tone = 0.72 + 0.34 * rings ** 1.6 + 0.13 * fibre + 0.10 * _noise(rng, h, w, 90 * u, 300 * u)
    return np.clip(tone, 0.25, 1.6)[..., None] * np.array(colour, np.float32)


def _spine(rng, w: int, h: int, u: float) -> np.ndarray:
    """One book seen from its spine, in linear light."""
    leather = rng.random() < 0.72
    colour = _pick(rng, LEATHER if leather else CLOTH) * rng.uniform(0.75, 1.25)
    y = np.arange(h, dtype=np.float32)[:, None]
    x = np.linspace(-1, 1, w, dtype=np.float32)[None, :]

    # How the surface turns away across its width: old leather is round, cloth flatter.
    nx = np.sign(x) * np.abs(x) ** (1.15 if leather else 2.6) * (0.90 if leather else 0.80)
    ny = np.zeros((h, 1), np.float32)

    bands, inset = [], h * rng.uniform(0.05, 0.08)
    if leather and h > 120 * u:
        count = int(rng.integers(4, 7))
        bands = [inset + (h - 2 * inset) * (k / count) for k in range(1, count)]
        for c in bands:  # raised cords under the leather
            s = 3.4 * u
            ny += -(y - c) / s * np.exp(-((y - c) / s) ** 2) * 1.15
    grain = _noise(rng, h, w, 2.2 * u, 2.2 * u) * (0.10 if leather else 0.05)
    ny = np.broadcast_to(ny, (h, w)) + grain
    nz = np.sqrt(np.clip(1 - nx ** 2, 0.05, 1))
    length = np.sqrt(nx ** 2 + ny ** 2 + nz ** 2)

    # The lamp: above, a little to the left, in front.
    lx, ly, lz = -0.34, -0.50, 0.80
    facing = np.clip((nx * lx + ny * ly + nz * lz) / length, 0, 1)
    shine = np.clip((nx * -0.18 + ny * -0.27 + nz * 0.945) / length, 0, 1)
    gloss = shine ** 26 * (rng.uniform(0.020, 0.055) if leather else 0.006)

    surface = np.broadcast_to(colour, (h, w, 3)).copy()
    surface *= (1 + 0.20 * _noise(rng, h, w, 46 * u, 26 * u) + 0.09 * _noise(rng, h, w, 7 * u, 5 * u))[..., None]
    if not leather:  # woven threads
        weave = np.sin(y * 2.4 / u) * np.sin(np.arange(w, dtype=np.float32)[None, :] * 2.4 / u)
        surface *= (1 + 0.07 * weave)[..., None]

    edges = [0.0, *bands, float(h)]
    if bands and rng.random() < 0.6:  # a coloured panel between two cords, left blank
        k = 1 if len(bands) > 1 else 0
        a, b = int(edges[k] + 6 * u), int(edges[k + 1] - 6 * u)
        if b > a:
            surface[a:b] = np.array(LABELS[int(rng.integers(len(LABELS)))], np.float32) * (1 + 0.1 * grain[a:b, :, None])

    gold = np.zeros((h, w), np.float32)
    if rng.random() < (0.85 if leather else 0.6):
        def line(c: float, thick: float) -> None:
            gold[:] = np.maximum(gold, np.clip(1.2 - np.abs(y - c) / (thick * u), 0, 1))
        if bands:
            for c in bands:
                line(c - 7.5 * u, 1.0); line(c + 7.5 * u, 1.0)
            if rng.random() < 0.55:  # a small lozenge in some panels
                px = np.arange(w, dtype=np.float32)[None, :] - (w - 1) / 2
                r = min(w * 0.20, 12 * u)
                for a, b in list(zip(edges, edges[1:]))[2:-1]:
                    d = np.abs(px) / r + np.abs(y - (a + b) / 2) / (r * 1.35)
                    gold = np.maximum(gold, np.clip(1 - np.abs(d - 0.85) * 5, 0, 1))
                    gold = np.maximum(gold, np.clip((0.36 - d) * 6, 0, 1))
        else:
            for c in (h * 0.09, h * 0.115, h * 0.885, h * 0.91):
                line(c, 1.2)
        line(inset * 0.55, 1.1); line(h - inset * 0.55, 1.1)
        # Gilding rubs away in places.
        gold *= np.clip(0.80 + 0.55 * _noise(rng, h, w, 9 * u, 7 * u), 0.10, 1)
    gold = gold[..., None] * 0.85
    surface = surface * (1 - gold) + GOLD * gold

    # Rubbed leather is paler: at the head, the tail and along the cords.
    wear = np.exp(-y / (5 * u)) + np.exp(-(h - 1 - y) / (5 * u))
    for c in bands:
        wear = wear + 0.55 * np.exp(-((y - c) / (2.2 * u)) ** 2)
    wear = np.clip(wear * (0.35 + 0.6 * _noise(rng, h, w, 6 * u, 6 * u)), 0, 1)[..., None] * (0.42 if leather else 0.25)
    surface = surface * (1 - wear) + (surface * 1.7 + np.array((0.05, 0.032, 0.018), np.float32)) * wear

    out = surface * (0.05 + 1.12 * facing ** 1.35)[..., None] + (gloss * (1 + 7 * gold[..., 0]))[..., None]
    # The groove where the spine meets the boards.
    side = np.minimum(np.arange(w), np.arange(w)[::-1]).astype(np.float32)[None, :]
    return out * (1 - 0.72 * np.exp(-side / (4.2 * u)))[..., None]


def _put(canvas: np.ndarray, patch: np.ndarray, x: int, y: int, alpha: np.ndarray | None = None) -> None:
    h, w = canvas.shape[:2]
    x0, y0, x1, y1 = max(0, x), max(0, y), min(w, x + patch.shape[1]), min(h, y + patch.shape[0])
    if x1 <= x0 or y1 <= y0:
        return
    part = patch[y0 - y:y1 - y, x0 - x:x1 - x]
    if alpha is None:
        canvas[y0:y1, x0:x1] = part
    else:
        a = alpha[y0 - y:y1 - y, x0 - x:x1 - x, None]
        canvas[y0:y1, x0:x1] = canvas[y0:y1, x0:x1] * (1 - a) + part * a


def _lean(patch: np.ndarray, degrees: float) -> tuple[np.ndarray, np.ndarray]:
    """The book tipped over a little, with a soft-edged mask."""
    h, w = patch.shape[:2]
    pad = 2
    full = np.pad(patch, ((pad, pad), (pad, pad), (0, 0)), mode="edge")
    mask = np.zeros(full.shape[:2], np.float32); mask[pad:-pad, pad:-pad] = 1
    turn = lambda a: np.asarray(Image.fromarray(a.astype(np.float32), "F").rotate(degrees, Image.BICUBIC, expand=True))
    colour = np.stack([turn(full[..., c]) for c in range(3)], -1)
    return np.clip(colour, 0, None), np.clip(turn(mask), 0, 1)


def draw(seed: int, w: int, h: int, gap: float | None = None) -> tuple[Image.Image, float, float, float]:
    """The bookcase, and where the face-out book stands: its centre x, the
    shelf it stands on (y) and the height above that shelf. `gap` is the width
    left free for it."""
    rng = np.random.default_rng(seed)
    u = h / 2150  # sizes below were chosen on a picture this tall
    wood = WOODS[int(rng.integers(len(WOODS)))]
    pitch, front = h * 0.245, 30 * u  # shelf to shelf, and the board's thickness
    stand = h * 0.600
    gap = gap or w * 0.26
    face_x = w / 2 + rng.uniform(-0.03, 0.03) * w
    post = 46 * u

    canvas = _wood(rng, h, w, wood, u) * 0.10  # the back of the case, in shadow
    for k in range(-3, 3):
        floor = stand + k * pitch       # where books on this shelf stand
        if floor - pitch > h or floor < -front:
            continue
        below = (floor / h - EYE)       # below eye level the top of the shelf shows, above it the underside
        ledge = max(0.0, below) * 105 * u
        ceiling = floor - pitch + front + max(0.0, max(0.0, below - pitch / h) * 105 * u)
        room = floor - ceiling
        row = np.ones((1, w, 1), np.float32)

        x = post - rng.uniform(0, 30) * u
        height = rng.uniform(0.70, 0.86)
        run = 0
        free = (face_x - gap / 2, face_x + gap / 2) if k == 0 else (-1.0, -1.0)
        protrude = 0.0
        while x < w - post:
            if run <= 0:  # books come in sets of about the same height
                run, height = int(rng.integers(2, 7)), rng.uniform(0.64, 0.90)
            run -= 1
            bw = int(rng.uniform(40, 96) * u)
            if free[0] - 24 * u < x + bw and x < free[1]:
                # Fill up to the free place exactly, then carry on after it.
                left = int(free[0] - x)
                if left > 30 * u:
                    bw = left
                else:
                    x = free[1]; protrude = 0.0
                    continue
            bh = int(room * np.clip(height + rng.uniform(-0.025, 0.025), 0.5, 0.93))
            book = _spine(rng, bw, bh, u)
            set_back = rng.uniform(0, 1)
            book *= 1 - 0.30 * set_back
            if protrude < set_back:  # the neighbour on the left stands out further and shades this one
                reach = (4 + 16 * (set_back - protrude)) * u
                book *= (1 - 0.60 * np.exp(-np.arange(bw, dtype=np.float32) / reach))[None, :, None]
            protrude = set_back
            top = int(floor) - bh
            if below > 0.02:  # looking down on it: the page tops show behind the spine
                lip = max(2, int(below * 48 * u))
                pages = np.ones((lip, max(1, bw - int(14 * u)), 3), np.float32) * np.array((0.105, 0.075, 0.042), np.float32)
                pages *= (0.55 + 0.25 * _noise(rng, *pages.shape[:2], 1.5, 60))[..., None]
                _put(canvas, pages, int(x + 7 * u), top - lip)
            if rng.random() < 0.05 and k != 0 and x + bw + 60 * u < w - post:
                tipped, mask = _lean(book, rng.uniform(4, 7))
                _put(canvas, tipped, int(x), int(floor) - tipped.shape[0] + 2, mask)
                x += tipped.shape[1] + 2 * u
                protrude = 0.0
                continue
            _put(canvas, book, int(x), top)
            x += bw + rng.uniform(0, 2) * u

        # The board above keeps the lamp off the tops; the foot of the books is dim too.
        a, b = int(max(0, ceiling)), int(min(h, floor))
        if b > a:
            yy = np.arange(a, b, dtype=np.float32)
            shade = 1 - 0.90 * np.exp(-(np.clip(yy - ceiling, 0, None) / (room * 0.27)) ** 1.5)
            shade *= 1 - 0.45 * np.exp(-(floor - yy) / (13 * u))
            canvas[a:b] *= shade[:, None, None] * row

        # The shelf itself: a strip of its top, then the front edge.
        if ledge > 1:
            strip = _wood(rng, int(ledge) + 1, w, wood, u)
            strip *= np.linspace(0.25, 0.85, strip.shape[0], dtype=np.float32)[:, None, None]
            _put(canvas, strip, 0, int(floor))
        elif below < -0.02:
            under = int(-below * 90 * u)
            strip = _wood(rng, under + 1, w, wood, u) * 0.16
            _put(canvas, strip, 0, int(floor + front))
        edge = _wood(rng, int(front), w, wood, u) * 1.05
        v = np.arange(edge.shape[0], dtype=np.float32)[:, None, None]
        edge *= 1 + 1.3 * np.exp(-v / (2.0 * u)) - 0.70 * np.exp(-(front - v) / (4 * u))
        _put(canvas, edge, 0, int(floor + ledge))

    # The uprights at the sides, grain running up.
    for at, flip in ((0, 1), (int(w - post), -1)):
        side = np.swapaxes(_wood(rng, int(post) + 1, h, wood, u), 0, 1) * 0.9
        v = np.linspace(0, 1, side.shape[1], dtype=np.float32)[::flip]
        side *= (1 - 0.65 * v ** 6)[None, :, None]
        _put(canvas, side, at, 0)

    # One warm lamp on the place where the book stands; the corners fall away.
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    away = ((xx - face_x + w * 0.05) / (w * 0.52)) ** 2 + ((yy - (stand - pitch * 0.62)) / (h * 0.31)) ** 2
    lamp = np.exp(-away * 0.85)[..., None]
    warm, dusk = np.array((1.00, 0.80, 0.56), np.float32), np.array((0.62, 0.70, 0.88), np.float32)
    canvas *= 4.3 * lamp * warm + 0.13 * dusk

    # Bright gilding glows a little, then the picture is brought into range like film.
    img = 1 - np.exp(-np.clip(canvas, 0, None) * 1.25)
    img = np.clip(img, 0, 1) ** (1 / 2.2)
    img = img * 0.55 + (img * img * (3 - 2 * img)) * 0.45  # deeper shadows, as a lamp gives
    small = Image.fromarray((np.clip(img - 0.62, 0, 1) * 255 * 1.6).clip(0, 255).astype(np.uint8)).resize((w // 8, h // 8), Image.BOX)
    glow = np.asarray(small.filter(ImageFilter.GaussianBlur(5)).resize((w, h), Image.BICUBIC), np.float32) / 255
    img = img + glow * 0.35 + rng.normal(0, 0.008, (h, w, 1)).astype(np.float32)
    return Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8)), face_x, stand, pitch - front
