"""Finding a book's author, so it rarely has to be typed.

The store rarely fills in its "author" field. The name is usually still on
the page: a "By ..." or "Author: ..." line in the description, a "Books by
..." shelf tag, or printed on the cover. This module looks in those places,
in that order, and says where the name came from. What it finds only ever
goes into the Add form for the person to check.
"""

from __future__ import annotations

import html
import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

# Books by Hazrat Mirza Ghulam Ahmad always name him as "The Promised
# Messiah", however the store or the cover writes his name (the client's
# choice, 2026-12-16).
PROMISED_MESSIAH = "The Promised Messiah (as)"
_HIM = re.compile(r"(?i)\bghulam\s+ahmad\b|\bpromised\s+messiah\b|\bmasih[\s-]*(?:[ei][\s-]*)?ma[a-z'’]{0,4}d\b")


def as_known(name: str) -> str:
    """"Hazrat Mirza Ghulam Ahmad (as)" -> "The Promised Messiah"; other names unchanged."""
    name = (name or "").strip()
    if name and _HIM.search(name) and not re.search(r"(?i)khalifat", name):
        return PROMISED_MESSIAH
    return name


# With an online voice his books name him in full: Karim, Brian and the other
# online readers say the name well (the client's choice, 2026-12-17).
FULL_NAME = "Hazrat Mirza Ghulam Ahmad (as)"


def for_voice(book, voice):
    """The book as an English video with this voice names its author: his
    full name for an online voice, else as stored. The book on disk is
    never changed."""
    from dataclasses import replace

    from . import deepgram_voice, elevenlabs_voice
    from .mixed_voice import MixedVoice

    main = voice.main if isinstance(voice, MixedVoice) else voice
    if book.author.value == PROMISED_MESSIAH and isinstance(main, (deepgram_voice.DeepgramVoice, elevenlabs_voice.ElevenLabsVoice)):
        return replace(book, author=replace(book.author, value=FULL_NAME))
    return book


# His title as Urdu and Arabic videos say and show it.
_TITLE_IN = {"ur": "حضرت مسیح موعود علیہ السلام", "ar": "المسيح الموعود عليه السلام"}


def in_language(name: str, language: str) -> str:
    """The author's name for a video in `language`: his title in that
    language, any other name as written."""
    if name == PROMISED_MESSIAH and language in _TITLE_IN:
        return _TITLE_IN[language]
    return name


# The store's "Books by ..." shelves name these authors by title; the books
# themselves print their names.
TAG_NAMES = {
    "the promised messiah": PROMISED_MESSIAH,
    "khalifatul masih i": "Hazrat Hakeem Noor-ud-Deen",
    "khalifatul masih ii": "Hazrat Mirza Bashir-ud-Din Mahmud Ahmad",
    "khalifatul masih iii": "Hazrat Mirza Nasir Ahmad",
    "khalifatul masih iv": "Hazrat Mirza Tahir Ahmad",
    "khalifatul masih v": "Hazrat Mirza Masroor Ahmad",
}

# Authors whose names are printed on many of the store's covers. A name read
# from a cover only counts when it matches one of these, or an author already
# in the library: reading a cover cannot tell an author from a subtitle.
KNOWN = sorted(set(TAG_NAMES.values()) | {
    "Hazrat Mirza Bashir Ahmad",
    "Muhammad Zafrulla Khan",
    "Sir Muhammad Zafrulla Khan",
    "Hazrat Mir Muhammad Ishaq",
    "Hazrat Maulana Sher Ali",
    "Hazrat Mirza Sharif Ahmad",
    "Hazrat Maulana Ghulam Rasul Rajeki",
    "Hazrat Mufti Muhammad Sadiq",
    "Hazrat Sheikh Yaqub Ali Irfani",
    "Hazrat Maulana Abul Ata Jalandhari",
})

_BY_LINE = re.compile(r"^(?:author\s*[:\-–]|written\s+by|by)\s*(.+)$", re.I)
_MAX_WORDS = 8


def _lines(text_or_html: str) -> list[str]:
    """Plain lines from a description. Raised small letters after a name are
    honorifics ("Ahmad<sup>ra</sup>"), kept as "Ahmad(ra)"."""
    t = re.sub(r"(?is)<sup>\s*([a-z]{1,4})\s*</sup>", r"(\1)", text_or_html or "")
    t = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h\d)>", "\n", t)
    t = html.unescape(re.sub(r"<[^>]+>", "", t))
    return [line.strip() for line in t.splitlines() if line.strip()]


def _name_part(rest: str) -> str:
    """"Sir Zafrulla Khan, former President of ..." -> "Sir Zafrulla Khan"."""
    name = re.split(r",|;|\.(?:\s|$)| – | - | — ", rest.strip(), maxsplit=1)[0].strip()
    bare = re.sub(r"\([^)]*\)", "", name).split()
    if not name or not name[0].isupper() or not bare or len(bare) > _MAX_WORDS:
        return ""
    return name


def from_description(text_or_html: str) -> str:
    """The name on a "By ..." or "Author: ..." line of the description."""
    from .ocr import unstick_honorifics

    for line in _lines(text_or_html):
        m = _BY_LINE.match(line)
        if m:
            name = _name_part(m[1])
            if name:
                return unstick_honorifics(name)
    return ""


def from_tags(tags: list[str]) -> str:
    for tag in tags or []:
        m = re.match(r"(?i)^books by (.+)$", str(tag).strip())
        if m:
            who = m[1].strip()
            return TAG_NAMES.get(who.lower(), who[:1].upper() + who[1:])
    return ""


def _letters(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text)
    return re.sub(r"[^A-Z]", "", plain.upper())


def _match_known(line: str, known: list[str]) -> str:
    seen = _letters(line)
    if len(seen) < 8:
        return ""
    best, score = "", 0.0
    for name in known:
        for form in {name, re.sub(r"^(Hazrat|Hadrat|Sir)\s+", "", name)}:
            r = SequenceMatcher(None, seen, _letters(form)).ratio()
            if r > score:
                best, score = name, r
    return best if score >= 0.84 else ""


def from_cover_lines(lines: list[str], known: list[str]) -> str:
    """A "by ..." line, else a line (or two lines together) matching a known author."""
    texts = [str(l).strip() for l in lines if str(l).strip()]
    for t in texts:
        m = _BY_LINE.match(t)
        if m and not t.lower().startswith("author"):
            name = _name_part(m[1])
            if name:
                return name.title() if name.isupper() else name
    for i, t in enumerate(texts):
        for candidate in (t, f"{t} {texts[i + 1]}" if i + 1 < len(texts) else ""):
            hit = _match_known(candidate, known) if candidate else ""
            if hit:
                return hit
    return ""


def known_authors() -> list[str]:
    """The built-in list plus every author already in the library."""
    from . import paths

    names = set(KNOWN)
    import json

    for f in paths.BOOKS.glob("*/book.json"):
        try:
            names.add(json.loads(f.read_text(encoding="utf-8"))["author"]["value"])
        except Exception:
            pass
    return sorted(n for n in names if n and len(_letters(n)) >= 8)


def from_pictures(pictures: list[Path]) -> str:
    """Read the front, then the back cover. Empty when nothing matches."""
    from . import ocr

    known = known_authors()
    for picture in pictures[:2]:
        try:
            lines = [l.get("text", "") for l in ocr.read_lines(Path(picture))["lines"]]
        except Exception:
            continue
        name = from_cover_lines(lines, known)
        if name:
            return as_known(name)
    return ""


def find(capture: dict, pictures: list[Path] | None = None) -> tuple[str, str]:
    """(author, where it came from) for a book read from the store window.
    Where is "" for the store's own author field, else a note for the form."""
    name, note = _find(capture, pictures)
    return as_known(name), note


def _find(capture: dict, pictures: list[Path] | None = None) -> tuple[str, str]:
    own = str(capture.get("author", "")).strip()
    if own:
        return own, ""
    listed = str(capture.get("author_field", "")).strip()
    if listed:
        return listed, ""
    name = from_description(capture.get("description_html") or capture.get("description", ""))
    if name:
        return name, "Author taken from the “By …” line in the store’s description. Check it."
    tags = capture.get("tags") or []
    name = from_tags(tags)
    if name:
        tag = next(t for t in tags if str(t).lower().startswith("books by"))
        return name, f"Author taken from the store’s “{tag}” shelf. Check it."
    name = from_pictures(pictures or [])
    if name:
        return name, "Author read from the cover. Check the spelling."
    return "", ""
