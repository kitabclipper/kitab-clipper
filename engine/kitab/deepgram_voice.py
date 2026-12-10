"""Deepgram Aura-2: an online voice, read sentence by sentence.

Needs a Deepgram API key (Settings) and an internet connection. Deepgram
charges per character read, so every sentence is kept once read: making
the same video again, or trying a shorter length, costs nothing extra.
The key is sent only to api.deepgram.com, in a header, never in an address.
"""

from __future__ import annotations

import hashlib
import io
import json
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import soundfile as sf

from . import paths
from .voice import Narration, for_voice, join_sentences

PREFIX = "deepgram:"
ENDPOINT = "https://api.deepgram.com/v1/speak"
RATE = 24000
MAX_CHARS = 2000  # Deepgram's limit per request
PRICE_PER_1000 = 0.030  # US dollars, Aura-2 pay as you go

# English Aura-2 voices, male first (this app's default is a male reader).
MALE = {
    "orion": "Orion", "arcas": "Arcas", "apollo": "Apollo", "atlas": "Atlas", "zeus": "Zeus",
    "odysseus": "Odysseus", "orpheus": "Orpheus", "hermes": "Hermes", "draco": "Draco", "aries": "Aries",
    "hyperion": "Hyperion", "jupiter": "Jupiter", "mars": "Mars", "neptune": "Neptune", "pluto": "Pluto",
    "saturn": "Saturn", "janus": "Janus",
}
FEMALE = {
    "thalia": "Thalia", "athena": "Athena", "helena": "Helena", "luna": "Luna", "asteria": "Asteria",
    "aurora": "Aurora", "cora": "Cora", "delia": "Delia", "hera": "Hera", "iris": "Iris", "juno": "Juno",
    "minerva": "Minerva", "ophelia": "Ophelia", "selene": "Selene", "vesta": "Vesta",
}


class DeepgramError(ValueError):
    """A plain-language reason the online voice could not read."""


def voices() -> list[dict]:
    out = [{"id": PREFIX + k, "label": f"{v} (Deepgram, online)", "group": "deepgram-m"} for k, v in MALE.items()]
    out += [{"id": PREFIX + k, "label": f"{v} (Deepgram, online)", "group": "deepgram-f"} for k, v in FEMALE.items()]
    return out


def cache_dir() -> Path:
    return paths.DATA / "deepgram-cache"


def _explain(code: int, body: str) -> str:
    if code in (401, 403):
        return "Deepgram refused the API key. Check it in Settings."
    if code == 402:
        return "The Deepgram account is out of credit. Add credit at deepgram.com, or choose an offline voice."
    if code == 413:
        return "A sentence is too long for Deepgram (over 2,000 characters)."
    if code == 429:
        return "Deepgram is limiting requests right now. Wait a minute and try again."
    detail = ""
    try:
        detail = json.loads(body).get("err_msg", "")
    except ValueError:
        pass
    return f"Deepgram could not read the text ({code}{': ' + detail if detail else ''})."


class DeepgramVoice:
    CLAUSE_PAUSE = 0.1
    SENTENCE_PAUSE = 0.25

    def __init__(self, voice_id: str, key: str, opener=urllib.request.urlopen):
        name = voice_id.removeprefix(PREFIX)
        if name not in MALE and name not in FEMALE:
            raise DeepgramError(f"Deepgram has no voice named {name!r}.")
        if not key.strip():
            raise DeepgramError("Add a Deepgram API key in Settings to use the Deepgram voices.")
        self.name = voice_id
        self.model = f"aura-2-{name}-en"
        self._key = key.strip()
        self._open = opener
        self.characters = 0  # characters sent this run (what is charged)

    def _cached(self, text: str) -> Path:
        digest = hashlib.sha256(f"{self.model}\n{text}".encode("utf-8")).hexdigest()[:24]
        return cache_dir() / self.model / f"{digest}.wav"

    def _say(self, sentence: str) -> tuple[np.ndarray, int]:
        text = for_voice(sentence)
        if len(text) > MAX_CHARS:
            raise DeepgramError("A sentence is too long for Deepgram (over 2,000 characters).")
        cached = self._cached(text)
        if cached.exists():
            audio, rate = sf.read(cached, dtype="float32")
            return audio, rate
        request = urllib.request.Request(
            f"{ENDPOINT}?model={self.model}&encoding=linear16&sample_rate={RATE}&container=wav",
            data=json.dumps({"text": text}).encode("utf-8"),
            headers={"Authorization": f"Token {self._key}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with self._open(request, timeout=60) as response:
                data = response.read()
        except urllib.error.HTTPError as e:
            raise DeepgramError(_explain(e.code, e.read().decode("utf-8", "replace"))) from None
        except (urllib.error.URLError, TimeoutError, OSError):
            raise DeepgramError("Deepgram could not be reached. Check the internet connection, or choose an offline voice.") from None
        try:
            audio, rate = sf.read(io.BytesIO(data), dtype="float32")
        except Exception:
            raise DeepgramError("Deepgram sent back something that is not audio. Try again in a moment.") from None
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        self.characters += len(text)
        cached.parent.mkdir(parents=True, exist_ok=True)
        sf.write(cached, audio, rate)
        return audio, rate

    def speak(self, sentences: list[str], out_wav: Path, speed: float = 1.0) -> Narration:
        return join_sentences(sentences, self._say, out_wav, self.CLAUSE_PAUSE, self.SENTENCE_PAUSE)
