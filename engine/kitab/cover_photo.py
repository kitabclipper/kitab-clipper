"""Find the book in a photo of a book, and take just its cover.

Most store pictures are flat scans: the picture is the cover. Some are photos
of the book standing on a windowsill or against white, and drawing one of those
on the 3D book puts the windowsill on the book as well. `flat_cover` finds the
four edges of the book in such a photo and straightens what is inside them.
The saved picture is never changed, and nothing on the cover is redrawn.

It is careful in one direction: a flat scan with a printed border must never be
trimmed to that border, so when in doubt the picture is used whole.
"""

from __future__ import annotations

import itertools
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

COARSE = 320          # the search runs on a copy this tall
FINE = 1000           # and the edges are then placed on a copy up to this tall
DIFFERENT = 26.0      # colour distance (0 to 441) that counts as an edge
SIDE_CLEAR = 0.86     # how much of each side must be a clear edge
MIN_SHARE = 0.30      # the book fills at least this much of the photo
MAX_SHARE = 0.965     # more than this and there is nothing worth trimming
MAX_LEAN = 0.16       # how far a side may lean, as a share of its length
BACKDROP_INSIDE = 0.30  # a printed frame has its margin's colour inside it too
ROOM_SHARE = 0.44     # the book fills at least this much of a photo in a room
VARIED = 40.0         # how much a room's colours change around the book
CONVERGES = 1.0       # degrees between opposite sides, from the camera's perspective


def _array(im: Image.Image, height: int) -> np.ndarray:
    k = min(1.0, height / im.height)
    size = (max(8, round(im.width * k)), max(8, round(im.height * k)))
    return np.asarray(im.resize(size, Image.LANCZOS), np.float32)


def _steps(a: np.ndarray, reach: int) -> np.ndarray:
    """For each pixel, how different the colours just left and right of it are."""
    pad = np.pad(a, ((0, 0), (reach + 1, reach), (0, 0)), mode="edge")
    total = np.cumsum(pad, axis=1)
    w = a.shape[1]
    before = (total[:, reach:reach + w] - total[:, :w]) / reach
    after = (total[:, 2 * reach:2 * reach + w] - total[:, reach:reach + w]) / reach
    return np.linalg.norm(after - before, axis=2)


def _side_lines(step: np.ndarray, first: bool, keep: int = 6) -> list[tuple[float, float]]:
    """Likely left (first) or right edges of the book, as (x at the top, x at
    the bottom) of the picture, judged on its middle half, which a book crosses."""
    h, w = step.shape
    rows = np.linspace(h * 0.25, h * 0.75, 48).astype(int)
    lean = int(h * MAX_LEAN)
    half = np.arange(2, int(w * 0.42), 1) if first else np.arange(int(w * 0.58), w - 2, 1)
    # x where the line crosses the middle row, and how far it leans
    mid, tilt = np.meshgrid(half, np.arange(-lean, lean + 1, 2), indexing="ij")
    mid, tilt = mid.ravel(), tilt.ravel()
    xs = np.rint(mid[:, None] + tilt[:, None] * (rows / h - 0.5)[None]).astype(int)
    inside = (xs >= 0) & (xs < w)
    values = np.where(inside, step[rows[None], np.clip(xs, 0, w - 1)], 0)
    clear = (values > DIFFERENT).mean(axis=1)
    score = clear + 0.4 * np.minimum(values, 90).mean(axis=1) / 90
    out: list[tuple[float, float]] = []
    for i in np.argsort(-score):
        if clear[i] < 0.8 or len(out) >= keep:
            break
        a, b = mid[i] - tilt[i] / 2, mid[i] + tilt[i] / 2
        if all(abs(a - c) + abs(b - d) > 10 for c, d in out):
            out.append((float(a), float(b)))
    return out


def _corners(left, right, top, bottom, w: int, h: int) -> np.ndarray:
    """Where the four lines meet: top left, top right, bottom right, bottom left."""
    def meet(side, level):
        # x = a + m*y  and  y = c + n*x
        a, m = side[0], (side[1] - side[0]) / h
        c, n = level[0], (level[1] - level[0]) / w
        y = (c + n * a) / (1 - n * m)
        return a + m * y, y
    return np.array([meet(left, top), meet(right, top), meet(right, bottom), meet(left, bottom)], float)


def _area(q: np.ndarray) -> float:
    x, y = q[:, 0], q[:, 1]
    return 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))


def _sample(a: np.ndarray, pts: np.ndarray) -> np.ndarray:
    h, w = a.shape[:2]
    return a[np.clip(np.rint(pts[..., 1]).astype(int), 0, h - 1), np.clip(np.rint(pts[..., 0]).astype(int), 0, w - 1)]


def _across(a: np.ndarray, p, q, centre, offsets, n: int = 60) -> np.ndarray:
    """Average colour along the side p-q, `offsets` pixels in towards the centre."""
    t = np.linspace(0.04, 0.96, n)[:, None]
    along = p + (q - p) * t
    normal = np.array([-(q - p)[1], (q - p)[0]]) / (np.linalg.norm(q - p) + 1e-9)
    if np.dot(centre - p, normal) < 0:
        normal = -normal
    return np.mean([_sample(a, along + normal * o) for o in offsets], axis=0)


def _judge(a: np.ndarray, q: np.ndarray) -> float:
    """How clearly these corners outline something in the photo (0: they do not)."""
    h, w = a.shape[:2]
    if (q[:, 0] < -2).any() or (q[:, 0] > w + 1).any() or (q[:, 1] < -2).any() or (q[:, 1] > h + 1).any():
        return 0.0
    share = _area(q) / (w * h)
    if not MIN_SHARE <= share <= MAX_SHARE:
        return 0.0
    centre = q.mean(axis=0)
    sharp = []
    for i in range(4):
        p, r = q[i], q[(i + 1) % 4]
        jump = np.linalg.norm(_across(a, p, r, centre, (-4, -3, -2)) - _across(a, p, r, centre, (2, 3, 4)), axis=1)
        if (jump > DIFFERENT).mean() < SIDE_CLEAR:
            return 0.0
        sharp.append(float(np.minimum(jump, 80).mean()) / 80)
    return min(sharp) + sum(sharp) / 4 + share


def _inside(q: np.ndarray, w: int, h: int, grow: float) -> np.ndarray:
    """Which pixels lie inside the corners, with every side moved out by `grow`."""
    yy, xx = np.mgrid[0:h, 0:w]
    centre = q.mean(axis=0)
    mask = np.ones((h, w), bool)
    for i in range(4):
        p, r = q[i], q[(i + 1) % 4]
        n = np.array([-(r - p)[1], (r - p)[0]]) / np.linalg.norm(r - p)
        if np.dot(centre - p, n) < 0:
            n = -n
        mask &= (xx - p[0]) * n[0] + (yy - p[1]) * n[1] >= -grow
    return mask


def _on_backdrop(a: np.ndarray, q: np.ndarray) -> bool:
    """Whether what is around the corners is a backdrop behind a book, and not
    the margin of a cover whose design has a frame or a picture panel on it."""
    h, w = a.shape[:2]
    centre = q.mean(axis=0)
    sides = [_across(a, q[i], q[(i + 1) % 4], centre, (-5, -4, -3)) for i in range(4)]
    around = ~_inside(q, w, h, 4)
    book = a[_inside(q, w, h, -3)]
    # A studio photo: empty white or light grey all round, and little of that
    # colour in the book (a page of print with a frame is mostly white inside).
    colour = np.median(a[around], axis=0) if around.any() else np.zeros(3)
    if (np.linalg.norm(book - colour, axis=1) < DIFFERENT).mean() > BACKDROP_INSIDE:
        return False
    beyond = ~_inside(q, w, h, 8)
    busy = np.maximum(_steps(a, 2), _steps(a.transpose(1, 0, 2), 2).T)[beyond] > 40
    detail = float(busy.mean()) if busy.size else 0.0
    if colour.min() > 195 and np.ptp(colour) < 14 and detail < 0.006:
        return True
    if colour.min() >= 250 or detail < 0.01 or _area(q) < ROOM_SHARE * w * h:
        return False
    # A photo in a room: the book stands on something, so the colour under it
    # is steady, while what is behind it changes along two sides or more (a
    # printed margin is the same all along). The camera also makes opposite
    # sides of the book lean towards each other.
    spread = [float(np.linalg.norm(np.percentile(s, 75, axis=0) - np.percentile(s, 25, axis=0))) for s in sides]
    if spread[2] > 22 or sorted(spread)[-2] < 12 or max(spread) < VARIED:
        return False
    lean = [np.degrees(np.arctan2(*(q[j] - q[i])[::-1])) for i, j in ((0, 1), (3, 2), (0, 3), (1, 2))]
    return max(abs(lean[0] - lean[1]), abs(lean[2] - lean[3])) > CONVERGES


def _sharp_all_round(a: np.ndarray, q: np.ndarray) -> bool:
    """The last check, up close: a clear edge along the whole of every side."""
    centre = q.mean(axis=0)
    gap = max(2, round(a.shape[0] * 0.006))
    for i in range(4):
        p, r = q[i], q[(i + 1) % 4]
        jump = _across(a, p, r, centre, (-gap - 2, -gap - 1, -gap), 120) - _across(a, p, r, centre, (1, 2, 3), 120)
        if (np.linalg.norm(jump, axis=1) > DIFFERENT * 0.8).mean() < 0.9:
            return False
    return True


def _refine(a: np.ndarray, q: np.ndarray) -> np.ndarray:
    """Move each side to the sharpest line within a few pixels of it."""
    h = a.shape[0]
    centre = q.mean(axis=0)
    reach = max(3, round(h / COARSE * 2.5))
    moves = np.arange(-reach, reach + 1)
    da, db = (m.ravel() for m in np.meshgrid(moves, moves, indexing="ij"))
    t = np.linspace(0.04, 0.96, 80)
    lines = []
    for i in range(4):
        p, r = q[i], q[(i + 1) % 4]
        normal = np.array([-(r - p)[1], (r - p)[0]]) / np.linalg.norm(r - p)
        if np.dot(centre - p, normal) < 0:
            normal = -normal
        # The colours around this side, laid out as (along it, across it).
        across = np.arange(-reach - 2, reach + 3)
        strip = _sample(a, (p + (r - p) * t[:, None])[:, None] + normal * across[None, :, None])
        jump = np.zeros((len(t), len(across)))
        jump[:, 2:-2] = np.linalg.norm((strip[:, 3:-1] + strip[:, 4:]) / 2 - (strip[:, :-4] + strip[:, 1:-3]) / 2, axis=2)
        at = np.rint(da[:, None] * (1 - t) + db[:, None] * t).astype(int) + reach + 2
        k = int(np.argmax(np.minimum(jump[np.arange(len(t))[None], at], 80).mean(axis=1)))
        # a hair inside, so no sliver of the backdrop is left along the edge
        inset = max(1.0, h * 0.003)
        lines.append((p + normal * (da[k] + inset), r + normal * (db[k] + inset)))
    out = []
    for i in range(4):
        (p1, p2), (p3, p4) = lines[i - 1], lines[i]
        d1, d2 = p2 - p1, p4 - p3
        cross = d1[0] * d2[1] - d1[1] * d2[0]
        out.append(p1 + d1 * (((p3 - p1)[0] * d2[1] - (p3 - p1)[1] * d2[0]) / cross))
    return np.array(out)


def find_book(im: Image.Image) -> np.ndarray | None:
    """The book's four corners in the photo (top left first, clockwise), or
    None when the picture is already the cover alone, or it is not clear."""
    a = _array(im, COARSE)
    h, w = a.shape[:2]
    upright, level = _steps(a, 4), _steps(a.transpose(1, 0, 2), 4)
    sides = [_side_lines(upright, True), _side_lines(upright, False), _side_lines(level, True), _side_lines(level, False)]
    outlines = [_corners(*lines, w, h) for lines in itertools.product(*sides)]
    scores = [_judge(a, q) for q in outlines]
    if not scores or max(scores) == 0:
        return None
    corners = outlines[int(np.argmax(scores))]
    fine = _array(im, FINE)
    scale = np.array([fine.shape[1] / w, fine.shape[0] / h])
    corners = _refine(fine, corners * scale)
    if not _sharp_all_round(fine, corners) or not _on_backdrop(a, corners / scale):
        return None
    return corners * np.array([im.width / fine.shape[1], im.height / fine.shape[0]])


def straighten(im: Image.Image, q: np.ndarray) -> Image.Image:
    """The part of the photo inside the corners, as a flat upright picture."""
    from .bookcase import _coeffs

    side = lambda i, j: float(np.linalg.norm(q[i] - q[j]))
    width, height = round((side(0, 1) + side(3, 2)) / 2), round((side(0, 3) + side(1, 2)) / 2)
    # _coeffs maps a whole picture into a quad; here the quad is the source.
    m = np.array([*_coeffs([tuple(p) for p in q], width, height), 1.0]).reshape(3, 3)
    back = np.linalg.inv(m)
    back /= back[2, 2]
    return im.transform((width, height), Image.PERSPECTIVE, tuple(back.ravel()[:8]), Image.BICUBIC)


def flat_cover(picture: Path, out: Path) -> Path:
    """The picture to draw as the book's cover: `picture` itself when it is a
    flat scan, else the cover taken out of the photo and saved as `out`."""
    with Image.open(picture) as opened:
        im = ImageOps.exif_transpose(opened).convert("RGB")
    corners = find_book(im)
    if corners is None:
        return picture
    out.parent.mkdir(parents=True, exist_ok=True)
    straighten(im, corners).save(out, quality=95, subsampling=0)
    return out
