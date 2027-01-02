"""What goes with a video when it is posted: TikTok's and Instagram's
captions, YouTube's title and description, WhatsApp's message. Built from the book's own details with a template
from Settings. Nothing here invents facts about the book: the title, author,
link and the blurb's opening sentence are used exactly as stored.

Also a small log of where each video was posted, so the library can say
"Posted to TikTok".
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from . import paths, safe_file
from .book import Book, load_book
from .script import split_sentences

SITES = ("tiktok", "youtube", "instagram", "whatsapp", "drive")
DEFAULT_TEMPLATE = "{title} {by} {author}\n\n{hook}\n\nFind it at {link}\n\n{tags}"
DEFAULT_TAGS = "#books #booktok #reading #amibookstore"
PLACEHOLDERS = ("{title}", "{by}", "{author}", "{hook}", "{link}", "{tags}")

TIKTOK_MAX = 2200       # TikTok's caption limit (kept to the older, stricter one)
YT_TITLE_MAX = 100      # YouTube's title limit
IG_MAX = 2200           # Instagram's caption limit
IG_MAX_TAGS = 30        # Instagram refuses a caption with more hashtags
YT_DESC_MAX = 5000      # YouTube's description limit
HOOK_MAX = 220
WA_MAX = 1024           # WhatsApp's limit for the words under a video
WA_VIDEO_BYTES = 15_500_000  # WhatsApp takes videos up to 16 MB


def hook(book: Book) -> str:
    """The blurb's first real sentence (a heading line is skipped)."""
    for line in split_sentences(book.narration_blurb().value):
        if len(line.split()) >= 5:
            if len(line) <= HOOK_MAX:
                return line
            cut = line[:HOOK_MAX].rsplit(" ", 1)[0].rstrip(",;:")
            return cut + "…"
    return ""


def fill(template: str, values: dict[str, str]) -> str:
    """Puts the book's details into the template. A line whose placeholders
    are all empty is left out, so a book with no link has no "Find it at"."""
    lines = []
    for line in template.splitlines():
        used = [p for p in PLACEHOLDERS if p in line]
        if used and not any(values.get(p.strip("{}"), "").strip() for p in used if p != "{by}"):
            continue
        if "{by}" in line and not values.get("author", "").strip():
            line = line.replace(" {by} {author}", "").replace("{by}", "")
        for p in PLACEHOLDERS:
            line = line.replace(p, values.get(p.strip("{}"), ""))
        lines.append(line.rstrip())
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _clip(text: str, most: int) -> str:
    if len(text) <= most:
        return text
    return text[: most - 1].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def texts(book: Book, template: str = "", tags: str = "") -> dict:
    template = template.strip() or DEFAULT_TEMPLATE
    tags = " ".join(t if t.startswith("#") else "#" + t for t in (tags or DEFAULT_TAGS).split())
    from .script import by_word

    values = {
        "by": by_word(book.video_language),
        "title": book.title.value.strip(),
        "author": book.author.value.strip(),
        "hook": hook(book),
        "link": book.link,
        "tags": tags,
    }
    # YouTube refuses < and > in titles and descriptions.
    no_angles = lambda s: s.replace("<", "(").replace(">", ")")
    yt_title = values["title"] + (f" {values['by']} {values['author']}" if values["author"] else "")
    return {
        "tiktok": {"caption": _clip(fill(template, values), TIKTOK_MAX)},
        "instagram": {"caption": _clip(fill(template, {**values, "tags": " ".join(tags.split()[:IG_MAX_TAGS])}), IG_MAX)},
        # Hashtags do nothing in a chat, so they are left out.
        "whatsapp": {"caption": _clip(fill(template, {**values, "tags": ""}), WA_MAX)},
        "youtube": {
            "title": _clip(no_angles(yt_title), YT_TITLE_MAX),
            "description": _clip(no_angles(fill(template, {**values, "tags": (tags + " #Shorts").strip()})), YT_DESC_MAX),
        },
    }


def whatsapp_copy(video):
    """The video itself when it is small enough for WhatsApp, else a smaller
    copy beside it (kept, and made again only when the video changes)."""
    from . import machine
    from .render import _run, probe_duration

    if video.stat().st_size <= WA_VIDEO_BYTES:
        return video
    out = video.with_name(video.stem + "-whatsapp.mp4")
    if out.exists() and out.stat().st_mtime >= video.stat().st_mtime:
        return out
    # A little under the limit: the sound, the container, and room for the encoder to drift.
    rate = int(min(4_000_000, WA_VIDEO_BYTES * 8 * 0.93 / probe_duration(video) - 128_000))
    fresh = out.with_name(out.stem + "-new.mp4")
    _run([str(paths.FFMPEG), "-y", "-hide_banner", "-loglevel", "error", "-i", str(video), "-vf", "scale=720:-2:flags=lanczos",
          "-c:v", "libx264", "-preset", "faster", "-b:v", str(rate), "-maxrate", str(int(rate * 1.2)), "-bufsize", str(rate * 2),
          *machine.encoder_limits(), "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(fresh)])
    fresh.replace(out)
    return out


# ---------- Where each video was posted ----------

def _log_file():
    return paths.DATA / "posts.json"


def load_log() -> list[dict]:
    try:
        return json.loads(_log_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def mark(book_id: str, length: int, site: str, posted: bool, language: str = "en") -> list[dict]:
    """Records (or removes) that this book's video of this length and
    language ("en", or "native" for the book's own language) went to a site."""
    if site not in SITES:
        raise ValueError(f"site must be one of {SITES}")
    load_book(book_id, check_cover=False)  # must be a real book
    same = lambda e: (e["book_id"], e["length"], e["site"], e.get("language", "en")) == (book_id, length, site, language)
    log = [e for e in load_log() if not same(e)]
    if posted:
        log.append({"book_id": book_id, "length": length, "site": site, "language": language,
                    "when": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    safe_file.write_text(_log_file(), json.dumps(log, indent=2))
    return [e for e in log if e["book_id"] == book_id]


def take_out(book_id: str) -> list[dict]:
    """Removes a deleted book's entries, so a new book with its name starts
    with none. Returns them for put_back."""
    log = load_log()
    taken = [e for e in log if e["book_id"] == book_id]
    if taken:
        safe_file.write_text(_log_file(), json.dumps([e for e in log if e["book_id"] != book_id], indent=2))
    return taken


def put_back(entries: list[dict]) -> None:
    if entries:
        safe_file.write_text(_log_file(), json.dumps(load_log() + entries, indent=2))


def for_book(book_id: str) -> list[dict]:
    return [e for e in load_log() if e["book_id"] == book_id]
