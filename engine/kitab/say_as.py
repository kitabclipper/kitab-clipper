"""Words the person has told the voices how to say.

Settings holds a short list like "Khalifatul = Kha-lee-fa-tul". Before a
voice reads a sentence, each listed word is swapped for how it should sound.
The captions and the screen keep the real spelling: only the voice hears
the respelling. It works for every voice, built-in, Deepgram or plug-in.
"""

from __future__ import annotations

import re

MAX_ENTRIES = 100
MAX_LENGTH = 60

_cache: tuple[float, list[tuple[re.Pattern, str]]] | None = None


def parse(text: str) -> list[dict]:
    """The Settings box ("word = how to say it", one a line) as a list.
    Raises ValueError, in plain words, for a line it cannot read."""
    out = []
    for n, line in enumerate(str(text).splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        word, sep, say = line.partition("=")
        word, say = word.strip(), say.strip()
        if not sep or not word or not say:
            raise ValueError(f'Line {n} of "Say it like this" needs a word, "=", then how to say it, like: Khalifatul = Kha-lee-fa-tul')
        if len(word) > MAX_LENGTH or len(say) > MAX_LENGTH:
            raise ValueError(f'Line {n} of "Say it like this" is too long: keep each side under {MAX_LENGTH} letters.')
        out.append({"word": word, "say": say})
    if len(out) > MAX_ENTRIES:
        raise ValueError(f'"Say it like this" can hold up to {MAX_ENTRIES} words.')
    return out


def as_text(entries: list[dict]) -> str:
    return "\n".join(f"{e['word']} = {e['say']}" for e in entries)


def _rules() -> list[tuple[re.Pattern, str]]:
    """The saved list, read again only when Settings changes on disk (this is
    called for every word when timing captions)."""
    global _cache
    from . import google

    try:
        stamp = google.SETTINGS.stat().st_mtime
    except OSError:
        return []
    if _cache is None or _cache[0] != stamp:
        entries = google.load_settings().get("say_as") or []
        # Longest first, so "Khalifatul Masih" wins over "Masih".
        entries = sorted(entries, key=lambda e: -len(e.get("word", "")))
        _cache = (stamp, [(re.compile(rf"(?<!\w){re.escape(e['word'])}(?!\w)", re.I), e["say"])
                          for e in entries if e.get("word") and e.get("say")])
    return _cache[1]


def apply(text: str) -> str:
    for pattern, say in _rules():
        text = pattern.sub(lambda _m, s=say: s, text)
    return text


def signature() -> str:
    """Changes when the list does: voice samples are made again then."""
    return "|".join(f"{p.pattern}={s}" for p, s in _rules())
