"""Books picked in the store window (amibookstore.us).

The app's store window is a normal browser visit made by the person. When
they click "Use this book", the window reads what the product page already
shows (title, description, cover link, language, ISBN) and hands it here.
This module checks it, downloads the original cover file exactly as the
store holds it, and returns everything for the person to review in the Add
form. Nothing is saved to the library until they press Add.

The store does not list authors or page counts, so those are always typed
by the person (or filled from Google Books afterwards).
"""

from __future__ import annotations

import hashlib
import time
import urllib.error
import urllib.parse
import urllib.request
from io import BytesIO
from pathlib import Path

from PIL import Image

from . import paths, tasnif
from .book import LANGUAGES

STORE_HOSTS = {"amibookstore.us", "www.amibookstore.us"}
COVER_HOSTS = STORE_HOSTS | {"cdn.shopify.com"}
INCOMING = paths.DATA / "incoming"
MAX_COVER_BYTES = 25 * 1024 * 1024
TIMEOUT = 30

# The store's language names, mapped to the app's language codes.
_ALIASES = {"farsi": "fa", "bangla": "bn", "castilian": "es"}
_FORMATS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}


class StoreError(Exception):
    pass


def language_code(name: str) -> str | None:
    name = name.strip().lower()
    for code, label in LANGUAGES.items():
        if label.lower() == name:
            return code
    return _ALIASES.get(name)


def _check_url(url: str, hosts: set[str], what: str) -> urllib.parse.SplitResult:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("https", "http") or (parts.hostname or "").lower() not in hosts:
        raise StoreError(f"That {what} is not from amibookstore.us.")
    return parts


def original_image_url(url: str) -> str:
    """Drop Shopify's resize options so the file comes back as uploaded."""
    parts = _check_url(url, COVER_HOSTS, "cover")
    keep = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query) if k not in ("width", "height", "crop", "format")]
    return urllib.parse.urlunsplit(("https", parts.netloc, parts.path, urllib.parse.urlencode(keep), ""))


def download_cover(url: str) -> Path:
    # Asking only for JPEG and PNG stops the image server from converting the
    # file to a smaller format on the way.
    req = urllib.request.Request(url, headers={"User-Agent": "KitabClipper/0.1", "Accept": "image/jpeg,image/png,*/*;q=0.5"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            data = resp.read(MAX_COVER_BYTES + 1)
    except urllib.error.HTTPError as e:
        raise StoreError(f"The store would not send the cover (error {e.code}). Try again in a minute.") from None
    except urllib.error.URLError:
        raise StoreError("No internet connection. Try again when you are online.") from None
    if len(data) > MAX_COVER_BYTES:
        raise StoreError("The cover file is too large.")

    try:
        with Image.open(BytesIO(data)) as im:
            fmt = im.format
            im.verify()
    except Exception:
        raise StoreError("The cover link did not give an image.") from None
    if fmt not in _FORMATS:
        raise StoreError(f"The cover is a {fmt} file; only JPEG, PNG and WebP are supported.")

    INCOMING.mkdir(parents=True, exist_ok=True)
    _clear_old()
    out = INCOMING / f"{hashlib.sha256(data).hexdigest()[:16]}{_FORMATS[fmt]}"
    out.write_bytes(data)
    return out


MAX_PICTURES = 12


def download_all(urls: list[str]) -> tuple[list[dict], int]:
    """Every store picture, untouched, in the store's order. The first is
    the front cover and must arrive; others that fail are left out.

    Four at a time: quick on a laptop's connection without hammering the
    store. Each comes with a small preview for the Add form."""
    from concurrent.futures import ThreadPoolExecutor

    from .thumbs import thumb

    def one(url: str) -> dict:
        path = download_cover(original_image_url(url))
        with Image.open(path) as im:
            w, h = im.size
        return {"path": str(path), "thumb": str(thumb(path)), "width": w, "height": h, "url": url}

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(one, u) for u in urls]
    pictures, failed = [], 0
    for i, f in enumerate(futures):
        try:
            pictures.append(f.result())
        except (StoreError, OSError):
            if i == 0:
                raise
            failed += 1
    # The same file listed twice in the store comes back once.
    seen, unique = set(), []
    for pic in pictures:
        if pic["path"] not in seen:
            seen.add(pic["path"])
            unique.append(pic)
    return unique, failed


def _clear_old(max_age: float = 24 * 3600) -> None:
    """Covers that were fetched but never added are removed after a day."""
    now = time.time()
    for f in INCOMING.iterdir():
        if f.is_file() and now - f.stat().st_mtime > max_age:
            f.unlink(missing_ok=True)


def already_added(page_url: str, isbn: str) -> str | None:
    """Title of a library book that came from the same store page or ISBN."""
    import json

    digits = "".join(c for c in isbn if c.isalnum())
    if not paths.BOOKS.exists():
        return None
    for record in paths.BOOKS.glob("*/book.json"):
        try:
            data = json.loads(record.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for h in data.get("history", []):
            same_page = page_url and h.get("url") == page_url
            same_isbn = digits and "".join(c for c in h.get("isbn", "") if c.isalnum()) == digits
            if same_page or same_isbn:
                return data["title"]["value"]
    return None


def prepare(capture: dict) -> dict:
    """Turn what the store window read into a draft for the Add form."""
    if capture.get("error"):
        raise StoreError(capture["error"])
    url = str(capture.get("url", ""))
    _check_url(url, STORE_HOSTS, "page")
    page_url = urllib.parse.urlunsplit(urllib.parse.urlsplit(url)._replace(query="", fragment=""))

    title = str(capture.get("title", "")).strip()
    blurb = str(capture.get("description", "")).replace("\r\n", "\n").strip()
    if not title:
        raise StoreError("This page has no book title. Open a book's own page in the store.")
    images = [str(u) for u in capture.get("images") or [] if u][:MAX_PICTURES]
    if not images and capture.get("image"):
        images = [str(capture["image"])]
    if not images:
        raise StoreError("This book has no cover picture in the store.")

    language_name = str(capture.get("language", "")).strip()
    code = language_code(language_name) if language_name else None
    notes = []
    if not blurb:
        notes.append("The store has no description for this book. Type the blurb before adding it.")
    if language_name and not code:
        notes.append(f"The store says the language is {language_name}, which Kitab Clipper cannot translate yet. Pick the closest one, or English if the description is in English.")

    pictures, failed = download_all(images)
    from . import authors

    author, author_note = authors.find(capture, [Path(p["path"]) for p in pictures])
    if not author:
        notes.append("No author was found on the store page or the covers, so it is left blank. The video then reads the title alone. Type one in if you know it.")
    elif author_note:
        notes.append(author_note)
    if author and any(c.isalpha() and not ("LATIN" in __import__("unicodedata").name(c, "")) for c in author):
        # The narration voice is English and cannot read other scripts.
        notes.append("The store gives the author in its original script. Rewrite it in English letters so the voice can say it.")
    pages = str(capture.get("pages", "")).strip()
    try:
        from .book import normalize_price

        price = normalize_price(str(capture.get("price", "")))
    except ValueError:
        price = ""
    from .book import sale_price_before

    try:
        was_price = sale_price_before(price, str(capture.get("was_price", "")), strict=False)
    except ValueError:
        was_price = ""
    if was_price:
        notes.append(f"On sale: {price}, down from {was_price}. The outro shows both.")
    if not price:
        notes.append("The store page shows no price, so the outro will not say one. Type it under Price to add it.")
    isbn = str(capture.get("isbn", "")).strip()

    twin = already_added(page_url, isbn)
    if twin:
        notes.insert(0, f"Already in your library as “{twin}”. Adding it again makes a second copy.")

    if failed:
        notes.append(f"{failed} of the store's {len(images)} pictures could not be downloaded and are left out.")

    return {
        "url": page_url,
        "title": title,
        "author": author,
        "pages": pages if pages.isdigit() else "",
        "blurb": blurb,
        "language": code or "en",
        "language_found": bool(code),
        "store_language": language_name,
        "isbn": isbn,
        "price": price,
        "was_price": was_price,
        "cover": pictures[0]["path"],
        "pictures": pictures,
        "notes": notes,
        "approved_title": tasnif.suggestion(title),
    }
