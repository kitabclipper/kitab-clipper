"""Book record in, finished MP4 out."""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import machine, paths, working
from .book import Book, load_book
from .captions import build_events, check_matches_script, write_ass
from .cover_photo import flat_cover
from .render import prepare_stock_frame, probe_duration, render_stock_video
from .scenes import LAYOUTS, plan
from .script import TAIL_SECONDS, WORDS_PER_SECOND, Script, build_script, length_tag, length_words
from .voice import Narration, Voice


class DoesNotFit(Exception):
    """Even the title line and first sentence run past the chosen length."""


class QualityCheckFailed(Exception):
    """The finished video did not pass the post-render checks."""


@dataclass
class Result:
    video: Path
    script: Script
    seconds: float
    warnings: list[str] = field(default_factory=list)
    pictures: list = field(default_factory=list)


# Speeding the voice up changes delivery, never the words. Up to 9% faster
# still sounds natural; the recording is sped up with the pitch kept.
MAX_SAVING = 0.09


def _fit(book: Book, length_seconds: int, voice: Voice, wav: Path, reserve: float = 0.0) -> tuple[Script, Narration, float]:
    """Longest sentence prefix that fits, preferring normal speed.

    Starts from a slightly optimistic word budget and records it once. A
    small overshoot is fixed by playing the recording slightly faster; a big
    one drops the last sentence (the voice reuses the sentences it already
    recorded, so that retry is quick). `reserve` is time kept for the outro.
    """
    from .voice import quicken

    target = length_seconds - TAIL_SECONDS - reserve
    script = build_script(book, length_seconds, WORDS_PER_SECOND / (1 - MAX_SAVING), reserve=reserve)
    while True:
        if not script.sentences:
            raise DoesNotFit(f"The first sentence of the blurb does not fit in {length_words(length_seconds)}. Try a longer video.")
        narration = voice.speak(script.spoken, wav)
        if narration.duration <= target:
            return script, narration, 1.0
        if narration.duration <= target / (1 - MAX_SAVING):
            factor = narration.duration / (target - 0.05)
            return script, quicken(narration, factor), factor
        script = Script(script.intro, script.sentences[:-1], script.dropped + 1)


def _join_audio(narration: Path, outro: Path | None, outro_at: float, out: Path) -> Path:
    """The narration, then the outro's line starting at `outro_at` seconds."""
    import numpy as np
    import soundfile as sf

    voice, rate = sf.read(narration, dtype="float32")
    if outro is None:
        return narration
    tail, rate2 = sf.read(outro, dtype="float32")
    if rate2 != rate:
        raise ValueError("The outro was recorded at a different sample rate.")
    at = max(len(voice), int(outro_at * rate))
    mix = np.zeros(at + len(tail), dtype="float32")
    mix[: len(voice)] = voice
    mix[at:] = tail
    sf.write(out, mix, rate)
    return out


def make_video(book_id: str, length_seconds: int, voice: Voice, *args, work_dir: Path | None = None, **choices) -> Result:
    """Makes the video (see _make for the choices) and leaves it in the
    book's own folder, or in `work_dir` with its working files when given (a
    book list keeps its clips apart from the book's own videos)."""
    if work_dir is not None:
        return _make(book_id, length_seconds, voice, *args, work=work_dir, one_of_many=True, **choices)
    with working.folder() as work:
        result = _make(book_id, length_seconds, voice, *args, work=work, **choices)
        done = paths.RENDERS / book_id / result.video.stem.removeprefix(f"{book_id}-")
        if (work / "credits.txt").exists():
            working.keep(work / "credits.txt", done)
        result.video = working.keep(result.video, done)
    return result


def _make(
    book_id: str,
    length_seconds: int,
    voice: Voice,
    on_progress: Callable[[str], None] = lambda stage: None,
    layout: str = "cover",
    motion: str = "gentle",
    outro: dict | None = None,  # {"note": text for every outro, "speak_note": bool}; None for no outro
    recording: bool = False,  # narrate with the person's own recording instead of `voice`
    native: bool = False,  # in the book's own language, from its own text (no translation)
    opening: str | None = None,  # the bookcase opening: None (off), "drawn" or "ai" (an AI bookcase picture)
    shelves_style: str = "drawn",  # the library behind On a table: "drawn" or "ai"
    table_options: dict | None = None,  # On a table: {"thickness", "low", "light"} (see tabletop.Options)
    *,
    work: Path,  # where to make it
    one_of_many: bool = False,  # a book list's clip: the next one needs the loaded models too
) -> Result:
    from . import outro as outro_mod
    from .render import MOTION

    if layout not in LAYOUTS:
        raise ValueError(f"layout must be one of {LAYOUTS}")
    if motion not in MOTION:
        raise ValueError(f"motion must be one of {tuple(MOTION)}")
    # load_book refuses a cover whose fingerprint changed since it was added.
    book = load_book(book_id)
    if native:
        book = book.in_own_language()
    else:
        from .authors import for_voice

        book = for_voice(book, voice)
    suffix = f"-{book.language}" if native else ""
    note = (outro or {}).get("note", "").strip()
    if outro is not None and not book.link and not note and not book.price:
        outro = None  # nothing to show: no store link and no outro text

    # The outro is recorded first, so its seconds can be kept out of the
    # blurb's budget and the video stays the chosen length.
    outro_audio, outro_len = None, 0.0
    if recording:
        from . import recording as rec

        # Your own voice reads the blurb only; the outro is shown, not read.
        outro_len = outro_mod.MIN_SECONDS if outro is not None else 0.0
    elif outro is not None:
        on_progress("Recording the outro")
        lines = outro_mod.spoken_lines(book.link, note, bool(outro.get("speak_note")), book.price, book.was_price)
        if lines:
            outro_audio = voice.speak(lines, work / "outro.wav")
        spoken = outro_audio.duration if outro_audio else 0.0
        outro_len = max(outro_mod.MIN_SECONDS, spoken + outro_mod.PAD_AFTER)

    voice_started = time.monotonic()
    on_progress("Recording the narration")
    # The book's words come first. If even the blurb's first sentence cannot
    # fit beside the outro, the outro goes quiet (shown, not read out), and
    # as a last resort is left off. The voice keeps the sentences it already
    # recorded, so each step back costs little.
    outro_warning = ""
    if recording:
        on_progress("Using your recording")
        script, narration, speed = rec.narration(book, length_seconds, outro is not None, note, work / "narration.wav")
    while not recording:
        reserve = outro_mod.GAP_BEFORE + outro_len - TAIL_SECONDS if outro is not None else 0.0
        try:
            script, narration, speed = _fit(book, length_seconds, voice, work / "narration.wav", reserve)
            break
        except DoesNotFit:
            if outro is None:
                raise
            if outro_audio is not None:
                outro_audio, outro_len = None, outro_mod.MIN_SECONDS
                outro_warning = "The outro was shown but not read out, to leave room for the blurb's first sentence."
            else:
                outro = None
                outro_warning = "The outro was left off: the blurb's first sentence needs the whole video. A longer video would fit both."

    voice_took = time.monotonic() - voice_started
    on_progress("Timing the captions")
    check_matches_script(book, script.spoken, narration)
    events = build_events(book, narration)

    if outro is None:
        video_len = min(narration.duration + TAIL_SECONDS, float(length_seconds))
        main_len, sound = video_len, narration.wav
    else:
        main_len = narration.duration + outro_mod.GAP_BEFORE
        video_len = min(main_len + outro_len, float(length_seconds))
        events += outro_mod.events(main_len, video_len, book.link, note, book.price, book.was_price)
        sound = _join_audio(narration.wav, outro_audio.wav if outro_audio else None, main_len + 0.15, work / "soundtrack.wav")
    ass = write_ass(events, work / "captions.ass")

    out_file = work / f"{book_id}-{length_tag(length_seconds)}{suffix}.mp4"
    pictures = []
    segments = plan(narration.words, len(script.intro), main_len, layout)
    if outro is not None:
        from .scenes import Segment

        segments.append(Segment("outro", main_len, video_len, ""))
    stock_segments = [s for s in segments if s.kind == "stock"]
    frames, whole = [None] * len(segments), [False] * len(segments)
    if stock_segments:
        from . import stock

        on_progress("Choosing pictures")
        # The book's own pictures (back cover, inside pages) come first, in the
        # store's order, checked byte for byte; stock fills the rest.
        # In Behind the cover the first scene carries the title, which always
        # shows the front cover, so the book's pictures start one scene later.
        first = 1 if layout == "behind" else 0
        own_at = list(range(first, len(stock_segments)))
        # "Front and back only" keeps the store's other pictures (inside
        # pages and the like) out: just the back cover, then stock.
        only_covers = (table_options or {}).get("book_pictures") == "covers"
        own = book.picture_paths(verify=True)[: 1 if only_covers else len(own_at)][: len(own_at)]
        own_at = set(own_at[: len(own)])
        rest = [seg for k, seg in enumerate(stock_segments) if k not in own_at]
        shelves_only = (table_options or {}).get("stock") == "library"
        filmed = []
        if rest and shelves_only:
            from . import library_video

            look = library_video.BEHIND if layout == "behind" else library_video.FULL
            seed = int(hashlib.sha256(book_id.encode()).hexdigest()[:6], 16)
            on_progress("Filming the library")
            for k, seg in enumerate(rest):
                shot = library_video.make(seg.length + 0.6, work / f"scene-library-{k:02d}.mp4", seed + k, look, one_shot=True)
                if shot is None:
                    raise ValueError("There are no library videos or library photos to use. Add a library video under Pictures.")
                filmed.append(shot)
        elif rest:
            context = f"{book.narration_title().value}. {' '.join(script.sentences)}"
            pictures = stock.pick([s.text for s in rest], context, seed=f"{book_id}-{length_seconds}")
            if not pictures:
                raise ValueError("There are no stock pictures yet. Add some under Pictures, or choose Cover only.")
        own = [flat_cover(pic, work / f"own-{k}.jpg") for k, pic in enumerate(own)]
        frames, whole, n = [], [], 0
        own_iter, stock_iter, filmed_iter = iter(own), iter(pictures), iter(filmed)
        for seg in segments:
            if seg.kind != "stock":
                frames.append(None)
                whole.append(False)
                continue
            if n in own_at:
                frames.append(next(own_iter))
                whole.append(True)
            elif filmed:
                frames.append(next(filmed_iter))
                whole.append(False)
            else:
                frames.append(prepare_stock_frame(next(stock_iter).path, work / f"scene-{n:02d}.jpg"))
                whole.append(False)
            n += 1
        if pictures:
            (work / "credits.txt").write_text(stock.credits(pictures), encoding="utf-8")
    # Every video shows the back cover as well as the front. The back is the
    # book's first own picture (the store lists the front, then the back).
    # The picture looks above usually give it a slot already; otherwise the
    # longest shot of the book is split to show it.
    back = book.picture_paths(verify=True)[:1]
    # A photo of the book (on a windowsill, say) is trimmed to the book itself.
    back = [flat_cover(pic, work / "back.jpg") for pic in back]
    front = flat_cover(book.cover_path, work / "front.jpg")
    back_warning = ""
    if not back:
        back_warning = "This book has no back cover picture, so only the front is shown. Add it in Edit details."
    elif not any(whole):
        from .scenes import with_back_cover

        before = len(segments)
        segments, at = with_back_cover(segments)
        if at is None:
            back_warning = "The video is too short to show the back cover as well."
        else:
            k = at - 1  # the shot that was split: its pieces sit at k, at and (maybe) at + 1
            again = [frames[k]] * (len(segments) - before - 1)
            frames = frames[:k] + [frames[k], back[0]] + again + frames[k + 1:]
            whole = whole[:k] + [whole[k], segments[at].kind == "back"] + [whole[k]] * len(again) + whole[k + 1:]
    drawing_started = time.monotonic()
    if not one_of_many or machine.small():
        machine.free_models()  # the drawing needs the memory more
    on_progress("Rendering the video")
    shelf = None
    if opening:
        from . import bookcase

        shelf = {"seed": bookcase.seed_for(book_id), "background": bookcase.choose_background(book_id, opening)}
    shelves = None
    if layout in ("table", "tablescenes"):
        from . import bookcase

        from . import tabletop

        seed = bookcase.seed_for(book_id)
        backdrop = bookcase.choose_background(book_id, shelves_style)  # an AI bookcase picture, when chosen
        if backdrop is None and (table_options or {}).get("background") == "library":
            photo = tabletop.moving_library_photo()  # the moving library: the warmest library photo
            backdrop = photo.path if photo else None
        if backdrop is None:
            photo = tabletop.library_photo(seed)  # else a real library photo from the pack
            backdrop = photo.path if photo else None  # else the drawn bookcase
        shelves = {"seed": seed, "background": backdrop, "options": table_options,
                   "pages": book.pages.value, "title": book.title.value}
    library = None
    library_warning = ""
    if (table_options or {}).get("background") == "library" and layout not in ("table", "tablescenes"):
        from . import bookcase

        # An AI bookcase picture when chosen, else moving shots inside a library.
        library = bookcase.choose_background(book_id, shelves_style)
        if library is None and any(s.kind == "cover" or w for s, w in zip(segments, whole)):
            from . import library_video

            seed = int(hashlib.sha256(book_id.encode()).hexdigest()[:6], 16)
            library = library_video.make(video_len + 0.5, work / "library.mp4", seed)
        if library is None:
            library_warning = "No library picture to move behind the cover, so the blurred cover was used."
    out = render_stock_video(front, segments, frames, layout, sound, ass, video_len, out_file, whole, motion,
                             shelf, shelves, library)

    background = str((table_options or {}).get("background", "blur"))
    machine.record(machine.picture_kind(layout, background), time.monotonic() - drawing_started, video_len)
    if not recording:
        machine.record(getattr(voice, "timing", "voice"), voice_took, video_len)
    on_progress("Checking the result")
    actual = probe_duration(out)
    if abs(actual - video_len) > 0.25 or actual > length_seconds + 0.05:
        raise QualityCheckFailed(f"video is {actual:.2f}s, expected {video_len:.2f}s")
    load_book(book_id)  # cover still untouched after rendering

    warnings = book.warnings()
    if outro_warning:
        warnings.append(outro_warning)
    if library_warning:
        warnings.append(library_warning)
    if back_warning:
        warnings.append(back_warning)
    if speed > 1.0 and recording:
        warnings.append(f"Your recording was played {round((speed - 1) * 100)}% faster to fit {length_words(length_seconds)}.")
    elif speed > 1.0:
        warnings.append(f"Voice sped up to {speed:.2f}x so one more sentence of the blurb fits.")
    if script.dropped:
        warnings.append(f"Blurb shortened: last {script.dropped} sentence(s) left out to fit {length_words(length_seconds)}.")
    return Result(video=out, script=script, seconds=actual, warnings=warnings, pictures=pictures)
