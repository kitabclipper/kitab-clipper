"""JSON interface used by the desktop app.

    python -m kitab.api <command> [args]

Progress lines look like {"progress": "..."}. The last line is always
{"ok": true, "data": ...} or {"ok": false, "error": "..."}.
Commands that take structured input read one JSON object from stdin.
"""

from __future__ import annotations

import json
import sys
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from . import google, machine, made, paths, tasnif
from .book import (
    LANGUAGES,
    Book,
    CoverChanged,
    NeedsTranslation,
    Sourced,
    Translation,
    add_book,
    load_book,
    set_google_value,
    set_translation,
    update_book,
)
from .script import LENGTHS, build_script, length_tag, split_sentences


def _emit(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _spoken_text(book: Book, language: str) -> str:
    """The title, author and blurb a video of this book reads from."""
    try:
        own = book.in_own_language() if language == "native" else book
        return " ".join([own.narration_title().value, own.author.value, own.narration_blurb().value])
    except (NeedsTranslation, ValueError):
        return ""  # no approved words to read


def _book_json(book: Book) -> dict:
    data = asdict(book)
    data["history"] = list(book.history)
    data["cover_path"] = str(book.cover_path)
    data["link"] = book.link
    from .thumbs import thumb

    data["pictures"] = [{"path": str(pth), "thumb": str(thumb(pth))} for pth in book.picture_paths()]
    data["language_name"] = book.language_name
    data["warnings"] = book.warnings()
    edited = datetime.fromisoformat(book.edited_at).timestamp() if book.edited_at else 0
    renders = []
    for n in LENGTHS:
        for language, suffix in (("en", ""), ("native", f"-{book.language}")):
            if language == "native" and book.language == "en":
                continue
            tag = length_tag(n)
            p = paths.RENDERS / book.book_id / f"{tag}{suffix}" / f"{book.book_id}-{tag}{suffix}.mp4"
            if p.exists():
                renders.append({"length": n, "language": language, "path": str(p), "stale": p.stat().st_mtime < edited,
                                "old_price": made.old_price(p, book),
                                "resay": made.changed_words(p, _spoken_text(book, language))})
    from . import posting

    posted = posting.for_book(book.book_id)
    for r in renders:
        r["posted"] = sorted(e["site"] for e in posted
                             if e["length"] == r["length"] and e.get("language", "en") == r["language"])
    data["renders"] = renders
    return data


def cmd_list() -> list[dict]:
    books = []
    if paths.BOOKS.exists():
        for folder in sorted(paths.BOOKS.iterdir()):
            if (folder / "book.json").exists():
                try:
                    books.append(_book_json(load_book(folder.name)))
                except CoverChanged as e:
                    # Still editable: a new cover repairs it.
                    b = load_book(folder.name, check_cover=False)
                    books.append({"book_id": b.book_id, "error": str(e), "cover_changed": True,
                                  "title": asdict(b.title), "author": asdict(b.author)})
                except Exception as e:  # one bad record must not hide the rest
                    books.append({"book_id": folder.name, "error": str(e)})
    return books


def _author_rule(payload: dict) -> dict:
    """His books always name him "The Promised Messiah", even when typed."""
    from .authors import as_known

    if "author" in payload:
        payload = {**payload, "author": as_known(str(payload["author"]))}
    return payload


def cmd_add(payload: dict) -> dict:
    payload = _author_rule(payload)
    # A book picked in the store window carries what the store said. Fields
    # the person left as the store wrote them are labelled "from the store";
    # anything they changed counts as entered by hand.
    store = payload.get("store") or {}
    url = store.get("url", "")

    def field(name: str) -> Sourced:
        value = str(payload.get(name, "")).strip()
        original = str(store.get(name, "")).strip() if url else ""
        if original and value == original:
            return Sourced(value, "store", url)
        if original:
            return Sourced(value, "manual", "changed from the store's text")
        return Sourced(value)

    title = field("title")
    blurb = field("blurb")
    if payload.get("blurb_note"):
        # Read from a photo of the book, and checked by the person.
        blurb = Sourced(blurb.value, "manual", str(payload["blurb_note"]))
    note = _guide_note(payload)
    if note:
        title = Sourced(title.value, "manual", note)

    origin = None
    if url:
        origin = {"from": "store", "url": url}
        if store.get("isbn"):
            origin["isbn"] = store["isbn"]
    book = add_book(
        title=title,
        author=field("author"),
        pages=field("pages"),
        blurb=blurb,
        cover_source=Path(payload.get("cover", "")),
        language=payload.get("language", "en"),
        origin=origin,
        # The store's other pictures the person kept, in the store's order.
        pictures=[(Path(p["path"]), str(p.get("url", ""))) for p in payload.get("pictures") or []],
        price=str(payload.get("price", "")),
        was_price=str(payload.get("was_price", "")),
    )
    return _book_json(book)


def cmd_store_prepare(payload: dict) -> dict:
    from .store import prepare

    return prepare(payload)


def cmd_update(book_id: str, payload: dict) -> dict:
    payload = _author_rule(payload)
    cover = payload.pop("cover", None)
    pictures = payload.pop("pictures", None)
    blurb_note = payload.pop("blurb_note", None)
    note = _guide_note(payload)
    notes = {"title": note} if note else {}
    if blurb_note:
        notes["blurb"] = str(blurb_note)
    return _book_json(update_book(book_id, payload, Path(cover) if cover else None, notes, pictures))


def _recording_args(payload: dict):
    from .book import load_book

    book = load_book(payload["book_id"], check_cover=False)
    if payload.get("native"):
        book = book.in_own_language()
    length = int(payload["length"])
    if length not in LENGTHS:
        raise ValueError(f"length must be one of {LENGTHS}")
    outro = payload.get("outro", "on") == "on"
    note = google.load_settings().get("outro_text", "") if outro else ""
    return book, length, outro, note


def cmd_recording_status(payload: dict) -> dict:
    """The words to read for this book and length, and the state of any take."""
    from . import recording

    return recording.status(*_recording_args(payload))


def cmd_save_recording(payload: dict) -> dict:
    """Keep a take: recorded in the app (base64 audio) or chosen from a file."""
    import base64
    import tempfile

    from . import recording

    book, length, outro, note = _recording_args(payload)
    if payload.get("path"):
        source = Path(payload["path"])
        if not source.is_file():
            raise ValueError("That file could not be found.")
        return recording.save(book, length, source, outro, note)
    data = base64.b64decode(payload["audio"])
    if len(data) > 60 * 1024 * 1024:
        raise ValueError("That recording is too large.")
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / ("take." + str(payload.get("ext", "webm")).strip(".")[:5])
        source.write_bytes(data)
        return recording.save(book, length, source, outro, note)


def cmd_read_blurb(payload: dict) -> dict:
    """Text read from a picture, for the form only: the person checks it."""
    from . import ocr

    try:
        return ocr.read_text(Path(str(payload["path"])), str(payload.get("language", "en")))
    except ocr.OcrError as e:
        raise ValueError(str(e)) from None


def cmd_delete_book(book_id: str) -> dict:
    from .book import delete_book

    return {"restore": delete_book(book_id)}


def cmd_restore_book(name: str) -> dict:
    from .book import restore_book

    return _book_json(load_book(restore_book(name), check_cover=False))


def cmd_preview(book_id: str, length: int, language: str = "en") -> dict:
    """What would be spoken, estimated without running the voice."""
    book = load_book(book_id)
    if language == "native" and book.language != "en":
        book = book.in_own_language()
    try:
        script = build_script(book, length)
    except NeedsTranslation as e:
        return {"blocked": str(e)}
    return {
        "intro": list(script.intro),
        "kept": list(script.sentences),
        "all": split_sentences(book.narration_blurb().value),
    }


def cmd_lookup(book_id: str) -> list[dict]:
    book = load_book(book_id)
    # The store's ISBN finds the exact edition; title and author are the fallback.
    isbn = next((h.get("isbn") for h in book.history if h.get("isbn")), "")
    if isbn:
        found = google.lookup_isbn(isbn)
        if found:
            return found
    title = book.translation.title if book.translation and book.translation.title else book.title.value
    return google.lookup_book(title, book.author.value)


def cmd_use_google(payload: dict) -> dict:
    return _book_json(set_google_value(payload["book_id"], payload["field"], payload["value"], payload["volume_id"]))


def _store_translation(book, title: str, blurb: str, engine: str, note: str) -> dict:
    # One of the Promised Messiah's (as) books gets its approved English
    # title, whatever wording Google chose. Still reviewed before approval.
    approved = tasnif.match(book.title.value) or tasnif.match(title)
    if approved and title != approved.english:
        title = approved.english
        engine = f"{engine}, title from the {tasnif.SOURCE_NOTE}"
    t = Translation(title=title, blurb=blurb, from_lang=book.language, engine=engine, approved=False)
    return _book_json(set_translation(book.book_id, t, note))


def _book_to_translate(book_id: str):
    book = load_book(book_id)
    if book.language == "en":
        raise ValueError("This book is already in English.")
    return book


def cmd_translate(book_id: str) -> dict:
    book = _book_to_translate(book_id)
    glossary = google.load_settings().get("glossary", "")
    title, blurb = google.translate([book.title.value, book.blurb.value], book.language, glossary)
    return _store_translation(book, title, blurb, "google", "translated with Google")


def cmd_web_translate_text(book_id: str) -> dict:
    """What to put in Google Translate's website: title, a blank line, blurb."""
    book = _book_to_translate(book_id)
    text = google.web_source([book.title.value, book.blurb.value], google.load_settings().get("glossary", ""))
    if len(text) > google.WEB_LIMIT:
        raise ValueError(
            f"This blurb is {len(text):,} characters, and Google Translate's website takes {google.WEB_LIMIT:,} at a time. "
            "Use Translate with Google (it needs the Google Cloud key in Settings) for this book."
        )
    return {"book_id": book.book_id, "source": book.language, "text": text}


def cmd_use_web_translation(payload: dict) -> dict:
    """The English the person took from Google Translate's website."""
    book = _book_to_translate(str(payload["book_id"]))
    title, blurb = google.split_web_result(str(payload.get("text", "")), 2)
    title, title_ok = google.restore_signs(book.title.value, title)
    blurb, blurb_ok = google.restore_signs(book.blurb.value, blurb)
    out = _store_translation(book, title, blurb, "Google Translate website", "translated on Google Translate's website")
    if not (title_ok and blurb_ok):
        out["warning"] = (
            "Google's website changed some honorifics (like ﷺ or (as)), and they could not all be matched back. "
            "Check them against the original before approving."
        )
    return out


def cmd_title_check(payload: dict) -> dict:
    """The approved English title for this title, if the style guide has one."""
    return {"suggestion": tasnif.suggestion(str(payload.get("title", "")))}


def _guide_note(payload: dict) -> str | None:
    """Note for a title the person took from the style guide's suggestion.

    The form sends the title it replaced; the engine checks that the new
    title really is that book's approved one before saying so.
    """
    replaced = str(payload.get("guide_from", "")).strip()
    match = tasnif.match(replaced) if replaced else None
    if match and str(payload.get("title", "")).strip() == match.english:
        return f"approved English title for “{replaced}” ({tasnif.SOURCE_NOTE})"
    return None


def cmd_save_translation(payload: dict) -> dict:
    """The person's reviewed version of the translation, optionally approved."""
    book = load_book(payload["book_id"])
    if not book.translation:
        raise ValueError("Translate the book first.")
    title, blurb = payload["title"].strip(), payload["blurb"].strip()
    if not blurb:
        raise ValueError("The English blurb cannot be empty.")
    edited = title != book.translation.title or blurb != book.translation.blurb
    t = Translation(
        title=title,
        blurb=blurb,
        from_lang=book.language,
        engine=book.translation.engine if not edited else f"{book.translation.engine}, corrected by hand",
        approved=bool(payload.get("approved")),
    )
    note = "translation approved" if t.approved else "translation saved"
    return _book_json(set_translation(book.book_id, t, note))


def cmd_settings_get() -> dict:
    return {**google.public_settings(), "languages": LANGUAGES}


def cmd_post_texts(payload: dict) -> dict:
    """The caption, title and description for posting this book's video."""
    from . import posting

    book = load_book(str(payload["book_id"]), check_cover=False)
    if payload.get("native") and book.language != "en":
        book = book.in_own_language()
    settings = google.load_settings()
    return posting.texts(book, settings.get("post_template", ""), settings.get("post_tags", ""))


def cmd_mark_posted(payload: dict) -> list[dict]:
    from . import posting

    return posting.mark(str(payload["book_id"]), int(payload["length"]), str(payload["site"]), bool(payload["posted"]),
                        "native" if payload.get("native") else "en")


def cmd_settings_set(payload: dict) -> dict:
    changes = {}
    if "google_api_key" in payload:
        changes["google_api_key"] = payload["google_api_key"].strip()
    if "glossary" in payload:
        changes["glossary"] = payload["glossary"]
    if "outro_text" in payload:
        changes["outro_text"] = str(payload["outro_text"]).strip()[:200]
    if "outro_spoken" in payload:
        changes["outro_spoken"] = bool(payload["outro_spoken"])
    if "advanced" in payload:
        changes["advanced"] = bool(payload["advanced"])
    if "check_updates" in payload:
        changes["check_updates"] = bool(payload["check_updates"])
    if "deepgram_api_key" in payload:
        changes["deepgram_api_key"] = str(payload["deepgram_api_key"]).strip()
    if "elevenlabs_api_key" in payload:
        changes["elevenlabs_api_key"] = str(payload["elevenlabs_api_key"]).strip()
    if "openai_api_key" in payload:
        changes["openai_api_key"] = str(payload["openai_api_key"]).strip()
    if "imagegen_monthly_limit" in payload:
        try:
            changes["imagegen_monthly_limit"] = round(min(100.0, max(0.0, float(payload["imagegen_monthly_limit"]))), 2)
        except (TypeError, ValueError):
            raise ValueError("The AI picture monthly limit must be a number of US dollars, like 1.") from None
    if "bookcase_style" in payload:
        changes["bookcase_style"] = "ai" if payload["bookcase_style"] == "ai" else "drawn"
    if "deepgram_monthly_limit" in payload:
        try:
            changes["deepgram_monthly_limit"] = round(min(1000.0, max(0.0, float(payload["deepgram_monthly_limit"]))), 2)
        except (TypeError, ValueError):
            raise ValueError("The Deepgram monthly limit must be a number of US dollars, like 5.") from None
    if "elevenlabs_monthly_limit" in payload:
        try:
            changes["elevenlabs_monthly_limit"] = round(min(1000.0, max(0.0, float(payload["elevenlabs_monthly_limit"]))), 2)
        except (TypeError, ValueError):
            raise ValueError("The ElevenLabs monthly limit must be a number of US dollars, like 5.") from None
    if "deepgram_pace" in payload:
        from . import deepgram_voice

        if payload["deepgram_pace"] not in deepgram_voice.PACES:
            raise ValueError("Choose a Deepgram pace: natural, faster or fastest.")
        changes["deepgram_pace"] = payload["deepgram_pace"]
    if "say_as" in payload:
        from . import say_as

        changes["say_as"] = say_as.parse(payload["say_as"])
    if "post_template" in payload:
        changes["post_template"] = str(payload["post_template"]).strip()[:1500]
    if "post_tags" in payload:
        changes["post_tags"] = " ".join(str(payload["post_tags"]).split())[:300]
    google.save_settings(changes)
    return cmd_settings_get()


def _shorten(sentence: str, most: int) -> str:
    """A long sentence cut to about `most` words, at a comma if there is one
    past the middle, so a sample stays a few seconds long to make."""
    words = sentence.split()[:most]
    for k in range(len(words) - 1, most // 2, -1):
        if words[k].endswith((",", ";", ":")):
            return " ".join(words[: k + 1]).rstrip(",;:") + "."
    # Never end on a small joining word ("to establish the.").
    small = {"a", "an", "the", "of", "to", "in", "on", "at", "by", "for", "with", "and", "or", "but",
             "that", "which", "who", "is", "are", "was", "were", "be", "its", "their", "his", "her", "from", "as"}
    while len(words) > most // 2 and words[-1].lower().strip(",;:") in small:
        words.pop()
    # A verb left hanging reads oddly too, so prefer ending after a name or noun.
    while len(words) > most // 2 and words[-2].lower() in {"to"}:
        words = words[:-2]
    return " ".join(words).rstrip(",;:") + "."


def cmd_voice_samples(payload: dict) -> dict:
    """Short samples of the voices reading the open book, for choosing by ear.

    Without "voice": lists every voice with the sample already made, or null,
    so nothing is recorded until asked. With "voice": makes that one sample
    (a few seconds; kept for next time) and returns it.
    """
    import hashlib

    lines = []
    language = "en"
    if payload.get("book_id"):
        book = load_book(str(payload["book_id"]), check_cover=False)
        if payload.get("native") and book.language != "en":
            book = book.in_own_language()
            language = book.language
        if book.language == "en" or book.native or book.translation:
            # About 10 seconds of reading: enough to judge, quick to make.
            for line in split_sentences(book.narration_blurb().value):
                if len(line.split()) < 5:
                    continue  # a heading like "ISLAM & HUMAN RIGHTS" is too short to judge a voice by
                if lines and len(" ".join(lines + [line]).split()) > 28:
                    break
                lines.append(line)
            if lines and len(lines[0].split()) > 28:
                lines = [_shorten(lines[0], 26)]
    if not lines:
        if language != "en":
            raise ValueError("This book has no text in its own language to read yet.")
        lines = ["Every book carries a voice of its own.", "This one asks a question that has stayed with readers for a century."]
    from . import say_as

    pace = google.load_settings().get("deepgram_pace", "")
    key = hashlib.sha1((" | ".join(lines) + say_as.signature() + pace).encode("utf-8")).hexdigest()[:12]
    out_dir = paths.DATA / "voice-samples" / key

    def wav_for(spec: str) -> Path:
        return out_dir / (spec.replace(":", "-").replace("+", "_") + ".wav")

    text = " ".join(lines)
    if payload.get("voice"):
        spec = str(payload["voice"])
        known = {v["id"] for v in cmd_voices(language)}
        if spec not in known:
            raise ValueError(f"There is no voice named {spec!r}.")
        wav = wav_for(spec)
        if not wav.exists():
            make_voice(spec, language).speak(lines, wav)
        return {"text": text, "id": spec, "path": str(wav)}
    return {"text": text, "samples": {v["id"]: (str(wav_for(v["id"])) if wav_for(v["id"]).exists() else None)
                                       for v in cmd_voices(language)}}


def make_voice(spec: str, language: str = "en"):
    """A built-in Kokoro voice or blend, or a plug-in ("plugin:<name>"),
    speaking `language` (the video's language)."""
    from . import deepgram_voice, elevenlabs_voice, plugin_voice
    from .voice import KokoroVoice, kokoro_lang

    if spec.startswith(plugin_voice.PREFIX):
        return plugin_voice.PluginVoice(spec)
    if spec.startswith(deepgram_voice.PREFIX):
        settings = google.load_settings()
        return deepgram_voice.DeepgramVoice(spec, settings.get("deepgram_api_key", ""), limit=deepgram_voice.monthly_limit(settings),
                                            language=language, pace=deepgram_voice.pace_factor(settings))
    if spec.startswith(elevenlabs_voice.PREFIX):
        settings = google.load_settings()
        return elevenlabs_voice.ElevenLabsVoice(spec, settings.get("elevenlabs_api_key", ""),
                                                limit=elevenlabs_voice.monthly_limit(settings))
    return KokoroVoice(spec, lang=kokoro_lang(language))


def cmd_voices(language: str = "en") -> list[dict]:
    from .voice import MALE_CANDIDATES, NATIVE_VOICES, voice_label, voice_names

    if language != "en":
        # A video in the book's own language: only voices that speak it.
        from . import plugin_voice

        own = NATIVE_VOICES.get(language, ("", {}))[1]
        from . import deepgram_voice

        online = deepgram_voice.voices(language) if google.load_settings().get("deepgram_api_key") else []
        return plugin_voice.available() + online + [{"id": v, "label": label, "group": "native"} for v, label in own.items()]

    # English voices only for now; the "santa" voices are a seasonal novelty.
    plain = [v for v in voice_names() if v[:2] in ("af", "am", "bf", "bm") and "santa" not in v]
    blends = [v for v in MALE_CANDIDATES if "+" in v]
    from . import plugin_voice

    built_in = [{"id": v, "label": voice_label(v), "group": "blend" if "+" in v else v[:2]} for v in blends + plain]
    # The online voices appear once their key is saved in Settings.
    from . import deepgram_voice, elevenlabs_voice

    settings = google.load_settings()
    online = elevenlabs_voice.voices() if settings.get("elevenlabs_api_key") else []
    online += deepgram_voice.voices() if settings.get("deepgram_api_key") else []
    return plugin_voice.available() + built_in + online


def online_note(voice) -> list[str]:
    """What the online voices read for this video, and roughly what it cost."""
    from . import deepgram_voice, elevenlabs_voice
    from .mixed_voice import MixedVoice

    parts = [voice.main, voice._urdu] if isinstance(voice, MixedVoice) else [voice]
    notes = []
    for company, kind in (("ElevenLabs", elevenlabs_voice.ElevenLabsVoice), ("Deepgram", deepgram_voice.DeepgramVoice)):
        online = [v for v in parts if isinstance(v, kind)]
        if not online:
            continue
        sent = sum(v.characters for v in online)
        cost = sum(v.characters / 1000 * v.price for v in online)
        notes.append(f"Read online by {company}: {sent:,} characters, about ${cost:.2f}." if sent
                     else f"Read by {company} earlier and reused, so nothing was charged this time.")
    return notes


def _table_options(raw: str) -> dict:
    """The On a table choices sent by the app as JSON; anything unreadable means the defaults."""
    try:
        value = json.loads(raw or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _add_poem(video: Path, options: dict) -> list[str]:
    """The poem under the voice, when switched on. The video is finished
    without it, so a problem here never loses the video."""
    from . import poem

    if not options.get("poem"):
        return []
    _emit({"progress": "Adding the poem"})
    try:
        level = options.get("poem_level", poem.DEFAULT_LEVEL)
        start = poem.add_to_video(video, level if level in poem.LEVELS else poem.DEFAULT_LEVEL)
    except (ValueError, RuntimeError, OSError) as e:
        return [f"The poem was left out of this video: {e}"]
    return [f"The poem starts at {int(start // 60)}:{int(start % 60):02d} of its recording in this video."]


def cmd_render_again(payload: dict) -> dict:
    """The same video made again with the choices it was made with."""
    book = load_book(str(payload["book_id"]))
    native = payload.get("language") == "native"
    tag = length_tag(int(payload["length"])) + (f"-{book.language}" if native else "")
    note = made.load(paths.RENDERS / book.book_id / tag / f"{book.book_id}-{tag}.mp4")
    c = {**(payload.get("fallback") or {}), **((note or {}).get("choices") or {})}
    if not c.get("voice"):
        raise ValueError("How this video was made is not known. Choose a voice and make it from the book's page.")
    return cmd_render(book.book_id, int(payload["length"]), c["voice"], c.get("layout", "cover"), c.get("motion", "gentle"),
                      c.get("outro", "on"), "native" if native else "en", c.get("opening", "off"), json.dumps(c.get("table") or {}))


def cmd_poem(payload: dict) -> dict:
    from . import poem

    if payload.get("remove"):
        return poem.remove()
    return poem.save(Path(str(payload["path"]))) if payload.get("path") else poem.status()


def cmd_claude_skill(payload: dict) -> dict:
    """Whether Claude on this computer has the Kitab Clipper skill; adds or removes it."""
    import shutil

    source, target = paths.ROOT / "skill" / "kitab-clipper", Path.home() / ".claude" / "skills" / "kitab-clipper"
    if payload.get("add"):
        target.mkdir(parents=True, exist_ok=True)
        for name in ("SKILL.md", "kc.ps1"):
            shutil.copyfile(source / name, target / name)
    elif payload.get("remove"):
        for name in ("SKILL.md", "kc.ps1"):
            (target / name).unlink(missing_ok=True)
        if target.is_dir() and not any(target.iterdir()):
            target.rmdir()
    here = target / "SKILL.md"
    return {"added": here.is_file(),
            "current": here.is_file() and all((target / n).is_file() and (target / n).read_bytes() == (source / n).read_bytes()
                                              for n in ("SKILL.md", "kc.ps1")),
            "folder": str(target)}


def cmd_library_videos(payload: dict) -> dict:
    from . import library_video

    if payload.get("files"):
        _emit({"progress": "Adding library videos"})
        return library_video.add([Path(str(f)) for f in payload["files"]])
    if payload.get("remove"):
        return library_video.remove(str(payload["remove"]))
    return {"videos": library_video.own()}


def cmd_estimate(payload: dict) -> dict:
    """About how long a video will take to make on this computer."""
    from .script import WORDS_PER_SECOND

    voice = str(payload.get("voice", ""))
    kind = "none" if voice == "recording" else "deepgram" if voice.startswith(("deepgram:", "elevenlabs:")) else "voice"
    layout, background = str(payload.get("layout", "cover")), str(payload.get("background", "blur"))
    if payload.get("books"):
        video = int(payload["books"]) * int(payload.get("per_book", 30)) + 12
    else:
        length = int(payload["length"])
        script = build_script(load_book(str(payload["book_id"]), check_cover=False) if payload.get("language") != "native"
                              else load_book(str(payload["book_id"]), check_cover=False).in_own_language(), length)
        words = len(" ".join([*script.intro, *script.sentences]).split())
        video = min(length, words / WORDS_PER_SECOND + 8)
    return {**machine.estimate(video, layout, background, kind), "video": round(video)}


def cmd_render(book_id: str, length: int, voice_name: str, layout: str = "cover", motion: str = "gentle", outro: str = "on",
               language: str = "en", opening: str = "off", table: str = "{}") -> dict:
    from .pipeline import make_video

    machine.stay_responsive()
    settings = google.load_settings()
    outro_opts = None
    if outro == "on":
        outro_opts = {"note": settings.get("outro_text", ""), "speak_note": bool(settings.get("outro_spoken"))}
    own = voice_name == "recording"
    if not own:
        _emit({"progress": "Loading the voice"})
    native = language == "native"
    video_language = load_book(book_id, check_cover=False).language if native else "en"
    voice = None if own else make_voice(voice_name, video_language)
    if voice is not None and video_language == "en" and _table_options(table).get("urdu_words"):
        from .mixed_voice import MixedVoice

        voice = MixedVoice(voice)
    result = make_video(book_id, length, voice, on_progress=lambda s: _emit({"progress": s}),
                        layout=layout, motion=motion, outro=outro_opts, recording=own, native=native,
                        opening=(settings.get("bookcase_style", "drawn") if opening == "on" else None),
                        shelves_style=settings.get("bookcase_style", "drawn"),
                        table_options=_table_options(table))
    result.warnings += online_note(voice)
    choices = {"length": length, "voice": voice_name, "layout": layout, "motion": motion, "outro": outro,
               "language": language, "opening": opening, "table": _table_options(table)}
    made.save(result.video, result.script.text, choices)
    result.warnings += _add_poem(result.video, choices["table"])
    return {
        "video": str(result.video),
        "seconds": round(result.seconds, 1),
        "script": result.script.text,
        "warnings": result.warnings,
        "layout": layout,
        "pictures": [p.to_json() for p in result.pictures],
    }


def cmd_pictures() -> dict:
    from . import clip, stock

    pics = stock.library(include_held_back=True)
    return {
        "pictures": [p.to_json() for p in pics],
        "own": sum(p.origin == "own" for p in pics),
        "pack": sum(p.origin == "pack" for p in pics),
        "held_back": sum(p.held_back for p in pics),
        "matching": "meaning" if clip.available() else "tags",
    }


def cmd_add_pictures(payload: dict) -> dict:
    from . import stock

    files = [Path(f) for f in payload.get("files", [])]
    if files:
        _emit({"progress": f"Adding {len(files)} picture{'s' if len(files) != 1 else ''}"})
    added, problems = stock.add_own(files)
    return {**cmd_pictures(), "added": len(added), "problems": problems}


def cmd_hold_back_picture(payload: dict) -> dict:
    from . import stock

    stock.set_held_back(str(payload["id"]), bool(payload.get("held_back", True)))
    return cmd_pictures()


def cmd_remove_picture(picture_id: str) -> dict:
    from . import stock

    stock.remove_own(picture_id)
    return cmd_pictures()


def cmd_retag_picture(payload: dict) -> dict:
    from . import stock

    stock.set_tags(payload["id"], payload.get("tags", []))
    return cmd_pictures()


def _handle(url: str) -> str:
    """"https://amibookstore.us/products/a-book?x=1" -> "a-book"."""
    import urllib.parse

    path = urllib.parse.urlsplit(url or "").path
    return path.rsplit("/products/", 1)[1].strip("/") if "/products/" in path else ""


PRICE_CHECK_HOURS = 12


def cmd_price_check_due() -> dict:
    """The store books to check, and whether a check is due (one every
    PRICE_CHECK_HOURS, run when the app opens)."""
    from datetime import timezone

    handles = []
    for f in paths.BOOKS.glob("*/book.json"):
        try:
            b = load_book(f.parent.name, check_cover=False)
        except Exception:
            continue
        h = _handle(b.link)
        if h:
            handles.append(h)
    last = google.load_settings().get("price_checked_at", "")
    due = True
    if last:
        try:
            age = datetime.now(timezone.utc) - datetime.fromisoformat(last)
            due = age.total_seconds() > PRICE_CHECK_HOURS * 3600
        except ValueError:
            pass
    return {"due": due and bool(handles), "handles": sorted(set(handles)), "last": last}


def cmd_store_prices(payload: dict) -> dict:
    """Prices the store shows now ({"products": [{"handle", "price", "was"}]}),
    saved to the books that came from those pages. Only prices change."""
    from datetime import timezone

    from .book import set_store_prices

    if payload.get("error"):
        raise ValueError(str(payload["error"]))
    found = {str(p.get("handle", "")): p for p in payload.get("products") or []}
    changed, on_sale, missing = [], [], []
    for f in sorted(paths.BOOKS.glob("*/book.json")):
        try:
            b = load_book(f.parent.name, check_cover=False)
        except Exception:
            continue
        h = _handle(b.link)
        if not h:
            continue
        p = found.get(h)
        if not p:
            missing.append(b.title.value)
            continue
        try:
            new, did = set_store_prices(b.book_id, str(p.get("price", "")), str(p.get("was", "")))
        except ValueError:
            continue
        if did:
            changed.append({"book_id": b.book_id, "title": b.title.value, "old": b.price, "old_was": b.was_price,
                            "price": new.price, "was": new.was_price})
        if new.was_price:
            on_sale.append({"book_id": b.book_id, "title": b.title.value, "price": new.price, "was": new.was_price})
    google.save_settings({"price_checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    return {"checked": len(found), "changed": changed, "on_sale": on_sale, "missing": missing}


def cmd_render_list(payload: dict) -> dict:
    """One video about several books: {"books": [ids in order], "title",
    "voice", "per_book", "layout", "motion", "table"}."""
    from . import lists

    voice_name = str(payload.get("voice", ""))
    if voice_name == "recording":
        raise ValueError("Book lists are read by a voice; your own recording is for one book at a time.")
    lists.check([str(b) for b in payload.get("books") or []], int(payload.get("per_book", 20)))
    machine.stay_responsive()
    _emit({"progress": "Loading the voice"})
    voice = make_voice(voice_name, "en")
    if (payload.get("table") or {}).get("urdu_words"):
        from .mixed_voice import MixedVoice

        voice = MixedVoice(voice)
    result = lists.make_list_video([str(b) for b in payload["books"]], str(payload.get("title", "")), voice,
                                   int(payload.get("per_book", 20)), str(payload.get("layout", "cover")),
                                   str(payload.get("motion", "gentle")), _table_options(json.dumps(payload.get("table") or {})),
                                   on_progress=lambda s: _emit({"progress": s}))
    poem_note = _add_poem(result.video, payload.get("table") or {})
    return {"video": str(result.video), "seconds": round(result.seconds, 1), "warnings": result.warnings + online_note(voice) + poem_note,
            "texts": result.texts}


def cmd_author_from_pictures(payload: dict) -> dict:
    from . import authors

    name = authors.from_pictures([Path(str(x)) for x in payload.get("paths") or []])
    return {"author": name, "note": "Author read from the cover. Check the spelling." if name else ""}


def main(argv: list[str]) -> int:
    def stdin_json() -> dict:
        return json.loads(sys.stdin.read() or "{}")

    try:
        cmd, *args = argv
        if cmd == "list":
            data = cmd_list()
        elif cmd == "add":
            data = cmd_add(stdin_json())
        elif cmd == "render-list":
            data = cmd_render_list(stdin_json())
        elif cmd == "price-check-due":
            data = cmd_price_check_due()
        elif cmd == "store-prices":
            data = cmd_store_prices(stdin_json())
        elif cmd == "author-from-pictures":
            data = cmd_author_from_pictures(stdin_json())
        elif cmd == "store-prepare":
            data = cmd_store_prepare(stdin_json())
        elif cmd == "title-check":
            data = cmd_title_check(stdin_json())
        elif cmd == "update":
            data = cmd_update(args[0], stdin_json())
        elif cmd == "preview":
            data = cmd_preview(args[0], int(args[1]), *args[2:3])
        elif cmd == "lookup":
            data = cmd_lookup(args[0])
        elif cmd == "use-google":
            data = cmd_use_google(stdin_json())
        elif cmd == "translate":
            data = cmd_translate(args[0])
        elif cmd == "web-translate-text":
            data = cmd_web_translate_text(args[0])
        elif cmd == "use-web-translation":
            data = cmd_use_web_translation(stdin_json())
        elif cmd == "save-translation":
            data = cmd_save_translation(stdin_json())
        elif cmd == "bookcase-make":
            from . import imagegen
            settings = google.load_settings()
            data = imagegen.make(int(stdin_json().get("count", 1)), settings.get("openai_api_key", ""),
                                 imagegen.monthly_limit(settings), on_progress=lambda s: _emit({"progress": s}))
        elif cmd == "bookcase-remove":
            from . import imagegen
            data = {"pictures": imagegen.remove(str(stdin_json().get("name", "")))}
        elif cmd == "update-check":
            from . import updater
            data = updater.check(args[0])
        elif cmd == "update-download":
            from . import updater
            data = updater.download(args[0], on_progress=lambda s: _emit({"progress": s}))
        elif cmd == "settings":
            data = cmd_settings_get()
        elif cmd == "save-settings":
            data = cmd_settings_set(stdin_json())
        elif cmd == "recording-status":
            data = cmd_recording_status(stdin_json())
        elif cmd == "save-recording":
            data = cmd_save_recording(stdin_json())
        elif cmd == "read-blurb":
            data = cmd_read_blurb(stdin_json())
        elif cmd == "delete-book":
            data = cmd_delete_book(args[0])
        elif cmd == "restore-book":
            data = cmd_restore_book(args[0])
        elif cmd == "voices":
            data = cmd_voices(*args[:1])
        elif cmd == "post-texts":
            data = cmd_post_texts(stdin_json())
        elif cmd == "whatsapp-copy":
            from . import posting
            target = Path(str(stdin_json()["video"])).resolve()
            if not target.is_relative_to(paths.RENDERS.resolve()) or target.suffix != ".mp4":
                raise ValueError("Only videos made by Kitab Clipper can be posted.")
            data = {"video": str(posting.whatsapp_copy(target))}
        elif cmd == "mark-posted":
            data = cmd_mark_posted(stdin_json())
        elif cmd == "render-again":
            data = cmd_render_again(stdin_json())
        elif cmd == "estimate":
            data = cmd_estimate(stdin_json())
        elif cmd == "poem":
            data = cmd_poem(stdin_json())
        elif cmd == "claude-skill":
            data = cmd_claude_skill(stdin_json())
        elif cmd == "library-videos":
            data = cmd_library_videos(stdin_json())
        elif cmd == "voice-samples":
            data = cmd_voice_samples(stdin_json())
        elif cmd == "render":
            data = cmd_render(args[0], int(args[1]), args[2], *args[3:9])
        elif cmd == "pictures":
            data = cmd_pictures()
        elif cmd == "add-pictures":
            data = cmd_add_pictures(stdin_json())
        elif cmd == "hold-back-picture":
            data = cmd_hold_back_picture(stdin_json())
        elif cmd == "remove-picture":
            data = cmd_remove_picture(args[0])
        elif cmd == "retag-picture":
            data = cmd_retag_picture(stdin_json())
        else:
            raise ValueError(f"unknown command {cmd!r}")
    except Exception as e:
        _emit({"ok": False, "error": str(e)})
        return 1
    _emit({"ok": True, "data": data})
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdin.reconfigure(encoding="utf-8")
    raise SystemExit(main(sys.argv[1:]))
