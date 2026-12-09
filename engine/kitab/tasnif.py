"""Approved English titles for the Promised Messiah's (as) books.

From the TASNIF style guide, Appendix B (data/tasnif_titles.json). Used in
three places, and never changes a book by itself:
  - the Add and Edit forms suggest the approved English title when a
    book's title matches one (the person decides);
  - translation keeps these titles as the approved English, never Google's
    own wording;
  - the voice reads the style guide's marked letters (ā, ḥ, ‘) as plain
    letters, while captions keep them as written.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / "data" / "tasnif_titles.json"
SOURCE_NOTE = "TASNIF style guide"

# Ayn and hamza marks in transliteration. ’ and ' are also the English
# apostrophe, so they stay in contractions and possessives (don’t, Noah’s)
# and go everywhere else (Qur’ān, Du‘ā’).
_AYN_HAMZA = "‘ʿʾ`"
_HAMZA = re.compile(r"(?<=\w)['’](?!(?:s|t|re|ll|ve|d|m)\b)")


@dataclass(frozen=True)
class Title:
    n: int
    title: str  # transliterated, as the guide writes it
    english: str  # the approved English title

    def to_json(self) -> dict:
        return {"n": self.n, "title": self.title, "english": self.english, "source": SOURCE_NOTE}


@lru_cache(maxsize=1)
def titles() -> tuple[Title, ...]:
    data = json.loads(DATA.read_text(encoding="utf-8"))
    return tuple(Title(b["n"], b["title"], b["english"]) for b in data["books"])


def plain_letters(text: str) -> str:
    """ā→a, Ḥ→H, drop ayn/hamza marks. Latin letters only; other scripts untouched."""
    out = []
    for ch in unicodedata.normalize("NFD", text):
        if unicodedata.combining(ch) and out and out[-1].isascii():
            continue
        out.append(ch)
    text = unicodedata.normalize("NFC", "".join(out))
    text = re.sub(f"[{_AYN_HAMZA}]", "", text)
    return _HAMZA.sub("", text)


def fold(text: str) -> str:
    """Comparison key: plain letters, lower case, words only."""
    text = plain_letters(text).replace("'", "").replace("’", "").lower()
    return " ".join(re.findall(r"[a-z0-9]+", text))


def _contains(haystack: str, needle: str) -> bool:
    return f" {needle} " in f" {haystack} "


def match(title: str) -> Title | None:
    """The guide entry this title names, or None.

    The whole title must be the transliterated title or the approved
    English one; a store title that adds a subtitle in brackets, such as
    "Kashti-e-Nuh (Noah's Ark)", also counts when the transliterated part
    is long enough not to be a coincidence.
    """
    key = fold(title)
    if not key:
        return None
    # Hyphens and spacing vary ("Haqiqatul-Wahi", "Haqiqat-ul-Wahi"), so
    # whole titles are compared with the spaces taken out.
    joined = key.replace(" ", "")
    best: Title | None = None
    for t in titles():
        translit, english = fold(t.title), fold(t.english)
        if joined in (translit.replace(" ", ""), english.replace(" ", "")):
            return t
        if len(translit) >= 8 and _contains(key, translit):
            if best is None or len(translit) > len(fold(best.title)):
                best = t
    return best


def suggestion(title: str) -> dict | None:
    """What the forms show: only when the title is not already the approved one."""
    t = match(title)
    # Already the approved title, give or take an apostrophe or marked letter.
    if t is None or fold(title) == fold(t.english):
        return None
    return t.to_json()


def glossary_pairs() -> list[tuple[str, str]]:
    """Transliterated title = approved English, written both with and without marks."""
    pairs = []
    for t in titles():
        pairs.append((t.title, t.english))
        plain = plain_letters(t.title)
        if plain != t.title:
            pairs.append((plain, t.english))
    return pairs
