"""The book record.

The engine never changes a book's details on its own. Only the person using
the app can edit them, and every edit is kept in the book's history with the
old and new value. Every value carries where it came from, so the app can
warn when something did not come from the store (for example a page count
looked up on Google, or a translated blurb).
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path

from . import paths, safe_file

# Where a value came from. Anything other than "store" or "manual" must be
# shown to the user as a warning before rendering.
SOURCES = ("store", "manual", "google", "translated")

# Languages a book can be in. Every one except English is translated to
# English (Google Cloud Translation codes) before narration.
LANGUAGES = {
    "en": "English",
    "ur": "Urdu",
    "ar": "Arabic",
    "fa": "Persian",
    "bn": "Bengali",
    "hi": "Hindi",
    "es": "Spanish",
    "fr": "French",
    "de": "German",
    "pt": "Portuguese",
    "ru": "Russian",
    "tr": "Turkish",
    "id": "Indonesian",
    "sw": "Swahili",
}

EDITABLE = ("title", "author", "pages", "blurb")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class Sourced:
    value: str
    source: str = "manual"
    note: str = ""

    def __post_init__(self) -> None:
        if self.source not in SOURCES:
            raise ValueError(f"unknown source {self.source!r}, expected one of {SOURCES}")


@dataclass(frozen=True)
class Translation:
    """An English version of a non-English title and blurb.

    Kept beside the original, never in place of it. It is only used for a
    video once the person has read it and approved it.
    """

    title: str
    blurb: str
    from_lang: str
    engine: str  # "google", "opus" (offline draft) or "manual"
    approved: bool = False


class NeedsTranslation(Exception):
    """A non-English book has no approved English translation yet."""


@dataclass(frozen=True)
class Book:
    book_id: str
    title: Sourced
    author: Sourced
    pages: Sourced
    blurb: Sourced
    language: str
    cover_file: str
    cover_sha256: str
    translation: Translation | None = None
    history: tuple[dict, ...] = field(default_factory=tuple)
    edited_at: str = ""
    # The book's own pictures besides the cover (back cover, inside pages),
    # each {"file": "pictures/1.jpg", "sha256": ..., "url": where it came from}.
    # Kept byte for byte like the cover, and always shown whole in videos.
    pictures: tuple[dict, ...] = field(default_factory=tuple)
    # Where to buy it, shown in the outro. Store books have the store page;
    # a link typed in Edit details overrides it.
    store_url: str = ""
    # The price said in the outro, as "$7.00": read from the store page when
    # the book is added there, or typed in Edit details. Empty means none.
    price: str = ""
    # When the book is on sale: the price before the sale ("$10.00"), shown
    # struck through beside `price` in the outro. Empty when not on sale.
    was_price: str = ""
    # Set only on the copy used to make a video in the book's own language
    # (from its own text, no translation). Never saved.
    native: bool = field(default=False, compare=False)

    def in_own_language(self) -> "Book":
        """The copy used for a video in the book's own language."""
        if self.language == "en":
            raise ValueError("This book is already in English.")
        from .authors import in_language

        return replace(self, native=True, author=replace(self.author, value=in_language(self.author.value, self.language)))

    @property
    def video_language(self) -> str:
        """The language the video speaks and shows."""
        return self.language if self.native else "en"

    @property
    def link(self) -> str:
        if self.store_url:
            return self.store_url
        return next((h["url"] for h in self.history if h.get("url", "").startswith("http")), "")

    @property
    def folder(self) -> Path:
        return paths.BOOKS / self.book_id

    @property
    def cover_path(self) -> Path:
        return self.folder / self.cover_file

    def picture_paths(self, verify: bool = False) -> list[Path]:
        """Own pictures still present at their recorded size. With verify,
        also unchanged byte for byte (done when making a video; the library
        list skips it so a big library opens quickly on a laptop)."""
        out = []
        for pic in self.pictures:
            path = self.folder / pic["file"]
            if not path.is_file() or path.stat().st_size != pic.get("size", path.stat().st_size):
                continue
            if verify and _sha256(path) != pic["sha256"]:
                continue
            out.append(path)
        return out

    @property
    def language_name(self) -> str:
        return LANGUAGES.get(self.language, self.language)

    def narration_title(self) -> Sourced:
        if self.language == "en" or self.native:
            return self.title
        t = self._approved_translation()
        return Sourced(t.title or self.title.value, "translated", f"from {self.language_name}")

    def spoken_title(self) -> str:
        """The title as the voice reads it: anything in parentheses left out
        ("Islam and Human Rights (Hardcover)" is read "Islam and Human Rights").
        The title itself, and the title card on screen, stay as stored."""
        full = self.narration_title().value
        said = re.sub(r"\s*[(（][^()（）]*[)）]", "", full)
        said = re.sub(r"\s{2,}", " ", said).strip(" ,:;-")
        return said or full

    def narration_blurb(self) -> Sourced:
        if self.language == "en" or self.native:
            return self.blurb
        t = self._approved_translation()
        return Sourced(t.blurb, "translated", f"from {self.language_name}")

    def _approved_translation(self) -> Translation:
        if not self.translation:
            raise NeedsTranslation(f"This book is in {self.language_name}. Translate the blurb to English first.")
        if not self.translation.approved:
            raise NeedsTranslation("Read and approve the English translation before making a video.")
        return self.translation

    def warnings(self) -> list[str]:
        out = []
        for name in EDITABLE:
            f: Sourced = getattr(self, name)
            if f.source == "google":
                out.append(f"{name.capitalize()} came from Google Books, not the store.")
        if self.native:
            out.append(f"Made in {self.language_name} from the book's own text, with no translation.")
        elif self.language != "en":
            if not self.translation:
                out.append(f"This book is in {self.language_name}. An English video needs a translation first; a video in {self.language_name} can be made from its own text.")
            elif not self.translation.approved:
                out.append("The English translation has not been approved yet.")
            else:
                out.append(f"Narration uses an English translation from {self.language_name}. The video is labelled as translated.")
        return out


class CoverChanged(Exception):
    """The cover on disk no longer matches the fingerprint taken when it was added."""


def normalize_price(text: str) -> str:
    """ "7", "7.0", "$7.00", "USD 7" -> "$7.00"; "" -> "". Anything else is refused."""
    raw = str(text or "").strip()
    if not raw:
        return ""
    number = re.sub(r"(?i)^(usd|us\$|\$)\s*|\s*(usd|dollars?)$", "", raw).replace(",", "").strip()
    if not re.fullmatch(r"\d{1,5}(\.\d{1,2})?", number):
        raise ValueError("The price must be a number of dollars, like 7 or 12.50.")
    return f"${float(number):.2f}"


def sale_price_before(price: str, was: str, strict: bool = True) -> str:
    """The price before a sale, as "$10.00", or "" when there is no sale.

    Only a price higher than the price now is a sale. A typed one that is
    not higher is refused (`strict`); one left over from an old sale after
    the price changed is simply dropped.
    """
    was = normalize_price(was)
    if not was:
        return ""
    now = normalize_price(price)
    if not now:
        if strict:
            raise ValueError("Type the price now as well as the price before the sale.")
        return ""
    if float(was[1:]) <= float(now[1:]):
        if strict:
            raise ValueError("The price before the sale must be higher than the price now.")
        return ""
    return was


def set_store_prices(book_id: str, price: str, was: str) -> tuple[Book, bool]:
    """The price (and sale) the store shows now, from a price check.
    Returns the book and whether anything changed. Never touches anything else."""
    book = load_book(book_id, check_cover=False)
    price = normalize_price(price)
    was = sale_price_before(price, was, strict=False)
    if not price or (price, was) == (book.price, book.was_price):
        return book, False
    entry = {"at": _now(), "change": "price from the store", "old": book.price, "new": price}
    if was or book.was_price:
        entry["was_old"], entry["was_new"] = book.was_price, was
    book = replace(book, price=price, was_price=was, history=book.history + (entry,))
    return save_book(book), True


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _slug(text: str) -> str:
    slug = re.sub(r"[^\w]+", "-", text.lower()).strip("-")
    return slug[:60].rstrip("-") or "book"


def _unique_id(title: str) -> str:
    base = _slug(title)
    book_id, n = base, 2
    while (paths.BOOKS / book_id).exists():
        book_id, n = f"{base}-{n}", n + 1
    return book_id


def save_book(book: Book) -> Book:
    data = asdict(book)
    data.pop("native", None)
    data["history"] = list(book.history)
    data["pictures"] = list(book.pictures)
    safe_file.write_text(book.folder / "book.json", json.dumps(data, indent=2, ensure_ascii=False))
    return book


def _copy_cover(source: Path, folder: Path) -> tuple[str, str]:
    """Never writes over a cover already there: the old one stays good until
    the book is saved with the new one."""
    if not source.is_file():
        raise ValueError(f"Cover file not found: {source}")
    name, n = "cover" + source.suffix.lower(), 2
    while (folder / name).exists():
        name, n = f"cover-{n}{source.suffix.lower()}", n + 1
    shutil.copyfile(source, folder / name)
    return name, _sha256(folder / name)


def add_book(
    title: Sourced,
    author: Sourced,
    pages: Sourced,
    blurb: Sourced,
    cover_source: Path,
    language: str = "en",
    origin: dict | None = None,
    pictures: list[tuple[Path, str]] | None = None,
    price: str = "",
    was_price: str = "",
) -> Book:
    """Copy the cover (and any other pictures of the book, with where each
    came from) into the library byte for byte and write book.json."""
    # The author may be left blank when it is not known: the video then reads
    # the title alone.
    if not title.value.strip() or not blurb.value.strip():
        raise ValueError("Title and blurb are required.")
    if language not in LANGUAGES:
        raise ValueError(f"Unsupported language {language!r}")
    if not cover_source.is_file():
        raise ValueError(f"Cover file not found: {cover_source}")
    price, was_price = normalize_price(price), sale_price_before(price, was_price)

    book_id = _unique_id(title.value)
    folder = paths.BOOKS / book_id
    folder.mkdir(parents=True)
    cover_file, digest = _copy_cover(cover_source, folder)
    own = []
    for n, (src, url) in enumerate(pictures or [], 1):
        if not src.is_file():
            continue
        (folder / "pictures").mkdir(exist_ok=True)
        name = f"pictures/{n}{src.suffix.lower()}"
        shutil.copyfile(src, folder / name)
        own.append({"file": name, "sha256": _sha256(folder / name), "size": (folder / name).stat().st_size, "url": url})

    book = Book(
        book_id=book_id,
        title=title,
        author=author,
        pages=pages,
        blurb=blurb,
        language=language,
        cover_file=cover_file,
        cover_sha256=digest,
        history=({"at": _now(), "change": "added", **(origin or {})},),
        pictures=tuple(own),
        price=price,
        was_price=was_price,
    )
    return save_book(book)


def update_book(
    book_id: str,
    changes: dict[str, str],
    new_cover: Path | None = None,
    notes: dict[str, str] | None = None,
    pictures: list[dict] | None = None,
) -> Book:
    """Apply edits the person made by hand, recording each old and new value.

    A new cover is also how a book whose cover file was damaged gets repaired,
    so the cover check is skipped when one is supplied. `notes` replaces the
    "edited by hand" note on a field, e.g. a title taken from the style guide.
    """
    notes = notes or {}
    book = load_book(book_id, check_cover=new_cover is None)
    history = list(book.history)
    updates: dict = {}
    at = _now()

    for name in EDITABLE:
        if name not in changes:
            continue
        new = str(changes[name]).strip()
        old: Sourced = getattr(book, name)
        if new == old.value:
            continue
        if name in ("title", "blurb") and not new:
            raise ValueError(f"{name.capitalize()} cannot be empty.")
        note = notes.get(name) or ("edited by hand" if old.source != "manual" else old.note)
        updates[name] = Sourced(new, "manual", note)
        history.append({"at": at, "change": "edited", "field": name, "old": old.value, "new": new})

    language = changes.get("language", book.language)
    if language not in LANGUAGES:
        raise ValueError(f"Unsupported language {language!r}")
    if language != book.language:
        updates["language"] = language
        history.append({"at": at, "change": "edited", "field": "language", "old": book.language, "new": language})

    if "store_url" in changes:
        url = str(changes["store_url"]).strip()
        if url and not re.match(r"^https?://[^\s/]+\.[^\s]+$", url):
            raise ValueError("The store link must be a web address starting with https://")
        if url != book.link:  # the form shows the store page's link; unchanged is no edit
            updates["store_url"] = url
            history.append({"at": at, "change": "edited", "field": "store link", "old": book.store_url, "new": url})

    if "price" in changes:
        price = normalize_price(changes["price"])
        if price != book.price:
            updates["price"] = price
            history.append({"at": at, "change": "edited", "field": "price", "old": book.price, "new": price})
    if "price" in changes or "was_price" in changes:
        price = updates.get("price", book.price)
        was = sale_price_before(price, changes.get("was_price", book.was_price), strict="was_price" in changes)
        if was != book.was_price:
            updates["was_price"] = was
            history.append({"at": at, "change": "edited", "field": "price before the sale", "old": book.was_price, "new": was})

    # Everything typed is checked by now. New files go in beside the old ones,
    # which are removed only once the book is saved without them.
    added: list[Path] = []
    gone: list[Path] = []
    try:
        if new_cover is not None:
            cover_file, digest = _copy_cover(new_cover, book.folder)
            added.append(book.folder / cover_file)
            gone.append(book.cover_path)
            updates["cover_file"], updates["cover_sha256"] = cover_file, digest
            history.append({"at": at, "change": "cover replaced", "old": book.cover_sha256, "new": digest})

        if pictures is not None:
            kept = _set_pictures(book, pictures, added, gone)
            if kept != list(book.pictures):
                updates["pictures"] = tuple(kept)
                history.append({"at": at, "change": "pictures changed", "old": len(book.pictures), "new": len(kept)})

        if not updates:
            return book

        # A translation describes the old text; once the original changes it no
        # longer matches, so it has to be redone and approved again.
        if book.translation and ({"title", "blurb", "language"} & updates.keys()):
            updates["translation"] = None
            history.append({"at": at, "change": "translation cleared", "reason": "original text changed"})

        saved = save_book(replace(book, **updates, history=tuple(history), edited_at=at))
    except BaseException:
        _remove(added)
        raise
    _remove(gone)
    return saved


def _remove(files: list[Path]) -> None:
    for f in files:
        try:
            f.unlink(missing_ok=True)
        except OSError:
            pass  # open somewhere else: a spare file is harmless


def set_google_value(book_id: str, name: str, value: str, volume_id: str) -> Book:
    """Fill an empty field from Google Books. Never overwrites existing data."""
    book = load_book(book_id)
    current: Sourced = getattr(book, name)
    if current.value.strip():
        raise ValueError(f"{name.capitalize()} already has a value; edit it by hand instead.")
    at = _now()
    history = [*book.history, {"at": at, "change": "filled from Google Books", "field": name, "new": value, "volume": volume_id}]
    return save_book(replace(book, **{name: Sourced(value, "google", f"Google Books volume {volume_id}")}, history=tuple(history), edited_at=at))


def set_translation(book_id: str, translation: Translation, note: str) -> Book:
    book = load_book(book_id)
    at = _now()
    history = [*book.history, {"at": at, "change": note, "engine": translation.engine}]
    return save_book(replace(book, translation=translation, history=tuple(history), edited_at=at))


def _set_pictures(book: Book, wanted: list[dict], added: list[Path], gone: list[Path]) -> list[dict]:
    """The book's own pictures as the person left them in the form, in their
    order. Ones already in the book are kept as they are; new files are
    copied in byte for byte (and listed in `added`); ones taken out are
    listed in `gone`, to remove from the book's folder once it is saved (the
    person's original files elsewhere are never touched)."""
    current = {str((book.folder / pic["file"]).resolve()): pic for pic in book.pictures}
    out: list[dict] = []
    used = {pic["file"] for pic in book.pictures}
    n = 1
    for item in wanted:
        src = Path(str(item.get("path", "")))
        key = str(src.resolve()) if src.name else ""
        if key in current:
            out.append(current.pop(key))
            continue
        if not src.is_file():
            continue
        while f"pictures/{n}{src.suffix.lower()}" in used:
            n += 1
        name = f"pictures/{n}{src.suffix.lower()}"
        used.add(name)
        (book.folder / "pictures").mkdir(exist_ok=True)
        added.append(book.folder / name)
        shutil.copyfile(src, book.folder / name)
        out.append({"file": name, "sha256": _sha256(book.folder / name), "size": (book.folder / name).stat().st_size, "url": str(item.get("url", ""))})
    gone += [book.folder / pic["file"] for pic in current.values()]
    return out


def delete_book(book_id: str) -> str:
    """Move a book and its videos to data/deleted, so a slip can be undone.
    Returns the name to restore it by."""
    folder = paths.BOOKS / book_id
    if not (folder / "book.json").is_file():
        raise ValueError("That book is not in the library any more.")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    bin_dir = paths.DATA / "deleted" / f"{book_id}--{stamp}"
    bin_dir.mkdir(parents=True)
    shutil.move(str(folder), str(bin_dir / "book"))
    renders = paths.RENDERS / book_id
    if renders.exists():
        shutil.move(str(renders), str(bin_dir / "renders"))
    from . import posting

    safe_file.write_text(bin_dir / "posted.json", json.dumps(posting.take_out(book_id), indent=2))
    return bin_dir.name


def restore_book(name: str) -> str:
    """Undo delete_book. Returns the book's id."""
    if "/" in name or "\\" in name or ".." in name:
        raise ValueError("Not a deleted book.")
    bin_dir = paths.DATA / "deleted" / name
    if not (bin_dir / "book" / "book.json").is_file():
        raise ValueError("That deleted book cannot be found.")
    # The book knows its own id; the folder's name cannot tell a dash at the
    # end of an id from the ones before the date.
    book_id = json.loads((bin_dir / "book" / "book.json").read_text(encoding="utf-8"))["book_id"]
    if (paths.BOOKS / book_id).exists():
        raise ValueError("A book with the same name is in the library again, so this one cannot come back here.")
    shutil.move(str(bin_dir / "book"), str(paths.BOOKS / book_id))
    if (bin_dir / "renders").exists() and not (paths.RENDERS / book_id).exists():
        shutil.move(str(bin_dir / "renders"), str(paths.RENDERS / book_id))
    if (bin_dir / "posted.json").is_file():
        from . import posting

        posting.put_back(json.loads((bin_dir / "posted.json").read_text(encoding="utf-8")))
    shutil.rmtree(bin_dir, ignore_errors=True)
    return book_id


def load_book(book_id: str, check_cover: bool = True) -> Book:
    folder = paths.BOOKS / book_id
    if not (folder / "book.json").is_file():
        raise ValueError(f"There is no book called {book_id!r} in the library.")
    raw = json.loads((folder / "book.json").read_text(encoding="utf-8"))
    for name in EDITABLE:
        raw[name] = Sourced(**raw[name])
    if raw.get("translation"):
        raw["translation"] = Translation(**raw["translation"])
    raw["history"] = tuple(raw.get("history", ()))
    raw["pictures"] = tuple(raw.get("pictures", ()))
    book = Book(**raw)

    if check_cover:
        if not book.cover_path.exists():
            raise CoverChanged("The cover file is missing. Choose Replace cover to add it again.")
        if _sha256(book.cover_path) != book.cover_sha256:
            raise CoverChanged("The cover was changed outside Kitab Clipper. Choose Replace cover to add the right one.")
    return book
