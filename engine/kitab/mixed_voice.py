"""English narration with the odd Urdu word read by an Urdu voice.

An English blurb sometimes quotes a title or a phrase in Urdu script. With
"Read Urdu words in an Urdu voice" on, each sentence is cut into runs: the
Urdu-script runs go to an Urdu reader (Deepgram's Usman with a key, else the
built-in Hindi voice, which reads Urdu well offline) and everything else to
the chosen voice. The pieces are joined with a short breath between them.

Urdu written in English letters ("Jalsa Salana") cannot be told apart from
English, so it stays with the chosen voice.
"""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np

from .honorifics import SIGNS
from .voice import Narration, join_sentences

# Arabic-script letters, as Urdu uses them. The honorific signs (ﷺ, ؑ ...) sit
# in the same blocks but are read in English, so they are left out.
_SCRIPT = "؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿"
_SIGNS = "".join(SIGNS)
_LETTER = f"[{_SCRIPT}]"
# A run: Urdu-script words, with the spaces and Urdu punctuation between them.
_RUN = re.compile(rf"(?:(?![{_SIGNS}]){_LETTER})+(?:[\s،؛]+(?:(?![{_SIGNS}]){_LETTER})+)*")
GAP = 0.08  # seconds of quiet where the voices change


def has_urdu(text: str) -> bool:
    return bool(_RUN.search(text))


def runs(sentence: str) -> list[tuple[str, str]]:
    """("en" | "ur", text) pieces in reading order; empty pieces dropped."""
    out, at = [], 0
    for m in _RUN.finditer(sentence):
        before = sentence[at:m.start()]
        if before.strip(" \t\"'“”‘’()[]"):
            out.append(("en", before.strip()))
        out.append(("ur", m.group().strip()))
        at = m.end()
    rest = sentence[at:]
    if rest.strip(" \t\"'“”‘’()[].,;:!?"):
        out.append(("en", rest.strip()))
    return out or [("en", sentence)]


def _resample(samples: np.ndarray, rate: int, to: int) -> np.ndarray:
    if rate == to:
        return samples
    n = int(round(len(samples) * to / rate))
    return np.interp(np.linspace(0, len(samples) - 1, n), np.arange(len(samples)), samples).astype(np.float32)


def urdu_reader():
    """Usman when a Deepgram key is saved, else the built-in Hindi voice."""
    from . import deepgram_voice, google

    settings = google.load_settings()
    if settings.get("deepgram_api_key"):
        return deepgram_voice.DeepgramVoice(deepgram_voice.PREFIX + deepgram_voice.FLUX + "usman",
                                            settings["deepgram_api_key"], limit=deepgram_voice.monthly_limit(settings),
                                            language="ur")
    from .voice import KokoroVoice

    return KokoroVoice("hm_omega", lang="ur")


def _say_with(voice, text: str, speed: float):
    from .voice import KokoroVoice

    return voice._say(text, speed) if isinstance(voice, KokoroVoice) else voice._say(text)


class MixedVoice:
    """The chosen voice, with Urdu-script runs read by an Urdu voice."""

    def __init__(self, main, urdu=None):
        self.main = main
        self._urdu = urdu
        self.name = getattr(main, "name", "voice") + "+urdu"
        self.CLAUSE_PAUSE = getattr(main, "CLAUSE_PAUSE", 0.1)
        self.SENTENCE_PAUSE = getattr(main, "SENTENCE_PAUSE", 0.25)

    @property
    def urdu(self):
        if self._urdu is None:  # loaded only when a sentence has Urdu in it
            self._urdu = urdu_reader()
        return self._urdu

    def __getattr__(self, name):  # characters, price ... come from the main voice
        return getattr(self.main, name)

    def _say(self, sentence: str, speed: float = 1.0) -> tuple[np.ndarray, int]:
        pieces = runs(sentence)
        if all(kind == "en" for kind, _ in pieces):
            return _say_with(self.main, sentence, speed)
        rate = 24000
        chunks = []
        for kind, text in pieces:
            samples, r = _say_with(self.urdu if kind == "ur" else self.main, text, speed)
            if samples.ndim > 1:
                samples = samples.mean(axis=1)
            chunks += [_resample(samples.astype(np.float32), r, rate), np.zeros(int(GAP * rate), dtype=np.float32)]
        return np.concatenate(chunks[:-1]), rate

    def speak(self, sentences: list[str], out_wav: Path, speed: float = 1.0) -> Narration:
        return join_sentences(sentences, lambda s: self._say(s, speed), out_wav, self.CLAUSE_PAUSE, self.SENTENCE_PAUSE)
