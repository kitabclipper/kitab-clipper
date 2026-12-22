"""Google Books lookups and Google Cloud Translation.

Both need the person's own Google Cloud API key (Settings in the app). The
key is sent in a request header, never in a URL, so it does not end up in
logs. Google is only ever asked; nothing it returns is used until the person
accepts it in the app.
"""

from __future__ import annotations

import html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from . import kept_keys, paths
from .honorifics import protected_spans

SETTINGS = paths.DATA / "settings.json"
_APP_SETTINGS = SETTINGS  # tests and tools that use another file never touch the kept keys
BOOKS_URL = "https://www.googleapis.com/books/v1/volumes"
TRANSLATE_URL = "https://translation.googleapis.com/language/translate/v2"
TIMEOUT = 20


class GoogleError(Exception):
    pass


# ---------- settings ----------

def _imagegen_public(s: dict) -> dict:
    from . import bookcase, imagegen
    key = s.get("openai_api_key", "")
    return {
        "openai_key_set": bool(key),
        "openai_key_hint": f"…{key[-4:]}" if len(key) >= 8 else "",
        "imagegen_monthly_limit": imagegen.monthly_limit(s),
        "imagegen_spent": round(imagegen.spent_this_month(), 2),
        "imagegen_cost": imagegen.COST_PER_PICTURE,
        "imagegen_per_press": imagegen.MAX_PER_PRESS,
        "imagegen_max": imagegen.MAX_STORED,
        "bookcase_style": "ai" if s.get("bookcase_style") == "ai" else "drawn",
        "bookcase_pictures": [str(p) for p in bookcase.pictures()],
    }


def _deepgram():
    from . import deepgram_voice
    return deepgram_voice


def _elevenlabs_public(s: dict) -> dict:
    from . import elevenlabs_voice
    key = s.get("elevenlabs_api_key", "")
    return {
        "elevenlabs_key_set": bool(key),
        "elevenlabs_key_hint": f"…{key[-4:]}" if len(key) >= 8 else "",
        "elevenlabs_monthly_limit": elevenlabs_voice.monthly_limit(s),
        "elevenlabs_spent": round(elevenlabs_voice.spent_dollars(), 2),
    }


def _settings_file() -> tuple[dict, bool]:
    """The settings on disk, and whether the file is damaged."""
    try:
        settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}, False
    except ValueError:
        return {}, True
    return (settings, False) if isinstance(settings, dict) else ({}, True)


def load_settings() -> dict:
    """The saved settings. A key this copy of the app has never had comes back
    from Windows Credential Manager; one the person removed is saved as "",
    so it stays removed."""
    settings, _ = _settings_file()
    if SETTINGS != _APP_SETTINGS:
        return settings
    kept = kept_keys.read()
    merged = {**kept, **settings}
    # Keys saved before 1.5.0 get their second copy the first time they are read.
    if any(merged.get(k) and k not in kept for k in kept_keys.KEYS):
        kept_keys.write(merged)
    return merged


def save_settings(changes: dict) -> dict:
    settings = {**load_settings(), **changes}
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    if _settings_file()[1]:  # keep a damaged file to look at, rather than write over it
        _replace(SETTINGS, SETTINGS.with_name("settings.damaged.json"))
    # Written beside it, then swapped in whole, so closing the app or losing
    # power halfway never leaves half a file.
    new = SETTINGS.with_name(f"settings.{os.getpid()}.tmp")
    new.write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")
    try:
        _replace(new, SETTINGS)
    finally:
        new.unlink(missing_ok=True)
    if SETTINGS == _APP_SETTINGS:
        kept_keys.write(settings)
    return settings


def _replace(source, target) -> None:
    """Windows refuses while another part of the app is reading the file, so try for a second."""
    for wait in (0.05,) * 20:
        try:
            os.replace(source, target)
            return
        except PermissionError:
            time.sleep(wait)
    os.replace(source, target)


def _say_as_text(s: dict) -> str:
    from .say_as import as_text

    return as_text(s.get("say_as") or [])


def public_settings() -> dict:
    """Settings safe to show in the window: the key itself is never sent back."""
    s = load_settings()
    key = s.get("google_api_key", "")
    return {
        "google_key_set": bool(key),
        "google_key_hint": f"…{key[-4:]}" if len(key) >= 8 else "",
        "glossary": s.get("glossary", ""),
        "outro_text": s.get("outro_text", ""),
        "outro_spoken": bool(s.get("outro_spoken", False)),
        "check_updates": bool(s.get("check_updates", True)),
        **_imagegen_public(s),
        "post_template": s.get("post_template", ""),
        "deepgram_key_set": bool(s.get("deepgram_api_key", "")),
        "deepgram_monthly_limit": _deepgram().monthly_limit(s),
        "deepgram_spent": round(_deepgram().spent_dollars(), 2),
        **_elevenlabs_public(s),
        "say_as": _say_as_text(s),
        "deepgram_pace": s.get("deepgram_pace", _deepgram().DEFAULT_PACE),
        "deepgram_key_hint": f"…{s.get('deepgram_api_key', '')[-4:]}" if len(s.get("deepgram_api_key", "")) >= 8 else "",
        "post_tags": s.get("post_tags", ""),
    }


def _key() -> str:
    key = load_settings().get("google_api_key", "").strip()
    if not key:
        raise GoogleError("Add your Google API key in Settings first.")
    return key


def _request(url: str, data: dict | None = None) -> dict:
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, method="POST" if body else "GET")
    req.add_header("X-Goog-Api-Key", _key())
    if body:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            message = json.loads(e.read().decode("utf-8"))["error"]["message"]
        except Exception:
            message = str(e)
        raise GoogleError(f"Google said: {message}") from None
    except urllib.error.URLError:
        raise GoogleError("No internet connection. Try again when you are online.") from None


# ---------- Google Books ----------

def parse_volumes(payload: dict) -> list[dict]:
    out = []
    for item in payload.get("items", []):
        info = item.get("volumeInfo", {})
        isbns = {i.get("type"): i.get("identifier") for i in info.get("industryIdentifiers", [])}
        out.append(
            {
                "volume_id": item.get("id", ""),
                "title": info.get("title", ""),
                "subtitle": info.get("subtitle", ""),
                "authors": info.get("authors", []),
                "pages": str(info.get("pageCount", "") or ""),
                "publisher": info.get("publisher", ""),
                "published": info.get("publishedDate", ""),
                "isbn": isbns.get("ISBN_13") or isbns.get("ISBN_10") or "",
            }
        )
    return out


def lookup_book(title: str, author: str = "") -> list[dict]:
    q = f'intitle:"{title}"'
    if author:
        q += f' inauthor:"{author}"'
    params = urllib.parse.urlencode({"q": q, "maxResults": 5, "printType": "books"})
    return parse_volumes(_request(f"{BOOKS_URL}?{params}"))


def lookup_isbn(isbn: str) -> list[dict]:
    digits = "".join(c for c in isbn if c.isdigit() or c in "Xx")
    if not digits:
        return []
    params = urllib.parse.urlencode({"q": f"isbn:{digits}", "maxResults": 5})
    return parse_volumes(_request(f"{BOOKS_URL}?{params}"))


# ---------- Translation ----------

def glossary_pairs(text: str) -> list[tuple[str, str]]:
    """Parse "original = English" lines from the glossary setting."""
    pairs = []
    for line in text.splitlines():
        if "=" in line:
            src, dst = (part.strip() for part in line.split("=", 1))
            if src and dst:
                pairs.append((src, dst))
    # Longest first so "Holy Quran" wins over "Quran".
    return sorted(pairs, key=lambda p: -len(p[0]))


def protect(text: str, glossary: list[tuple[str, str]]) -> str:
    """Escape text as HTML and wrap words the translator must not touch.

    Glossary terms are swapped for their agreed English form, and honorific
    signs and short forms are kept exactly as written.
    """
    keep = [(a, b, text[a:b]) for a, b in protected_spans(text)]
    for src, dst in glossary:
        for m in re.finditer(re.escape(src), text):
            if not any(a < m.end() and m.start() < b for a, b, _ in keep):
                keep.append((m.start(), m.end(), dst))
    keep.sort()

    out, pos = [], 0
    for a, b, replacement in keep:
        out.append(html.escape(text[pos:a]))
        out.append(f'<span class="notranslate">{html.escape(replacement)}</span>')
        pos = b
    out.append(html.escape(text[pos:]))
    return "".join(out)


def unprotect(translated: str) -> str:
    text = re.sub(r'<span class="notranslate">(.*?)</span>', r"\1", translated)
    text = re.sub(r"<[^>]+>", "", text)
    return " ".join(html.unescape(text).split())


# Google Translate's website takes at most 5,000 characters at a time.
WEB_LIMIT = 5000


def _all_glossary(glossary_text: str) -> list[tuple[str, str]]:
    from .tasnif import glossary_pairs as style_guide_pairs

    # Your own glossary lines come first, so they win where both name a term.
    guide = sorted(style_guide_pairs(), key=lambda p: -len(p[0]))
    return glossary_pairs(glossary_text) + guide


def web_source(texts: list[str], glossary_text: str = "") -> str:
    """The text to put in Google Translate's website: one paragraph each.

    The website can't be told to leave words alone, so glossary terms are
    swapped for their agreed English before it sees them (it nearly always
    passes English words through). Honorific signs stay as written.
    """
    glossary = _all_glossary(glossary_text)
    out = []
    for text in texts:
        keep = list(protected_spans(text))
        swaps = []
        for src, dst in glossary:
            for m in re.finditer(re.escape(src), text):
                if not any(a < m.end() and m.start() < b for a, b in keep + [s[:2] for s in swaps]):
                    swaps.append((m.start(), m.end(), dst))
        swaps.sort()
        pieces, pos = [], 0
        for a, b, dst in swaps:
            pieces.append(text[pos:a]); pieces.append(dst); pos = b
        pieces.append(text[pos:])
        # One paragraph per text: line breaks inside a text become spaces.
        out.append(" ".join("".join(pieces).split()))
    return "\n\n".join(out)


def split_web_result(text: str, count: int) -> list[str]:
    """The website's English, back into the texts that went in.

    The first count-1 paragraphs are one text each; the rest is the last
    text (a blurb whose sentences Google split into paragraphs still works).
    """
    parts = [" ".join(p.split()) for p in text.replace("\r", "").split("\n\n")]
    parts = [p for p in parts if p]
    if len(parts) < count:
        raise ValueError("The translation came back in fewer parts than were sent. Check the Google window shows the whole translation, then try again.")
    return parts[: count - 1] + [" ".join(parts[count - 1 :])]


def restore_signs(original: str, english: str) -> tuple[str, bool]:
    """Put the original's honorifics back, exactly as written.

    The website can't be told to leave them alone, so it may turn ﷺ into
    "(PBUH)". When the English has as many honorifics as the original, each
    is swapped back in order. Returns the text and whether they matched up.
    """
    signs = [original[a:b] for a, b in protected_spans(original)]
    spans = protected_spans(english)
    if len(signs) != len(spans):
        return english, False
    out, pos = [], 0
    for (a, b), sign in zip(spans, signs):
        out.append(english[pos:a]); out.append(sign); pos = b
    out.append(english[pos:])
    return "".join(out), True


def translate(texts: list[str], source: str, glossary_text: str = "") -> list[str]:
    glossary = _all_glossary(glossary_text)
    payload = {
        "q": [protect(t, glossary) for t in texts],
        "source": source,
        "target": "en",
        "format": "html",
    }
    result = _request(TRANSLATE_URL, payload)
    return [unprotect(t["translatedText"]) for t in result["data"]["translations"]]
