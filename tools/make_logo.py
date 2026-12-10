"""Draws the Kitab Clipper logo from scratch (no photo) and writes the icons.

    .venv\\Scripts\\python.exe tools\\make_logo.py

A crimson hardback seen straight on: a leather-grained cover with a double
gold border, "KC" stamped in gold foil over a fine rule, and a sliver of spine.
The same design is used at every icon size; at 24 pixels and under only the
letters are kept, so "KC" stays readable.

Writes assets\\logo.png (transparent), assets\\logo-white.png,
assets\\logo-cover.png (the cover alone) and the icons in src-tauri\\icons.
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


def logo(size: int) -> Image.Image:
    """The logo: the flat cover with a sliver of spine and a soft shadow, on
    a transparent square."""
    s4 = size * 2
    img = Image.new("RGBA", (s4, s4), (0, 0, 0, 0))
    ch = int(s4 * 0.86)
    cw = int(ch * 1200 / 1680)
    x0 = (s4 - cw) // 2 + int(s4 * 0.02)
    y0 = (s4 - ch) // 2 - int(s4 * 0.01)
    spine_w = int(s4 * 0.035)
    shadow = Image.new("L", (s4, s4), 0)
    ImageDraw.Draw(shadow).rectangle([x0 - spine_w + s4 * 0.012, y0 + s4 * 0.02, x0 + cw + s4 * 0.012, y0 + ch + s4 * 0.022], fill=120)
    img.paste(Image.new("RGBA", (s4, s4), (20, 6, 8, 255)), (0, 0), shadow.filter(ImageFilter.GaussianBlur(s4 / 60)))
    ImageDraw.Draw(img).rounded_rectangle([x0 - spine_w, y0, x0 + 10, y0 + ch], radius=int(s4 * 0.012),
                                          fill=tuple(int(c) for c in CRIMSON_DARK) + (255,))
    img.alpha_composite(flat_cover().resize((cw, ch), Image.LANCZOS), (x0, y0))
    return img.resize((size, size), Image.LANCZOS)


def main() -> None:
    big = logo(1024)
    assets = ROOT / "assets"
    assets.mkdir(exist_ok=True)
    big.save(assets / "logo.png")
    white = Image.new("RGBA", big.size, (255, 255, 255, 255))
    white.alpha_composite(big)
    white.convert("RGB").save(assets / "logo-white.png")
    flat_cover().convert("RGB").save(assets / "logo-cover.png")

    icons = ROOT / "src-tauri" / "icons"
    sized = {sz: flat_icon(sz) for sz in (16, 24, 32, 48, 64, 128, 256, 512, 1024)}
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
