"""Google Books lookups and Google Cloud Translation.

Both need the person's own Google Cloud API key (Settings in the app). The
key is sent in a request header, never in a URL, so it does not end up in
logs. Google is only ever asked; nothing it returns is used until the person
accepts it in the app.
"""

from __future__ import annotations

import html
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from . import paths
from .honorifics import protected_spans

SETTINGS = paths.DATA / "settings.json"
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


def load_settings() -> dict:
    if SETTINGS.exists():
        return json.loads(SETTINGS.read_text(encoding="utf-8"))
    return {}


def save_settings(changes: dict) -> dict:
    settings = {**load_settings(), **changes}
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS.write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")
    return settings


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
        "deepgram_spent": round(_deepgram().dollars(_deepgram().spent_this_month()), 2),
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


def translate(texts: list[str], source: str, glossary_text: str = "") -> list[str]:
    from .tasnif import glossary_pairs as style_guide_pairs

    # Your own glossary lines come first, so they win where both name a term.
    guide = sorted(style_guide_pairs(), key=lambda p: -len(p[0]))
    glossary = glossary_pairs(glossary_text) + guide
    payload = {
        "q": [protect(t, glossary) for t in texts],
        "source": source,
        "target": "en",
        "format": "html",
    }
    result = _request(TRANSLATE_URL, payload)
    return [unprotect(t["translatedText"]) for t in result["data"]["translations"]]
