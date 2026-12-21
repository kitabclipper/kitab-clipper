"""Voice engines.

Every engine takes the script as a list of sentences and returns a WAV file
plus a start and end time for every word. Deepgram and the record-your-own
path will return the same Narration, so captions and rendering never need to
know which engine produced the audio.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np
import soundfile as sf

from . import paths
from .honorifics import speakable
from .tasnif import plain_letters

# Silence placed between sentences when they are joined.
SENTENCE_GAP = 0.35


@dataclass(frozen=True)
class Word:
    text: str
    start: float
    end: float
    sentence: int


@dataclass(frozen=True)
class Narration:
    wav: Path
    duration: float
    words: tuple[Word, ...]


class Voice(Protocol):
    name: str

    def speak(self, sentences: list[str], out_wav: Path, speed: float = 1.0) -> Narration: ...


_CLAUSE_END = re.compile(r"[,;:]['\"”’)]*$")
_SENTENCE_END = re.compile(r"[.!?۔؟।]['\"”’)]*$")


# Store text often loses the space after a full stop: "its Founder(sa).Hadrat".
_RUN_ON = re.compile(r"(?<=[a-z0-9)])([.!?])(?=[A-Z][a-z])|(?<=\d)(\))(?=[A-Z][a-z])")
_NUMERALS = ("one two three four five six seven eight nine ten eleven twelve".split())
_ROMAN = {r: w for r, w in zip("I II III IV V VI VII VIII IX X XI XII".split(), _NUMERALS)}
_NUMBERED = re.compile(r"\b((?:Part|Volume|Vol\.|Chapter|Book|Section)s?\s+)([IVX]+(?:(?:\s*,\s*|\s*[-–]\s*|\s+(?:and|to|&)\s+)[IVX]+)*)\b")


def _say_numerals(text: str) -> str:
    """"Parts I and II" as "Parts one and two": voices read a lone "II" as a
    word. Only after a word such as Part or Volume, so the "I" that means a
    person is never touched."""
    def words(m: re.Match) -> str:
        if m[2] == "I" and m[1].lower().startswith(("book", "section", "chapter")):
            return m[0]  # "the book I wrote"
        return m[1] + re.sub(r"[IVX]+", lambda r: _ROMAN.get(r[0], r[0]), m[2])

    return _NUMBERED.sub(words, text)


def for_voice(text: str) -> str:
    """What the voice is given: honorifics, years and part numbers spelled out
    ("1896" as "eighteen ninety-six"), a missing space after a full stop put
    back, and transliteration marks (ā, ḥ, ‘) as plain letters. Captions keep
    the text as written."""
    from .say_as import apply
    from .years import say_years

    text = _RUN_ON.sub(lambda m: m[0] + " ", speakable(text))
    return plain_letters(say_years(apply(_say_numerals(text))))


def _spoken_weight(word: str) -> float:
    """Rough relative speaking time of a displayed word.

    Weighed by what is actually said: "(sa)" is short on screen but long
    when spoken, and "432" is read as "four hundred thirty two".
    """
    spoken = for_voice(word)
    letters = sum(ch.isalpha() for ch in spoken)
    digits = sum(ch.isdigit() for ch in spoken)
    return max(letters + 3.5 * digits, 1) + 1.5 * len(spoken.split() or [1])


def time_words(sentence: str, start: float, duration: float, clause_pause: float, sentence_pause: float, index: int) -> list[Word]:
    """Spread one sentence's measured audio across its words.

    The sentence boundaries are exact (each sentence is voiced on its own);
    only the split inside a sentence is estimated, from word length plus the
    pauses Kokoro inserts after commas and full stops.
    """
    words = sentence.split()
    pauses = []
    for i, w in enumerate(words):
        last = i == len(words) - 1
        if last:
            pauses.append(0.0)
        elif _SENTENCE_END.search(w):
            pauses.append(sentence_pause)
        elif _CLAUSE_END.search(w):
            pauses.append(clause_pause)
        else:
            pauses.append(0.0)

    speech = max(duration - sum(pauses), duration * 0.5)
    scale = speech / sum(_spoken_weight(w) for w in words)

    out, t = [], start
    for w, pause in zip(words, pauses):
        length = _spoken_weight(w) * scale
        out.append(Word(w, round(t, 3), round(t + length, 3), index))
        t += length + pause
    return out


# Male candidates for the shoot-out (PLAN milestone 9), best guesses first.
# A blend mixes two voices' style vectors: the result often sounds less like a
# synthetic voice than either alone, because each one's quirks get averaged out.
MALE_CANDIDATES = {
    "am_michael": "Michael (American)",
    "am_michael:6+am_fenrir:4": "Michael and Fenrir blend (American)",
    "am_fenrir": "Fenrir (American)",
    "am_puck": "Puck (American)",
    "am_onyx": "Onyx (American, deep)",
    "am_eric": "Eric (American)",
    "am_liam": "Liam (American)",
    "bm_george": "George (British)",
    "bm_george:5+bm_lewis:5": "George and Lewis blend (British)",
    "bm_fable": "Fable (British)",
    "bm_lewis": "Lewis (British)",
    "bm_daniel": "Daniel (British)",
}


def parse_blend(spec: str) -> list[tuple[str, float]]:
    """"am_michael:6+am_fenrir:4" -> [("am_michael", 0.6), ("am_fenrir", 0.4)].
    A plain name is one voice at full weight."""
    parts = []
    for piece in spec.split("+"):
        name, _, weight = piece.partition(":")
        parts.append((name.strip(), float(weight) if weight else 1.0))
    total = sum(w for _, w in parts)
    if not parts or total <= 0 or any(w < 0 for _, w in parts):
        raise ValueError(f"Not a voice: {spec!r}")
    return [(n, w / total) for n, w in parts]


# Kokoro's voices for books in other languages, best first, and the language
# code its pronunciation engine uses. Languages not listed here (Urdu,
# Arabic, Persian, Bengali, German) have no Kokoro voice: their videos are
# read with your own recording or a voice plug-in.
NATIVE_VOICES = {
    "es": ("es", {"em_alex": "Alex (Spanish)", "ef_dora": "Dora (Spanish)"}),
    "fr": ("fr-fr", {"ff_siwis": "Siwis (French)"}),
    "hi": ("hi", {"hm_omega": "Omega (Hindi)", "hm_psi": "Psi (Hindi)", "hf_alpha": "Alpha (Hindi)", "hf_beta": "Beta (Hindi)"}),
    "pt": ("pt-br", {"pm_alex": "Alex (Portuguese)", "pf_dora": "Dora (Portuguese)"}),
}


def kokoro_lang(language: str) -> str:
    return NATIVE_VOICES[language][0] if language in NATIVE_VOICES else "en-us"


def voice_label(spec: str) -> str:
    if spec in MALE_CANDIDATES:
        return MALE_CANDIDATES[spec]
    names = [n.split("_", 1)[-1].capitalize() for n, _ in parse_blend(spec)]
    return " and ".join(names) + (" blend" if len(names) > 1 else "")


def voice_names() -> list[str]:
    """Names in the voice file, read without loading the 92 MB model: the app
    asks for these at every start, and on a laptop the model takes seconds."""
    with np.load(paths.KOKORO_VOICES) as z:
        return list(z.files)


_KOKORO = None


def _kokoro():
    """One model per engine run, shared by every voice (the shoot-out reads
    with 12 voices; loading the model once saves about a second each)."""
    global _KOKORO
    if _KOKORO is None:
        from kokoro_onnx import Kokoro

        _KOKORO = Kokoro(str(paths.KOKORO_MODEL), str(paths.KOKORO_VOICES))
    return _KOKORO


def quicken(narration: Narration, factor: float) -> Narration:
    """The same recording played `factor` times faster, pitch kept (FFmpeg's
    atempo). Used for small overshoots: far quicker than recording the whole
    narration again at a higher speed, which costs a laptop half a minute."""
    import subprocess

    out = narration.wav.with_name(narration.wav.stem + "-fit.wav")
    result = subprocess.run(
        [str(paths.FFMPEG), "-y", "-hide_banner", "-loglevel", "error", "-i", str(narration.wav),
         "-filter:a", f"atempo={factor:.4f}", str(out)],
        capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {result.stderr.strip()}")
    out.replace(narration.wav)
    words = tuple(Word(w.text, w.start / factor, w.end / factor, w.sentence) for w in narration.words)
    return Narration(wav=narration.wav, duration=narration.duration / factor, words=words)


class KokoroVoice:
    """Offline voice. Runs on the processor, no graphics card needed."""

    CLAUSE_PAUSE = 0.1
    SENTENCE_PAUSE = 0.25

    def __init__(self, voice: str = "am_michael", lang: str = "en-us"):
        self._kokoro = _kokoro()
        known = set(self._kokoro.get_voices())
        parts = parse_blend(voice)
        for name, _ in parts:
            if name not in known:
                raise ValueError(f"Kokoro has no voice named {name!r}")
        self.name = f"kokoro:{voice}"
        # Each sentence is synthesised once per run: trying a shorter script
        # (one sentence fewer) then reuses the rest instead of re-recording.
        self._said: dict[tuple[str, float], tuple[np.ndarray, int]] = {}
        # One voice goes by name; a blend is the weighted mix of the style vectors.
        self._voice = voice if len(parts) == 1 else sum(
            w * self._kokoro.get_voice_style(n) for n, w in parts
        ).astype(np.float32)
        self._lang = lang

    def voices(self) -> list[str]:
        return self._kokoro.get_voices()

    def _say(self, sentence: str, speed: float) -> tuple[np.ndarray, int]:
        key = (sentence, speed)
        if key not in self._said:
            # The honorific and transliteration clean-up is for English
            # narration; other languages are read exactly as written.
            text = for_voice(sentence) if self._lang.startswith("en") else sentence
            self._said[key] = self._kokoro.create(
                text,
                voice=self._voice,
                speed=speed,
                lang=self._lang,
                clause_pause=self.CLAUSE_PAUSE,
                sentence_pause=self.SENTENCE_PAUSE,
            )
        return self._said[key]

    def speak(self, sentences: list[str], out_wav: Path, speed: float = 1.0) -> Narration:
        return join_sentences(sentences, lambda s: self._say(s, speed), out_wav, self.CLAUSE_PAUSE, self.SENTENCE_PAUSE)


def join_sentences(sentences: list[str], say, out_wav: Path, clause_pause: float, sentence_pause: float) -> Narration:
    """Record each sentence with `say` (text -> samples, rate), join them with
    a short gap, and time every word for the captions."""
    chunks: list[np.ndarray] = []
    words: list[Word] = []
    rate = 24000
    t = 0.0
    for i, sentence in enumerate(sentences):
        samples, rate = say(sentence)
        length = len(samples) / rate
        words += time_words(sentence, t, length, clause_pause, sentence_pause, i)
        chunks.append(samples)
        t += length
        if i < len(sentences) - 1:
            chunks.append(np.zeros(int(SENTENCE_GAP * rate), dtype=samples.dtype))
            t += SENTENCE_GAP
    audio = np.concatenate(chunks)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    sf.write(out_wav, audio, rate)
    return Narration(wav=out_wav, duration=len(audio) / rate, words=tuple(words))
