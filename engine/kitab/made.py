"""How each video was made, kept beside it: the voice, the look and how the
"Say it like this" words were said. It lets the app notice that a video says a
word whose sound has changed since, and make the video again the same way.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from . import safe_file

NAME = "made.json"


def _sounds(text: str) -> dict[str, str]:
    """The saved words this text contains, with how each is said now."""
    from . import google

    found = {}
    for e in google.load_settings().get("say_as") or []:
        word, say = e.get("word", ""), e.get("say", "")
        if word and say and re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text, re.I):
            found[word.lower()] = say
    return found


def save(video: Path, script: str, choices: dict) -> None:
    note = {"script": script, "sounds": _sounds(script), "choices": choices}
    safe_file.write_text(video.parent / NAME, json.dumps(note, ensure_ascii=False, indent=1))


def load(video: Path) -> dict | None:
    try:
        return json.loads((video.parent / NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def old_price(video: Path, book) -> str:
    """The price this video gives when the store has changed it since, as
    "$7.00" or "$7.00, was $10.00"; "" when it is still right. (A price typed
    by hand counts as an edit of the book instead.)"""
    if ((load(video) or {}).get("choices") or {}).get("outro") == "off":
        return ""  # only the outro gives the price
    made_at = video.stat().st_mtime
    for h in book.history:
        if h.get("change") == "price from the store" and datetime.fromisoformat(h["at"]).timestamp() > made_at:
            then = (h.get("old", ""), h.get("was_old", ""))
            if not then[0] or then == (book.price, book.was_price):
                return ""
            return f"{then[0]}, was {then[1]}" if then[1] else then[0]
    return ""


def changed_words(video: Path, text: str) -> list[str]:
    """Words this video says differently from the list in Settings now.
    `text` stands in for the script of a video made before notes were kept."""
    note = load(video)
    if note is None:
        # Nobody knows how an older video said them, so any listed word counts.
        return sorted(_sounds(text))
    if note.get("choices", {}).get("voice") == "recording":
        return []  # the person's own reading does not use the list
    now, then = _sounds(note.get("script", "")), note.get("sounds", {})
    return sorted(w for w in {**now, **then} if now.get(w) != then.get(w))
