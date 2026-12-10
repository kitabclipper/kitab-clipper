"""Draws the Kitab Clipper logo: a red hardback lying at an angle with "KC"
in gold, drawn from scratch (no photo), then writes the app's icon set.

    .venv\\Scripts\\python.exe tools\\make_logo.py

Writes assets\\logo.png (transparent), assets\\logo-white.png, and the icons
in src-tauri\\icons that the app and Setup are built with.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
S = 4  # drawn 4x larger, then reduced, for smooth edges
N = 1024 * S

# Corners on a 1000-unit square: the top cover (spine along A-D), and the
# book's thickness as a downward offset.
A, B, C, D = (488, 135), (885, 276), (530, 735), (82, 553)
T = (0, 78)
INSET = 0.035  # pages sit a little inside the boards

RED = np.array([178, 30, 34], float)
RED_DARK = np.array([92, 12, 16], float)
GOLD = (247, 205, 74)


def p(pt):
    return (pt[0] * N / 1000, pt[1] * N / 1000)


def add(a, b, k=1.0):
    return (a[0] + b[0] * k, a[1] + b[1] * k)


def lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def mask(points) -> Image.Image:
    m = Image.new("L", (N, N), 0)
    ImageDraw.Draw(m).polygon([p(q) for q in points], fill=255)
    return m


def fill(canvas: Image.Image, points, rgb_array: np.ndarray) -> None:
    layer = Image.fromarray(np.clip(rgb_array, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
    canvas.paste(layer, (0, 0), mask(points))


def coords():
    yy, xx = np.mgrid[0:N, 0:N].astype(np.float32)
    return xx * 1000 / N, yy * 1000 / N


def draw() -> Image.Image:
    img = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    x, y = coords()

    # Soft shadow on the ground.
    sh = Image.new("L", (N, N), 0)
    ImageDraw.Draw(sh).polygon([p(add(q, (14, 40))) for q in (A, B, add(C, T), add(D, T))], fill=110)
    sh = sh.filter(ImageFilter.GaussianBlur(28 * S))
    img.paste(Image.new("RGBA", (N, N), (0, 0, 0, 255)), (0, 0), sh)

    # Back board: the whole outline pushed down by the thickness.
    fill(img, [add(D, T), add(C, T), add(B, T), B, A, D], np.broadcast_to(RED_DARK * 0.8, (N, N, 3)).copy())

    # Page block, front and right faces, with faint page lines.
    def inside(pt):
        cx, cy = (A[0] + C[0]) / 2, (A[1] + C[1]) / 2
        return lerp(pt, (cx, cy), INSET)
    Di, Ci, Bi = inside(D), inside(C), inside(B)
    t2 = (T[0], T[1] * 0.86)
    lines = 0.96 + 0.04 * np.sin(y * 2.6)
    shade_front = (0.80 + 0.12 * (x - D[0]) / (C[0] - D[0]))[..., None]
    fill(img, [Di, Ci, add(Ci, t2), add(Di, t2)], np.array([238, 232, 218], float) * shade_front * lines[..., None])
    shade_right = (0.97 - 0.10 * (y - B[1]) / (C[1] - B[1]))[..., None]
    fill(img, [Ci, Bi, add(Bi, t2), add(Ci, t2)], np.array([246, 243, 236], float) * shade_right * lines[..., None])

    # Spine edge along A-D: rounded, so lighter in the middle of its depth.
    u = np.clip((y - (A[1] + (x - A[0]) * (D[1] - A[1]) / (D[0] - A[0]))) / T[1], 0, 1)
    round_ = (0.55 + 0.45 * np.sin(np.pi * u))[..., None]
    fill(img, [A, D, add(D, T), add(A, T)], RED_DARK + (RED - RED_DARK) * round_ * 0.8)

    # Top cover: lit from the upper left, a glossy band along the hinge,
    # darker towards the far corner.
    # Distance from the hinge line A-D, as a share of the cover's width.
    hx, hy = D[0] - A[0], D[1] - A[1]
    length = (hx * hx + hy * hy) ** 0.5
    dist = ((x - A[0]) * hy - (y - A[1]) * hx) / length  # signed distance from A-D
    width = abs((C[0] - A[0]) * hy - (C[1] - A[1]) * hx) / length
    v = np.clip(np.abs(dist) / width, 0, 1)  # 0 at the spine, 1 at the far edge
    base = 1.05 - 0.35 * v
    hinge = 0.35 * np.exp(-((v - 0.06) / 0.035) ** 2)  # the bright crease by the spine
    gloss = 0.22 * np.exp(-((v - 0.30) / 0.10) ** 2) * np.clip(1 - (y - 150) / 700, 0, 1)
    col = RED[None, None, :] * base[..., None] + 255 * (hinge + gloss)[..., None] * np.array([1, 0.85, 0.85])
    fill(img, [A, B, C, D], col)

    # The board's front edge catches a little light.
    ImageDraw.Draw(img).line([p(D), p(C), p(B)], fill=(214, 70, 70, 255), width=int(2.2 * S))

    # "KC" in gold, upright, centred on the cover.
    font = ImageFont.truetype(str(Path("C:/Windows/Fonts/segoeui.ttf")), int(175 * N / 1000))
    cx = (A[0] + B[0] + C[0] + D[0]) / 4 * N / 1000
    cy = (A[1] + B[1] + C[1] + D[1]) / 4 * N / 1000
    ImageDraw.Draw(img).text((cx, cy), "KC", font=font, fill=GOLD + (255,), anchor="mm")
    return img


def trim(img: Image.Image, margin: float) -> Image.Image:
    """Square crop around the drawing (shadow included) with a margin."""
    box = img.getchannel("A").point(lambda a: 255 if a > 8 else 0).getbbox()
    side = max(box[2] - box[0], box[3] - box[1])
    side = int(side * (1 + 2 * margin))
    cx, cy = (box[0] + box[2]) // 2, (box[1] + box[3]) // 2
    out = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    out.paste(img, (side // 2 - cx, side // 2 - cy))
    return out


def main() -> None:
    big = draw().resize((1024, 1024), Image.LANCZOS)
    assets = ROOT / "assets"
    assets.mkdir(exist_ok=True)
    big.save(assets / "logo.png")
    white = Image.new("RGBA", big.size, (255, 255, 255, 255))
    white.alpha_composite(big)
    white.convert("RGB").save(assets / "logo-white.png")

    icon = trim(big, 0.02)  # icons use every pixel they can
    icons = ROOT / "src-tauri" / "icons"
    for name, size in (("32x32.png", 32), ("128x128.png", 128), ("128x128@2x.png", 256), ("icon.png", 512)):
        icon.resize((size, size), Image.LANCZOS).save(icons / name)
    icon.resize((256, 256), Image.LANCZOS).save(icons / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    icon.resize((1024, 1024), Image.LANCZOS).save(icons / "icon.icns")
    print("logo and icons written")


if __name__ == "__main__":
    main()
