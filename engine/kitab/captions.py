"""Word-by-word captions, written as an ASS subtitle file for FFmpeg.

Caption text is always the script's own words, never speech recognition
output, so a caption cannot misspell a name or a religious term.

Look:
  * Georgia bold: a book serif, so the captions read like printed text,
    which suits a channel about books. Ships with every Windows install.
  * White with a heavy black outline: stays readable over any cover colour.
  * One accent, gold (#F2C14E), like gilt lettering on a spine. It marks the
    word being spoken and the book title, nothing else.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .book import Book
from .render import CAPTION_TOP, HEIGHT, SAFE_BOTTOM, SAFE_LEFT, SAFE_RIGHT, WIDTH

# The translation label sits on the last line of the safe area, under the captions.
TAG_TOP = SAFE_BOTTOM - 50
from .voice import Narration, Word

GOLD = "&H004EC1F2"  # ASS colours are &HAABBGGRR
WHITE = "&H00FFFFFF"
BLACK = "&H00000000"

MAX_WORDS = 3
MAX_CHARS = 20
HOLD_LAST = 0.6

_BREAK_AFTER = re.compile(r"[,;:.!?۔؟।،؛]['\"”’)]*$")


# Georgia has no Arabic or Indian letters. Captions in those scripts use a
# font that has them: a bundled Noto font when present in vendor\fonts
# (Nastaliq for Urdu, Naskh for Arabic and Persian), else one that ships
# with every Windows install.
_ARABIC = re.compile("[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]")
_INDIC = re.compile("[\u0900-\u09FF]")
BUNDLED = {
    "ur": ("Noto Nastaliq Urdu", "NotoNastaliqUrdu-Regular.ttf"),
    "ar": ("Noto Naskh Arabic", "NotoNaskhArabic-Regular.ttf"),
    "fa": ("Noto Naskh Arabic", "NotoNaskhArabic-Regular.ttf"),
}


def fonts_dir() -> Path:
    from . import paths

    return paths.ROOT / "vendor" / "fonts"


def font_for(text: str, language: str) -> str | None:
    """The font for a caption, or None for the style's own (Georgia)."""
    if _ARABIC.search(text):
        name, file = BUNDLED.get(language, BUNDLED["ar"])
        return name if (fonts_dir() / file).exists() else "Segoe UI"
    if _INDIC.search(text):
        return "Nirmala UI"
    return None


def _in_font(text: str, language: str) -> str:
    font = font_for(text, language)
    if not font:
        return text
    # Slanted Arabic script reads as a mistake, so those captions stay upright.
    upright = "\\i0" if _ARABIC.search(text) else ""
    return "{\\fn" + font + upright + "}" + text


class CaptionMismatch(Exception):
    """Captions would show words that are not in the script."""


@dataclass(frozen=True)
class Event:
    start: float
    end: float
    style: str
    text: str


def _ts(seconds: float) -> str:
    cs = max(int(round(seconds * 100)), 0)
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _safe(text: str) -> str:
    # Braces and backslashes are ASS control characters.
    return text.replace("\\", "⧵").replace("{", "❴").replace("}", "❵")


def group_words(words: list[Word]) -> list[list[Word]]:
    """Short groups of up to three words, broken after punctuation."""
    groups: list[list[Word]] = []
    current: list[Word] = []
    for w in words:
        too_long = len(" ".join(x.text for x in [*current, w])) > MAX_CHARS
        if current and (len(current) == MAX_WORDS or too_long):
            groups.append(current)
            current = []
        current.append(w)
        if _BREAK_AFTER.search(w.text):
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    return groups


def build_events(book: Book, narration: Narration) -> list[Event]:
    title_words = [w for w in narration.words if w.sentence == 0]
    body_words = [w for w in narration.words if w.sentence > 0]
    groups = group_words(body_words)

    events: list[Event] = []

    from .script import by_word

    language = book.video_language

    # Title card: the title and author exactly as stored, shown while the
    # title line is spoken, so viewers with sound off still know the book.
    if title_words:
        card_end = groups[0][0].start if groups else title_words[-1].end + HOLD_LAST
        events.append(
            Event(
                title_words[0].start,
                card_end,
                "Title",
                _in_font(_safe(book.narration_title().value), language)
                + ("\\N{\\rByline}" + _in_font(f"{by_word(language)} {_safe(book.author.value)}", language)
                   if book.author.value.strip() else ""),
            )
        )

    # Honest label for translated narration, on screen the whole video.
    if book.language != "en" and not book.native and narration.words:
        events.append(
            Event(0, narration.words[-1].end + HOLD_LAST, "Tag", f"Translated from {_safe(book.language_name)}")
        )

    for gi, group in enumerate(groups):
        group_end = groups[gi + 1][0].start if gi + 1 < len(groups) else group[-1].end + HOLD_LAST
        for wi, word in enumerate(group):
            end = group[wi + 1].start if wi + 1 < len(group) else group_end
            parts = []
            for j, w in enumerate(group):
                text = _safe(w.text)
                parts.append(f"{{\\c{GOLD}}}{text}{{\\c{WHITE}}}" if j == wi else text)
            events.append(Event(word.start, end, "Caption", _in_font(" ".join(parts), language)))
    return events


def check_matches_script(book: Book, spoken: list[str], narration: Narration) -> None:
    """Every captioned word must be a script word, in order."""
    script_words = " ".join(spoken).split()
    narrated = [w.text for w in narration.words]
    if narrated != script_words:
        raise CaptionMismatch("narration words differ from the script")

    norm = lambda s: re.sub(r"\W+", "", s.lower())
    title_line = norm(spoken[0])
    if norm(book.spoken_title()) not in title_line or (book.author.value.strip() and norm(book.author.value) not in title_line):
        raise CaptionMismatch("title card does not match the spoken title line")


def write_ass(events: list[Event], out: Path) -> Path:
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {WIDTH}
PlayResY: {HEIGHT}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,Georgia,74,{WHITE},{WHITE},{BLACK},{BLACK},-1,0,0,0,100,100,0,0,1,6,0,8,{SAFE_LEFT},{WIDTH - SAFE_RIGHT},{CAPTION_TOP},-1
Style: Title,Georgia,80,{GOLD},{GOLD},{BLACK},{BLACK},-1,0,0,0,100,100,0,0,1,6,0,8,{SAFE_LEFT},{WIDTH - SAFE_RIGHT},{CAPTION_TOP},-1
Style: Byline,Georgia,54,{WHITE},{WHITE},{BLACK},{BLACK},0,1,0,0,100,100,0,0,1,5,0,8,{SAFE_LEFT},{WIDTH - SAFE_RIGHT},{CAPTION_TOP},-1
Style: Tag,Segoe UI,34,{WHITE},{WHITE},{BLACK},{BLACK},0,1,0,0,100,100,0,0,1,4,0,8,{SAFE_LEFT},{WIDTH - SAFE_RIGHT},{TAG_TOP},-1
Style: OutroLabel,Segoe UI Semibold,38,{GOLD},{GOLD},{BLACK},{BLACK},0,0,0,0,100,100,9,0,1,3,0,8,{SAFE_LEFT},{WIDTH - SAFE_RIGHT},0,-1
Style: OutroSite,Georgia,76,{WHITE},{WHITE},{BLACK},{BLACK},-1,0,0,0,100,100,0,0,1,5,0,8,{SAFE_LEFT},{WIDTH - SAFE_RIGHT},0,-1
Style: OutroLink,Segoe UI,42,&H00E6E6E6,&H00E6E6E6,{BLACK},{BLACK},0,0,0,0,100,100,1,0,1,3,0,8,{SAFE_LEFT},{WIDTH - SAFE_RIGHT},0,-1
Style: OutroNote,Georgia,50,{WHITE},{WHITE},{BLACK},{BLACK},0,1,0,0,100,100,0,0,1,4,0,8,{SAFE_LEFT},{WIDTH - SAFE_RIGHT},0,-1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [
        f"Dialogue: 0,{_ts(e.start)},{_ts(e.end)},{e.style},,0,0,0,,{e.text}"
        for e in events
    ]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(header + "\n".join(lines) + "\n", encoding="utf-8-sig")
    return out
