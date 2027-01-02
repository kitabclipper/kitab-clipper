"""Book lists: one video about several books ("3 books on prayer").

The video is a title card read out by the voice, then a short clip for each
book (made exactly like a single-book video, in its own folder so the
book's own videos are never touched), then a closing card with every cover
and its price. The covers are only ever scaled whole, as everywhere else.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import paths, working
from .book import Book, load_book
from .render import FPS, HEIGHT, SAFE_BOTTOM, SAFE_LEFT, SAFE_RIGHT, SAFE_TOP, WIDTH, _run, probe_duration

MIN_BOOKS, MAX_BOOKS = 2, 5
PER_BOOK = (20, 30, 45)
DEFAULT_PER_BOOK = 30  # seconds for each book's clip
SHORT_MAX = 180  # the longest a YouTube Short can be
CARD_PAD = 0.7  # quiet seconds after the title or closing line
LONGEST_CLIP = 60

GOLD = (212, 175, 96)
WHITE = (255, 255, 255)
DIM = (190, 190, 190)


@dataclass
class ListResult:
    video: Path
    seconds: float
    warnings: list[str] = field(default_factory=list)
    texts: dict = field(default_factory=dict)


def default_title(count: int) -> str:
    return f"{count} books worth reading"


def check(book_ids: list[str], per_book: int) -> None:
    """Refuses a list that cannot make a good Short."""
    if len(book_ids) < MIN_BOOKS:
        raise ValueError(f"Choose at least {MIN_BOOKS} books.")
    if len(book_ids) > MAX_BOOKS:
        raise ValueError(f"Choose at most {MAX_BOOKS} books, so the video stays short.")
    if len(set(book_ids)) != len(book_ids):
        raise ValueError("A book is in the list twice.")
    if per_book not in PER_BOOK:
        raise ValueError(f"Seconds per book must be one of {PER_BOOK}.")
    longest = len(book_ids) * per_book + 12
    if longest > SHORT_MAX:
        raise ValueError(f"{len(book_ids)} books at {per_book} seconds each runs past 3 minutes, the longest a Short can be. "
                         "Choose fewer seconds per book or fewer books.")


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "book-list"


# ---------- the title and closing cards ----------

def _font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    names = ["georgiab.ttf", "georgia.ttf"] if bold else ["georgia.ttf"]
    for name in names:
        for folder in (Path("C:/Windows/Fonts"), paths.ROOT / "vendor" / "fonts"):
            if (folder / name).exists():
                return ImageFont.truetype(str(folder / name), size)
    return ImageFont.load_default(size)


def _whole(picture: Path, box_w: int, box_h: int) -> Image.Image:
    """The picture scaled whole to fit the box, never cropped."""
    im = Image.open(picture).convert("RGB")
    scale = min(box_w / im.width, box_h / im.height)
    return im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.Resampling.LANCZOS)


def _background(cover: Path) -> Image.Image:
    """A blurred, darkened copy of the first cover, filling the screen (the
    same background the single-book videos use)."""
    im = Image.open(cover).convert("RGB")
    scale = max(WIDTH / im.width, HEIGHT / im.height)
    im = im.resize((round(im.width * scale) + 1, round(im.height * scale) + 1), Image.Resampling.LANCZOS)
    left, top = (im.width - WIDTH) // 2, (im.height - HEIGHT) // 2
    im = im.crop((left, top, left + WIDTH, top + HEIGHT)).filter(ImageFilter.GaussianBlur(40))
    return Image.blend(im, Image.new("RGB", im.size, (0, 0, 0)), 0.55)


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, width: int) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if line and draw.textlength(trial, font=font) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    if line:
        lines.append(line)
    return lines


def _text(draw, xy_center_top: tuple[int, int], text: str, font, fill, stroke: int = 4) -> int:
    """Draws one centred line; returns its height."""
    cx, top = xy_center_top
    w = draw.textlength(text, font=font)
    draw.text((cx - w / 2, top), text, font=font, fill=fill, stroke_width=stroke, stroke_fill=(0, 0, 0))
    return font.size


def _shadowed(canvas: Image.Image, picture: Image.Image, x: int, y: int) -> None:
    shadow = Image.new("RGBA", (picture.width + 60, picture.height + 60), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rectangle((30, 36, 30 + picture.width, 36 + picture.height), fill=(0, 0, 0, 150))
    shadow = shadow.filter(ImageFilter.GaussianBlur(14))
    canvas.paste(shadow, (x - 30, y - 30), shadow)
    canvas.paste(picture, (x, y))


def title_card(books: list[Book], title: str, out: Path) -> Path:
    """The list's title above the covers, side by side and overlapping a little."""
    canvas = _background(books[0].cover_path)
    draw = ImageDraw.Draw(canvas)
    font = _font(84)
    y = SAFE_TOP + 40
    for line in _wrap(draw, title, font, SAFE_RIGHT - SAFE_LEFT)[:3]:
        y += _text(draw, (WIDTH // 2, y), line, font, GOLD, 5) + 18
    n = len(books)
    room = SAFE_RIGHT - SAFE_LEFT
    box_w = min(460, (room + (n - 1) * 60) // n)
    box_h = round(box_w * 1.5)
    covers = [_whole(b.cover_path, box_w, box_h) for b in books]
    step = box_w - 60 if n > 1 else 0
    span = step * (n - 1) + box_w
    x0 = WIDTH / 2 - span / 2
    top = max(y + 50, (y + SAFE_BOTTOM) // 2 - box_h // 2)
    for k, c in enumerate(covers):
        _shadowed(canvas, c, round(x0 + k * step + (box_w - c.width) / 2), round(top + (box_h - c.height) / 2 + (24 if k % 2 else 0)))
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out, quality=95)
    return out


def closing_card(books: list[Book], site: str, out: Path) -> Path:
    """Every cover with its price under it (a sale shows the old price crossed
    out), and where to find them."""
    canvas = _background(books[0].cover_path)
    draw = ImageDraw.Draw(canvas)
    n = len(books)
    per_row = n if n <= 3 else 3
    rows = [books[i:i + per_row] for i in range(0, n, per_row)]
    gap = 36
    box_w = min(300, (SAFE_RIGHT - SAFE_LEFT - (per_row - 1) * gap) // per_row)
    box_h = round(box_w * 1.45)
    price_font, label_font = _font(48), _font(40)
    block = len(rows) * (box_h + 90) + 10 + (40 + 22 + 72 if site else 0)
    y = max(SAFE_TOP + 20, (SAFE_TOP + SAFE_BOTTOM) // 2 - block // 2)
    for row in rows:
        row_w = len(row) * box_w + (len(row) - 1) * gap
        x = WIDTH // 2 - row_w // 2
        for b in row:
            c = _whole(b.cover_path, box_w, box_h)
            _shadowed(canvas, c, x + (box_w - c.width) // 2, y + (box_h - c.height))
            cx, py = x + box_w // 2, y + box_h + 16
            if b.price and b.was_price:
                was_w = draw.textlength(b.was_price, font=label_font)
                now_w = draw.textlength(b.price, font=price_font)
                left = cx - (was_w + 14 + now_w) / 2
                draw.text((left, py + 6), b.was_price, font=label_font, fill=DIM, stroke_width=3, stroke_fill=(0, 0, 0))
                mid = py + 6 + label_font.size * 0.55
                draw.line((left - 2, mid, left + was_w + 2, mid), fill=DIM, width=4)
                draw.text((left + was_w + 14, py), b.price, font=price_font, fill=WHITE, stroke_width=4, stroke_fill=(0, 0, 0))
            elif b.price:
                _text(draw, (cx, py), b.price, price_font, WHITE)
            x += box_w + gap
        y += box_h + 90
    y += 10
    if site:
        y += _text(draw, (WIDTH // 2, y), "FIND THEM ALL AT", label_font, GOLD, 3) + 22
        size = min(72, int(72 * 17 / max(17, len(site))))
        _text(draw, (WIDTH // 2, y), site, _font(size), WHITE, 5)
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out, quality=95)
    return out


def _still_clip(picture: Path, sound: Path | None, seconds: float, out: Path) -> Path:
    """The card held for `seconds`, slowly growing a little, with its line read out."""
    grow = f"scale=w='trunc({WIDTH}*(1+0.04*t/{seconds:.3f})/2)*2':h=-2:eval=frame,crop={WIDTH}:{HEIGHT}"
    cmd = [str(paths.FFMPEG), "-y", "-loop", "1", "-framerate", str(FPS), "-i", str(picture)]
    if sound:
        cmd += ["-i", str(sound)]
    else:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono"]
    cmd += [
        "-filter_complex", f"[0:v]{grow},fps={FPS},format=yuv420p,setsar=1,"
        f"fade=t=in:st=0:d=0.25,fade=t=out:st={max(0.0, seconds - 0.25):.3f}:d=0.25[v];[1:a]apad[a]",
        "-map", "[v]", "-map", "[a]", "-t", f"{seconds:.3f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-r", str(FPS),
        "-c:a", "aac", "-b:a", "160k", str(out),
    ]
    _run(cmd)
    return out


def _join(clips: list[Path], out: Path) -> Path:
    """The clips one after another, re-encoded so their sizes and sound match."""
    cmd = [str(paths.FFMPEG), "-y"]
    for c in clips:
        cmd += ["-i", str(c)]
    chains = "".join(
        f"[{i}:v]scale={WIDTH}:{HEIGHT},setsar=1,fps={FPS},format=yuv420p[v{i}];"
        f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo[a{i}];" for i in range(len(clips)))
    joined = "".join(f"[v{i}][a{i}]" for i in range(len(clips)))
    cmd += [
        "-filter_complex", f"{chains}{joined}concat=n={len(clips)}:v=1:a=1[v][a]",
        "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-r", str(FPS),
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out),
    ]
    _run(cmd)
    return out


# ---------- the words for posting ----------

def post_texts(books: list[Book], title: str, tags: str = "") -> dict:
    from . import posting
    from .outro import display_link

    tags = " ".join(t if t.startswith("#") else "#" + t for t in (tags or posting.DEFAULT_TAGS).split())
    lines = [f"{k}. {b.title.value.strip()}" + (f" by {b.author.value.strip()}" if b.author.value.strip() else "")
             for k, b in enumerate(books, 1)]
    links = [f"{k}. {display_link(b.link)}" for k, b in enumerate(books, 1) if b.link]
    caption = "\n".join([title, "", *lines] + (["", "Find them at:", *links] if links else []) + ["", tags])
    no_angles = lambda s: s.replace("<", "(").replace(">", ")")
    return {
        "tiktok": {"caption": caption[: posting.TIKTOK_MAX]},
        "instagram": {"caption": caption[: posting.IG_MAX]},
        "whatsapp": {"caption": caption.removesuffix(tags).rstrip()[: posting.WA_MAX]},
        "youtube": {"title": no_angles(title)[: posting.YT_TITLE_MAX],
                    "description": no_angles(caption + " #Shorts")[: posting.YT_DESC_MAX]},
    }


# ---------- the whole video ----------

def make_list_video(*args, **choices) -> ListResult:
    """Makes the video (see _make for the choices) and leaves it in renders/lists."""
    with working.folder() as work:
        result = _make(*args, work=work, **choices)
        done = paths.RENDERS / "lists" / result.video.stem
        working.keep(work / "list.json", done)
        result.video = working.keep(result.video, done)
    return result


def _make(
    book_ids: list[str],
    title: str,
    voice,
    per_book: int = DEFAULT_PER_BOOK,
    layout: str = "cover",
    motion: str = "gentle",
    table_options: dict | None = None,
    on_progress: Callable[[str], None] = lambda stage: None,
    tags: str = "",
    *,
    work: Path,
) -> ListResult:
    from . import outro as outro_mod
    from .pipeline import DoesNotFit, make_video

    check(book_ids, per_book)
    books = [load_book(b) for b in book_ids]  # refuses a changed cover
    title = " ".join((title or default_title(len(books))).split())
    warnings: list[str] = []

    on_progress("Reading the list's title")
    said = title if title[-1:] in ".!?" else f"{title}."
    intro = voice.speak([said], work / "intro.wav")
    clips = [_still_clip(title_card(books, title, work / "title.jpg"), intro.wav, intro.duration + CARD_PAD, work / "0-title.mp4")]

    for k, book in enumerate(books, 1):
        seconds = per_book
        while True:
            on_progress(f"Book {k} of {len(books)}: {book.title.value}")
            try:
                r = make_video(book.book_id, seconds, voice, on_progress=lambda s, k=k: on_progress(f"Book {k} of {len(books)}: {s}"),
                               layout=layout, motion=motion, outro=None, opening=None,
                               table_options=table_options, work_dir=work / f"book-{k}")
                break
            except DoesNotFit:
                if seconds + 10 > LONGEST_CLIP:
                    raise
                seconds += 10
        if seconds != per_book:
            warnings.append(f"“{book.title.value}” got {seconds} seconds: its first sentence needs more than {per_book}.")
        clips.append(r.video)

    on_progress("Recording the ending")
    link = next((b.link for b in books if b.link), "")
    site = outro_mod.split_link(link)[0] if link else ""
    lines = []
    if site:
        lines.append(f"Find all {len(books)} at {outro_mod.spoken_site(link)}.")
    if any(b.was_price for b in books):
        lines.append("Some are on sale now." if sum(bool(b.was_price) for b in books) > 1 else "One is on sale now.")
    closing_sound = voice.speak(lines, work / "closing.wav") if lines else None
    seconds = (closing_sound.duration + CARD_PAD) if closing_sound else 3.0
    clips.append(_still_clip(closing_card(books, site, work / "closing.jpg"), closing_sound.wav if closing_sound else None,
                             max(3.0, seconds), work / "9-closing.mp4"))

    on_progress("Joining the clips")
    out = _join(clips, work / f"{_slug(title)}.mp4")
    for b in book_ids:
        load_book(b)  # every cover still untouched
    actual = probe_duration(out)
    if actual > SHORT_MAX + 0.5:
        warnings.append(f"The video is {actual:.0f} seconds, over the 3 minutes a YouTube Short can be.")
    (work / "list.json").write_text(json.dumps({"title": title, "books": book_ids, "per_book": per_book,
                                                "layout": layout, "motion": motion}, indent=2), encoding="utf-8")
    from . import google

    settings = google.load_settings()
    return ListResult(video=out, seconds=actual, warnings=warnings,
                      texts=post_texts(books, title, tags or settings.get("post_tags", "")))
