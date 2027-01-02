"""Your own voice: a reading recorded in the app (teleprompter) or brought in
as an audio file, used as the narration instead of a synthetic voice.

The words are still the script's own: captions never come from speech
recognition. Only their timing comes from the recording, by finding where
the voice is speaking and laying the script's words over that time in
proportion to their length, with the pauses left out.

A recording belongs to one book, one length and one exact script. If the
blurb is edited afterwards the recording no longer matches and the app asks
for a new one, so the voice and the captions can never disagree.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import soundfile as sf

from . import paths, safe_file
from .book import Book
from .script import TAIL_SECONDS, WORDS_PER_SECOND, Script, build_script, length_tag
from .voice import Narration, Word, _spoken_weight

RATE = 24000
FRAME = 0.02          # seconds per loudness frame
MIN_PAUSE = 0.18      # quieter stretches shorter than this are part of speech
MIN_SOUND = 0.06      # louder blips shorter than this are clicks, not speech
EDGE = 0.15           # silence kept before the first word and after the last
MAX_SAVING = 0.09     # a take may be played up to 9% faster to fit, pitch kept

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def folder(book_id: str) -> Path:
    return paths.DATA / "recordings" / book_id


def _name(book: Book, length: int) -> str:
    """"30s" for English, "30s-ur" for a video in the book's own language."""
    return length_tag(length) + (f"-{book.language}" if book.native else "")


def outro_reserve(book: Book, outro: bool, note: str) -> float:
    """Seconds kept for the outro. With your own voice the outro is shown, not
    read out, so it always takes its shortest length."""
    from . import outro as outro_mod

    if not outro or not (book.link or note.strip() or book.price):
        return 0.0
    return outro_mod.GAP_BEFORE + outro_mod.MIN_SECONDS - TAIL_SECONDS


def script_for(book: Book, length: int, outro: bool, note: str = "") -> Script:
    """The exact words to read for this length: what the teleprompter shows
    and what the captions will show."""
    return build_script(book, length, WORDS_PER_SECOND, reserve=outro_reserve(book, outro, note))


def budget(book: Book, length: int, outro: bool, note: str = "") -> float:
    """Longest reading that fits at normal speed."""
    return length - TAIL_SECONDS - outro_reserve(book, outro, note)


def _fingerprint(script: Script) -> str:
    return hashlib.sha256("\n".join(script.spoken).encode("utf-8")).hexdigest()


def _ffmpeg(args: list[str]) -> None:
    result = subprocess.run([str(paths.FFMPEG), "-y", "-hide_banner", "-loglevel", "error", *args],
                            capture_output=True, text=True, creationflags=_NO_WINDOW)
    if result.returncode != 0:
        raise ValueError("That file could not be read as audio. Try an MP3, M4A, WAV or WebM recording.")


def speech_mask(audio: np.ndarray, rate: int = RATE) -> np.ndarray:
    """True for each FRAME where someone is speaking."""
    n = max(1, int(len(audio) / (rate * FRAME)))
    frames = audio[: n * int(rate * FRAME)].reshape(n, -1)
    level = np.sqrt((frames.astype(np.float64) ** 2).mean(axis=1) + 1e-12)
    floor, peak = np.percentile(level, 10), np.percentile(level, 95)
    loud = level > floor + 0.12 * (peak - floor)
    # Fill short quiet gaps inside speech, then drop short clicks.
    loud = _runs(loud, value=False, shorter_than=int(MIN_PAUSE / FRAME), set_to=True)
    loud = _runs(loud, value=True, shorter_than=int(MIN_SOUND / FRAME) + 1, set_to=False)
    return loud


def _runs(mask: np.ndarray, value: bool, shorter_than: int, set_to: bool) -> np.ndarray:
    out = mask.copy()
    i = 0
    while i < len(out):
        if out[i] == value:
            j = i
            while j < len(out) and out[j] == value:
                j += 1
            inside = i > 0 and j < len(out)
            if j - i < shorter_than and (inside or value):
                out[i:j] = set_to
            i = j
        else:
            i += 1
    return out


def time_words(lines: list[str], mask: np.ndarray, offset: float = 0.0) -> list[Word]:
    """Lay the script's words over the speaking frames, in proportion to how
    long each word takes to say. Pauses get no words, so each caption appears
    as its word is spoken."""
    speaking = np.flatnonzero(mask)
    if len(speaking) == 0:
        raise ValueError("No voice was found in the recording. Check the microphone and try again.")
    words = [(w, i) for i, line in enumerate(lines) for w in line.split()]
    weights = np.array([_spoken_weight(w) for w, _ in words])
    edges = np.concatenate([[0.0], np.cumsum(weights)]) / weights.sum() * len(speaking)
    edges = _anchor_to_pauses(edges, [w for w, _ in words], mask)

    def at(position: float) -> float:
        k = min(int(position), len(speaking) - 1)
        return offset + (speaking[k] + (position - int(position))) * FRAME

    out = []
    for (w, line), a, b in zip(words, edges[:-1], edges[1:]):
        start, end = at(a), at(max(a, b - 1e-6))
        out.append(Word(w, round(float(start), 3), round(float(max(end, start + 0.05)), 3), line))
    return out


ANCHOR_PAUSE = 0.25   # a quiet stretch this long can mark the end of a sentence
CLEAR_PAUSE = 0.45    # this long is a deliberate stop, as at a full stop


def _pauses(mask: np.ndarray, at_least: float = ANCHOR_PAUSE) -> list[float]:
    """Where each real pause falls, counted in speaking frames before it."""
    out, spoken, i = [], 0, 0
    while i < len(mask):
        if mask[i]:
            spoken += 1
            i += 1
            continue
        j = i
        while j < len(mask) and not mask[j]:
            j += 1
        if spoken and j < len(mask) and (j - i) * FRAME >= at_least - 1e-9:
            out.append(float(spoken))
        i = j
    return out


def _anchor_to_pauses(edges: np.ndarray, words: list[str], mask: np.ndarray) -> np.ndarray:
    """People pause at full stops. Match each sentence end in the script to
    the nearest real pause (in order), then spread each sentence's words
    only over its own stretch of speech, so one slow or fast sentence does
    not push every caption after it off its word."""
    from .voice import _SENTENCE_END

    pauses = _pauses(mask)
    ends = [k + 1 for k, w in enumerate(words[:-1]) if _SENTENCE_END.search(w)]
    if not pauses or not ends:
        return edges
    anchors = [(0, 0.0)]
    used = -1
    total = edges[-1]
    clear = _pauses(mask, CLEAR_PAUSE)
    if len(clear) == len(ends):
        # One clear stop per full stop: they line up one to one, however
        # unevenly the sentences were read.
        anchors += list(zip(ends, clear))
        ends = []
    for k in ends:
        expected = edges[k]
        reach = max(1.5 / FRAME, 0.25 * (expected - anchors[-1][1]))
        options = [(abs(p - expected), n) for n, p in enumerate(pauses) if n > used and abs(p - expected) <= reach]
        if options:
            _, n = min(options)
            anchors.append((k, pauses[n]))
            used = n
    anchors.append((len(edges) - 1, total))
    out = edges.copy()
    for (ka, pa), (kb, pb) in zip(anchors, anchors[1:]):
        span = edges[kb] - edges[ka]
        for k in range(ka, kb + 1):
            share = (edges[k] - edges[ka]) / span if span else 0.0
            out[k] = pa + share * (pb - pa)
    return out


def save(book: Book, length: int, source: Path, outro: bool, note: str = "") -> dict:
    """Turn a take (any audio file) into the book's recording for this length:
    one clean mono WAV, the silence before and after trimmed."""
    script = script_for(book, length, outro, note)
    out_dir = folder(book.book_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    raw = out_dir / f"{_name(book, length)}-take.wav"
    # Mono, 24 kHz like the voices; a gentle high-pass removes rumble and
    # handling noise, and loudness is evened out for phone speakers.
    _ffmpeg(["-i", str(source), "-ac", "1", "-ar", str(RATE),
             "-af", "highpass=f=80,loudnorm=I=-16:TP=-1.5:LRA=11", str(raw)])
    audio, rate = sf.read(raw, dtype="float32")
    raw.unlink(missing_ok=True)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    if len(audio) < rate * 0.5:
        raise ValueError("The recording is too short.")
    mask = speech_mask(audio, rate)
    speaking = np.flatnonzero(mask)
    if len(speaking) == 0:
        raise ValueError("No voice was found in the recording. Check the microphone and try again.")
    first = max(0, int((speaking[0] * FRAME - EDGE) * rate))
    last = min(len(audio), int(((speaking[-1] + 1) * FRAME + EDGE) * rate))
    audio = audio[first:last]
    sf.write(out_dir / f"{_name(book, length)}.wav", audio, rate)
    info = {
        "book_id": book.book_id,
        "length": length,
        "script": script.spoken,
        "fingerprint": _fingerprint(script),
        "seconds": round(len(audio) / rate, 2),
        "recorded": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    safe_file.write_text(out_dir / f"{_name(book, length)}.json", json.dumps(info, ensure_ascii=False, indent=2))
    return status(book, length, outro, note)


def status(book: Book, length: int, outro: bool, note: str = "") -> dict:
    """What the app shows next to "My own recording" for this book and length."""
    script = script_for(book, length, outro, note)
    room = budget(book, length, outro, note)
    base = {"script": script.spoken, "room": round(room, 1), "dropped": script.dropped}
    info_file = folder(book.book_id) / f"{_name(book, length)}.json"
    if not info_file.exists():
        return {**base, "state": "none"}
    info = json.loads(info_file.read_text(encoding="utf-8"))
    seconds = float(info["seconds"])
    if info["fingerprint"] != _fingerprint(script):
        return {**base, "state": "outdated", "seconds": seconds}
    if seconds <= room:
        state = "fits"
    elif seconds <= room / (1 - MAX_SAVING):
        state = "quicken"
    else:
        state = "too_long"
    return {**base, "state": state, "seconds": seconds, "over": round(max(0.0, seconds - room), 1),
            "audio": str(folder(book.book_id) / f"{_name(book, length)}.wav")}


def narration(book: Book, length: int, outro: bool, note: str, out_wav: Path) -> tuple[Script, Narration, float]:
    """The recording as the video's narration, sped up slightly if it runs
    a little long. Refuses a recording made for different words."""
    from .voice import quicken

    info = status(book, length, outro, note)
    script = script_for(book, length, outro, note)
    if info["state"] == "none":
        raise ValueError(f"There is no recording of this book for {length} seconds yet. Record one, or choose a voice.")
    if info["state"] == "outdated":
        raise ValueError("The words changed since you recorded (the blurb was edited, or the outro was switched). "
                         "Record again so the voice matches the captions.")
    if info["state"] == "too_long":
        raise ValueError(f"Your recording is {info['seconds']:.1f} s; this video has room for {info['room']:.1f} s. "
                         f"Read a little faster, or choose a longer video.")
    audio, rate = sf.read(folder(book.book_id) / f"{_name(book, length)}.wav", dtype="float32")
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    sf.write(out_wav, audio, rate)
    words = time_words(script.spoken, speech_mask(audio, rate))
    result = Narration(wav=out_wav, duration=len(audio) / rate, words=tuple(words))
    if info["state"] == "quicken":
        factor = result.duration / (info["room"] - 0.05)
        return script, quicken(result, factor), factor
    return script, result, 1.0
