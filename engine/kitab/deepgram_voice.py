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
from datetime import date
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

# Spending guards. A 60-second video sends about 1,100 characters, so one
# video sending more than this means something is wrong: stop before paying.
PER_RUN_CHARS = 3000
DEFAULT_MONTHLY_LIMIT = 5.00  # US dollars; changeable in Settings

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


def _usage_file() -> Path:
    return paths.DATA / "deepgram-usage.json"


def _month() -> str:
    return date.today().strftime("%Y-%m")


def spent_this_month() -> int:
    """Characters sent to Deepgram this calendar month, by this app."""
    try:
        return int(json.loads(_usage_file().read_text(encoding="utf-8")).get(_month(), 0))
    except (OSError, ValueError, AttributeError):
        return 0


def _add_usage(chars: int) -> None:
    f = _usage_file()
    try:
        usage = json.loads(f.read_text(encoding="utf-8"))
        if not isinstance(usage, dict):
            usage = {}
    except (OSError, ValueError):
        usage = {}
    usage[_month()] = max(0, int(usage.get(_month(), 0)) + chars)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(usage, indent=1), encoding="utf-8")


def dollars(chars: int) -> float:
    return chars / 1000 * PRICE_PER_1000


def monthly_limit(settings: dict) -> float:
    try:
        return max(0.0, float(settings.get("deepgram_monthly_limit", DEFAULT_MONTHLY_LIMIT)))
    except (TypeError, ValueError):
        return DEFAULT_MONTHLY_LIMIT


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

    def __init__(self, voice_id: str, key: str, opener=urllib.request.urlopen, limit: float = DEFAULT_MONTHLY_LIMIT):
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
        self.limit = limit  # US dollars a month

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
        # Guards, checked before anything is sent (so before anything is charged).
        if self.characters + len(text) > PER_RUN_CHARS:
            raise DeepgramError(
                f"Stopped before paying: this video would send Deepgram over {PER_RUN_CHARS:,} characters, "
                "far more than a 60-second video needs. Nothing more was charged. Try an offline voice for this book."
            )
        if dollars(spent_this_month() + len(text)) > self.limit:
            raise DeepgramError(
                f"Stopped before paying: this month's Deepgram limit of ${self.limit:.2f} is reached "
                f"(${dollars(spent_this_month()):.2f} spent). Raise it in Settings, or choose an offline voice."
            )
        # Counted as spent before sending: if the answer is lost on the way
        # back, Deepgram may still have charged, so the limit stays safe.
        _add_usage(len(text))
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
            _add_usage(-len(text))  # refused: nothing was read, nothing charged
            raise DeepgramError(_explain(e.code, e.read().decode("utf-8", "replace"))) from None
        except urllib.error.URLError:
            _add_usage(-len(text))  # never reached Deepgram
            raise DeepgramError("Deepgram could not be reached. Check the internet connection, or choose an offline voice.") from None
        except (TimeoutError, OSError):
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
