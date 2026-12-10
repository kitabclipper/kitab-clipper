"""Draws the Kitab Clipper logo from scratch (no photo) and writes the icons.

    .venv\\Scripts\\python.exe tools\\make_logo.py

A crimson hardback standing at a three-quarter angle: a leather-grained cover
with a double gold border and "KC" stamped in gold foil, a rounded spine with
gold bands, and the page block seen along the top. The cover is drawn flat
first and then mapped onto the book in perspective, so the lettering sits on
the cover like real stamping.

Small icons (48 pixels and under) use the flat front cover instead, so "KC"
stays readable.

Writes assets\\logo.png (transparent), assets\\logo-white.png,
assets\\logo-cover.png (the flat cover) and the icons in src-tauri\\icons.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FONT = Path("C:/Windows/Fonts/palab.ttf")  # Palatino Linotype Bold

CRIMSON = np.array([142, 20, 30], float)
CRIMSON_DARK = np.array([70, 8, 14], float)
GOLD_LIGHT = np.array([255, 233, 160], float)
GOLD_MID = np.array([214, 166, 66], float)
GOLD_DARK = np.array([150, 104, 34], float)


# ---------- the flat cover ----------

def foil(h: int, w: int) -> np.ndarray:
    """A gold-foil fill: light at the top, deep in the middle, warm again below."""
    t = np.linspace(0, 1, h)[:, None]
    top = GOLD_LIGHT + (GOLD_MID - GOLD_LIGHT) * np.clip(t / 0.45, 0, 1)[..., None]
    low = GOLD_MID + (GOLD_DARK - GOLD_MID) * np.clip((t - 0.45) / 0.3, 0, 1)[..., None]
    col = np.where((t < 0.45)[..., None], top, low)
    col = col + (GOLD_MID - col) * np.clip((t - 0.8) / 0.2, 0, 1)[..., None] * 0.6
    return np.broadcast_to(col, (h, w, 3)).copy()


def stamp(cover: Image.Image, shape: Image.Image) -> None:
    """Presses a gold shape (an L mask) into the cover: a dark edge where it
    sinks in, a faint light edge below, then the foil itself."""
    w, h = cover.size
    shadow = shape.filter(ImageFilter.GaussianBlur(w / 400))
    dark = Image.new("RGBA", (w, h), (30, 0, 4, 0))
    dark.putalpha(shadow.point(lambda a: int(a * 0.55)))
    cover.alpha_composite(dark, (int(w / 300), int(w / 220)))
    light = Image.new("RGBA", (w, h), (255, 190, 170, 0))
    light.putalpha(shadow.point(lambda a: int(a * 0.18)))
    cover.alpha_composite(light, (-int(w / 500), -int(w / 500)))
    gold = Image.fromarray(np.clip(foil(h, w), 0, 255).astype(np.uint8), "RGB").convert("RGBA")
    gold.putalpha(shape)
    cover.alpha_composite(gold)


def flat_cover(w: int = 1200, h: int = 1680, seed: int = 7) -> Image.Image:
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    # Leather: a soft light from the upper left, and a fine pebbled grain.
    light = 1.06 - 0.22 * ((xx / w) * 0.6 + (yy / h) * 0.4)
    grain = rng.normal(0, 1, (h // 3, w // 3)).astype(np.float32)
    grain = np.asarray(Image.fromarray(((grain * 18) + 128).clip(0, 255).astype(np.uint8)).resize((w, h), Image.BICUBIC)
                       .filter(ImageFilter.GaussianBlur(1.2)), np.float32) / 128 - 1
    base = CRIMSON[None, None, :] * (light + 0.05 * grain)[..., None]
    cover = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), "RGB").convert("RGBA")

    # Double gold border, as on a fine hardback.
    shape = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(shape)
    m1, m2 = int(w * 0.065), int(w * 0.09)
    d.rectangle([m1, m1, w - m1, h - m1], outline=255, width=max(2, int(w * 0.011)))
    d.rectangle([m2, m2, w - m2, h - m2], outline=255, width=max(1, int(w * 0.004)))

    # "KC", stamped, with a fine rule and a small diamond beneath.
    font = ImageFont.truetype(str(FONT), int(w * 0.36))
    letters = ["K", "C"]
    widths = [d.textbbox((0, 0), c, font=font)[2] - d.textbbox((0, 0), c, font=font)[0] for c in letters]
    gap = int(w * 0.035)
    total = sum(widths) + gap
    x = (w - total) / 2
    cy = h * 0.45
    for c, cw in zip(letters, widths):
        left = d.textbbox((0, 0), c, font=font)[0]
        d.text((x - left, cy), c, font=font, fill=255, anchor="lm")
        x += cw + gap
    ry = int(h * 0.60)
    half = int(w * 0.2)
    d.line([(w / 2 - half, ry), (w / 2 - w * 0.035, ry)], fill=255, width=max(1, int(w * 0.004)))
    d.line([(w / 2 + w * 0.035, ry), (w / 2 + half, ry)], fill=255, width=max(1, int(w * 0.004)))
    r = w * 0.018
    d.polygon([(w / 2, ry - r), (w / 2 + r, ry), (w / 2, ry + r), (w / 2 - r, ry)], fill=255)
    stamp(cover, shape)
    return cover


# ---------- the book in three-quarter view ----------

def coeffs(dst, src_w, src_h):
    src = [(0, 0), (src_w, 0), (src_w, src_h), (0, src_h)]
    a, b = [], []
    for (x, y), (u, v) in zip(dst, src):
        a.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); b.append(u)
        a.append([0, 0, 0, x, y, 1, -v * x, -v * y]); b.append(v)
    return np.linalg.solve(np.array(a, float), np.array(b, float)).tolist()


def warp(canvas: Image.Image, picture: Image.Image, quad) -> None:
    w = picture.transform(canvas.size, Image.PERSPECTIVE, coeffs(quad, *picture.size), Image.BICUBIC,
                          fillcolor=(0, 0, 0, 0))
    canvas.alpha_composite(w)


def poly(canvas: Image.Image, quad, rgba) -> None:
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).polygon(quad, fill=rgba)
    canvas.alpha_composite(layer)


def shade(canvas: Image.Image, quad, values: np.ndarray, color=(0, 0, 0)) -> None:
    """Darkens (or lightens, with a light colour) inside a quad by `values` (0..1 alpha per pixel)."""
    m = Image.new("L", canvas.size, 0)
    ImageDraw.Draw(m).polygon(quad, fill=255)
    a = (np.asarray(m, np.float32) / 255) * values
    layer = Image.new("RGBA", canvas.size, color + (0,))
    layer.putalpha(Image.fromarray(np.clip(a * 255, 0, 255).astype(np.uint8)))
    canvas.alpha_composite(layer)


def book(n: int) -> Image.Image:
    k = n / 1000
    P = lambda x, y: (x * k, y * k)
    # Front cover corners: the left edge is nearer, so taller.
    TL, TR, BR, BL = P(330, 118), P(752, 176), P(752, 842), P(330, 900)
    depth = (-92, -30)  # towards the back of the book (left and up: seen from a little above)
    back = lambda pt, s=1.0: (pt[0] + depth[0] * k * s, pt[1] + depth[1] * k * s)

    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))

    # Ground shadow, long and soft, falling to the right.
    sh = Image.new("L", (n, n), 0)
    ImageDraw.Draw(sh).polygon([back(BL), BL, BR, P(905, 880), P(520, 950)], fill=150)
    sh = sh.filter(ImageFilter.GaussianBlur(n / 45))
    img.paste(Image.new("RGBA", (n, n), (20, 8, 8, 255)), (0, 0), sh)
    contact = Image.new("L", (n, n), 0)
    ImageDraw.Draw(contact).line([back(BL), BL, BR], fill=200, width=int(n / 80))
    img.paste(Image.new("RGBA", (n, n), (0, 0, 0, 255)), (0, 0), contact.filter(ImageFilter.GaussianBlur(n / 160)))

    # Back board (only its top and left rims show).
    poly(img, [back(TL), back(TR), TR, TL], tuple(int(c) for c in CRIMSON_DARK) + (255,))

    # Page block along the top, inset under the boards, with page lines.
    inset = 0.08
    pTL = (TL[0] + (back(TL)[0] - TL[0]) * inset + 6 * k, TL[1] + (back(TL)[1] - TL[1]) * inset + 4 * k)
    pTR = (TR[0] - 10 * k, TR[1] + 4 * k)
    pages = [back(pTL, 0.86), back(pTR, 0.86), pTR, pTL]
    poly(img, pages, (240, 232, 214, 255))
    lines = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    ld = ImageDraw.Draw(lines)
    for i in range(1, 9):
        t = i / 9
        a = (pTL[0] + (back(pTL, 0.86)[0] - pTL[0]) * t, pTL[1] + (back(pTL, 0.86)[1] - pTL[1]) * t)
        b = (pTR[0] + (back(pTR, 0.86)[0] - pTR[0]) * t, pTR[1] + (back(pTR, 0.86)[1] - pTR[1]) * t)
        ld.line([a, b], fill=(196, 186, 162, 160), width=max(1, int(n / 900)))
    img.alpha_composite(lines)

    # Spine: rounded leather with raised gold bands.
    spine = [back(TL), TL, BL, back(BL)]
    sw, shh = 240, 1400
    u = np.linspace(0, 1, sw)[None, :]
    roundness = 0.45 + 0.55 * np.sin(np.pi * (0.15 + 0.85 * u))
    tex = CRIMSON_DARK + (CRIMSON - CRIMSON_DARK) * roundness[..., None] * 0.95
    tex = np.broadcast_to(tex, (shh, sw, 3)).copy()
    spine_img = Image.fromarray(np.clip(tex, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
    bands = Image.new("L", (sw, shh), 0)
    bd = ImageDraw.Draw(bands)
    for y in (0.09, 0.13, 0.87, 0.91):
        bd.rectangle([0, int(shh * y), sw, int(shh * y) + 12], fill=255)
    stamp(spine_img, bands)
    warp(img, spine_img, spine)

    # The cover, mapped in perspective, then lit: brighter by the spine,
    # a soft sheen across the middle, falling off towards the far edge.
    cover = flat_cover()
    warp(img, cover, [TL, TR, BR, BL])
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
    fx = np.clip((xx - TL[0]) / (TR[0] - TL[0]), 0, 1)
    shade(img, [TL, TR, BR, BL], 0.28 * fx ** 1.6)
    sheen = 0.16 * np.exp(-((fx - 0.28 - 0.25 * (yy / n - 0.5)) / 0.12) ** 2)
    shade(img, [TL, TR, BR, BL], sheen, color=(255, 236, 228))
    hinge = 0.30 * np.exp(-((fx - 0.035) / 0.018) ** 2)
    shade(img, [TL, TR, BR, BL], hinge)
    # Thin lit edges where the board meets the light.
    edge = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    ImageDraw.Draw(edge).line([TL, TR], fill=(214, 92, 92, 255), width=max(1, int(n / 400)))
    ImageDraw.Draw(edge).line([back(TL), TL], fill=(190, 70, 70, 255), width=max(1, int(n / 500)))
    img.alpha_composite(edge)
    return img


def flat_icon(size: int) -> Image.Image:
    """The front cover facing straight on, with a sliver of spine: for small icons."""
    s = size * 4
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ch = int(s * 0.96)
    cw = int(ch * 1200 / 1680)
    x0 = (s - cw) // 2 + int(s * 0.03)
    y0 = (s - ch) // 2
    spine_w = int(s * 0.07)
    ImageDraw.Draw(img).rounded_rectangle([x0 - spine_w, y0, x0 + 10, y0 + ch], radius=int(s * 0.03),
                                          fill=tuple(int(c) for c in CRIMSON_DARK) + (255,))
    cover = flat_cover(1200, 1680)
    if size <= 24:
        # At the very smallest sizes, only the letters: no border or rule.
        cover = flat_cover_simple(1200, 1680)
    img.alpha_composite(cover.resize((cw, ch), Image.LANCZOS), (x0, y0))
    return img.resize((size, size), Image.LANCZOS)


def flat_cover_simple(w: int, h: int) -> Image.Image:
    cover = Image.new("RGBA", (w, h), tuple(int(c) for c in CRIMSON) + (255,))
    shape = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(shape)
    font = ImageFont.truetype(str(FONT), int(w * 0.52))
    d.text((w / 2, h * 0.5), "KC", font=font, fill=255, anchor="mm")
    gold = Image.new("RGBA", (w, h), tuple(int(c) for c in GOLD_MID) + (255,))
    gold.putalpha(shape)
    cover.alpha_composite(gold)
    return cover


def trim(img: Image.Image, margin: float) -> Image.Image:
    box = img.getchannel("A").point(lambda a: 255 if a > 10 else 0).getbbox()
    side = int(max(box[2] - box[0], box[3] - box[1]) * (1 + 2 * margin))
    cx, cy = (box[0] + box[2]) // 2, (box[1] + box[3]) // 2
    out = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    out.paste(img, (side // 2 - cx, side // 2 - cy))
    return out


def main() -> None:
    big = book(3072).resize((1024, 1024), Image.LANCZOS)
    assets = ROOT / "assets"
    assets.mkdir(exist_ok=True)
    big.save(assets / "logo.png")
    white = Image.new("RGBA", big.size, (255, 255, 255, 255))
    white.alpha_composite(big)
    white.convert("RGB").save(assets / "logo-white.png")
    flat_cover().convert("RGB").save(assets / "logo-cover.png")

    icons = ROOT / "src-tauri" / "icons"
    full = trim(big, 0.01)
    sized = {sz: (flat_icon(sz) if sz <= 48 else full.resize((sz, sz), Image.LANCZOS))
             for sz in (16, 24, 32, 48, 64, 128, 256, 512, 1024)}
    sized[32].save(icons / "32x32.png")
    sized[128].save(icons / "128x128.png")
    sized[256].save(icons / "128x128@2x.png")
    sized[512].save(icons / "icon.png")
    sized[256].save(icons / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
                    append_images=[sized[s] for s in (16, 24, 32, 48, 64, 128)])
    sized[1024].save(icons / "icon.icns")
    print("logo and icons written")


if __name__ == "__main__":
    main()
