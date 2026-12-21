"""Deepgram's online voices, read sentence by sentence.

Two families: Aura-2 (the first voices added) and Flux, Deepgram's newer
voices. Flux adds Karim, an English reader with an Arabic accent who says
Islamic names naturally, many more accents, and Usman, who reads Urdu.

Needs a Deepgram API key (Settings) and an internet connection. Deepgram
charges per character read, so every sentence is kept once read: making
the same video again, or trying a shorter length, costs nothing extra.
The key is sent only to api.deepgram.com, in a header, never in an address.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

import numpy as np
import soundfile as sf

from . import paths
from .voice import Narration, for_voice, join_sentences

PREFIX = "deepgram:"
FLUX = "flux:"  # "deepgram:flux:karim"
ENDPOINT = "https://api.deepgram.com/v1/speak"
FLUX_ENDPOINT = "https://api.deepgram.com/v2/speak"
RATE = 24000
MAX_CHARS = 2000  # Deepgram's limit per request
PRICE_PER_1000 = 0.030  # US dollars, Aura-2 pay as you go
FLUX_PRICE_PER_1000 = 0.045  # US dollars, Flux pay as you go (December 2026)

# Spending guards. A full-length video (3 minutes, the most a Short may be)
# sends about 2,700 characters, so one video sending more than this means
# something is wrong: stop before paying.
PER_RUN_CHARS = 6000
DEFAULT_MONTHLY_LIMIT = 5.00  # US dollars; changeable in Settings

# Flux voices, men only (the client's choice). English readers, best fit
# first: Karim says Arabic and Urdu names naturally.
FLUX_EN = {
    "karim": "Arabic accent", "kamran": "Farsi accent", "rohan": "Indian accent", "naveen": "Indian accent",
    "deepak": "Hindi accent", "rajesh": "Kannada accent", "sandip": "Nepali accent",
    "warren": "British", "sean": "British", "colin": "British", "jack": "British", "kit": "British",
    "rufus": "British", "tanner": "British", "conor": "Irish",
    "jordan": "American", "cole": "American", "cliff": "American", "bruce": "American", "clark": "American",
    "dennis": "American", "donovan": "American", "drew": "American", "elijah": "American", "marcus": "American",
    "miles": "American", "russ": "American", "steve": "American", "wade": "American", "wes": "American",
    "hal": "Canadian", "ross": "Australian", "hendrik": "South African", "kai": "Singaporean",
}
# How much faster than Deepgram's own reading the English voices are played.
# Flux readers slow right down around names and commas, so by default they
# are played 10% faster, pitch kept. Deepgram's own "speed" setting was tried
# and barely changes Flux voices. The recording from Deepgram is what is kept,
# so changing the pace never costs anything.
PACES = {"natural": 1.0, "faster": 1.1, "fastest": 1.2}
DEFAULT_PACE = "faster"


# Names Karim slips on, spelled the way he says them right. Each was picked by
# having him read whole sentences and listening back with speech-to-text in
# English and Urdu (2026-12-21): "Ghulam" came out as "gloam", "Qadian" as
# "Kuwaitian", "amibookstore" as "annie bookstore". Only for Karim: other
# voices read letters differently. Words in "Say it like this" come first.
_KARIM = [(re.compile(rf"(?<!\w){a}(?!\w)", re.I), b) for a, b in (
    (r"barahin[\s-]*[ei][\s-]*ahmadiyya", "Baraaheen ay Ahmadiyya"),
    (r"ghulam", "Ghulaam"),
    (r"qadian", "Kaadiyaan"),
    (r"tauhid", "Tawheed"),
    (r"amibookstore dot u s", "A M I bookstore dot U S"),
)]


def _names_for(model: str, text: str) -> str:
    if model == "flux-karim-en":
        for pattern, say in _KARIM:
            text = pattern.sub(say, text)
    return text


def pace_factor(settings: dict) -> float:
    return PACES.get(str(settings.get("deepgram_pace", DEFAULT_PACE)), PACES[DEFAULT_PACE])


def _quicken(audio: np.ndarray, rate: int, factor: float) -> np.ndarray:
    """Played `factor` times faster, pitch kept (FFmpeg's atempo)."""
    import subprocess

    result = subprocess.run(
        [str(paths.FFMPEG), "-hide_banner", "-loglevel", "error", "-f", "f32le", "-ar", str(rate), "-ac", "1", "-i", "pipe:0",
         "-filter:a", f"atempo={factor:.4f}", "-f", "f32le", "pipe:1"],
        input=audio.astype(np.float32).tobytes(), capture_output=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode != 0:
        raise DeepgramError("The Deepgram reading could not be sped up. Try the Natural pace in Settings.")
    return np.frombuffer(result.stdout, dtype=np.float32).copy()


def _trim_tail(audio: np.ndarray, rate: int, keep: float = 0.12) -> np.ndarray:
    """Deepgram ends each sentence with silence; the app adds its own gap."""
    loud = np.nonzero(np.abs(audio) > 0.01)[0]
    return audio[: min(len(audio), loud[-1] + int(keep * rate))] if len(loud) else audio


# Voices that read a book's own language, by language code.
FLUX_NATIVE = {"ur": {"usman": "Usman (Urdu, Deepgram, online)"}}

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


def voices(language: str = "en") -> list[dict]:
    if language != "en":
        return [{"id": PREFIX + FLUX + k, "label": label, "group": "native"} for k, label in FLUX_NATIVE.get(language, {}).items()]
    out = [{"id": PREFIX + FLUX + k, "label": f"{k.capitalize()} ({accent}{', recommended' if k == 'karim' else ''})",
            "group": "deepgram-flux"} for k, accent in FLUX_EN.items()]
    out += [{"id": PREFIX + k, "label": f"{v} (Deepgram, online)", "group": "deepgram-m"} for k, v in MALE.items()]
    out += [{"id": PREFIX + k, "label": f"{v} (Deepgram, online)", "group": "deepgram-f"} for k, v in FEMALE.items()]
    return out


def price_per_1000(voice_id: str) -> float:
    return FLUX_PRICE_PER_1000 if voice_id.removeprefix(PREFIX).startswith(FLUX) else PRICE_PER_1000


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


def spent_dollars() -> float:
    """US dollars spent with Deepgram this calendar month, by this app.
    Months from before Flux kept only characters, all at the Aura-2 price."""
    try:
        usage = json.loads(_usage_file().read_text(encoding="utf-8"))
        if f"{_month()}$" in usage:
            return max(0.0, float(usage[f"{_month()}$"]))
        return dollars(int(usage.get(_month(), 0)))
    except (OSError, ValueError, AttributeError, TypeError):
        return 0.0


def _add_usage(chars: int, price: float = PRICE_PER_1000) -> None:
    f = _usage_file()
    try:
        usage = json.loads(f.read_text(encoding="utf-8"))
        if not isinstance(usage, dict):
            usage = {}
    except (OSError, ValueError):
        usage = {}
    month = _month()
    if f"{month}$" not in usage:  # start the dollar count from what was spent before
        usage[f"{month}$"] = dollars(int(usage.get(month, 0)))
    usage[month] = max(0, int(usage.get(month, 0)) + chars)
    usage[f"{month}$"] = round(max(0.0, float(usage[f"{month}$"]) + chars / 1000 * price), 6)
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
    timing = "deepgram"  # timed apart from the built-in voices (see machine.py)
    CLAUSE_PAUSE = 0.1
    SENTENCE_PAUSE = 0.25

    def __init__(self, voice_id: str, key: str, opener=urllib.request.urlopen, limit: float = DEFAULT_MONTHLY_LIMIT,
                 language: str = "en", pace: float = 1.0):
        name = voice_id.removeprefix(PREFIX)
        self.language = language
        if name.startswith(FLUX):
            name = name.removeprefix(FLUX)
            if language == "en" and name not in FLUX_EN:
                raise DeepgramError(f"Deepgram has no English voice named {name!r}.")
            if language != "en" and name not in FLUX_NATIVE.get(language, {}):
                raise DeepgramError(f"Deepgram's voice {name!r} does not read this language.")
            self.model = f"flux-{name}-{language}"
            self.endpoint = FLUX_ENDPOINT
        else:
            if name not in MALE and name not in FEMALE:
                raise DeepgramError(f"Deepgram has no voice named {name!r}.")
            self.model = f"aura-2-{name}-en"
            self.endpoint = ENDPOINT
        if not key.strip():
            raise DeepgramError("Add a Deepgram API key in Settings to use the Deepgram voices.")
        self.name = voice_id
        self.price = price_per_1000(voice_id)
        self.pace = pace if language == "en" else 1.0  # Urdu readers are already brisk
        self._key = key.strip()
        self._open = opener
        self.characters = 0  # characters sent this run (what is charged)
        self.limit = limit  # US dollars a month

    def _cached(self, text: str) -> Path:
        digest = hashlib.sha256(f"{self.model}\n{text}".encode("utf-8")).hexdigest()[:24]
        return cache_dir() / self.model / f"{digest}.wav"

    def _say(self, sentence: str) -> tuple[np.ndarray, int]:
        audio, rate = self._read(sentence)
        audio = _trim_tail(audio, rate)
        if self.pace != 1.0:
            audio = _quicken(audio, rate, self.pace)
        return audio, rate

    def _read(self, sentence: str) -> tuple[np.ndarray, int]:
        """Deepgram's own reading of a sentence, from the cache or online."""
        if self.language == "ur":
            from .years import say_years_urdu

            from .say_as import apply

            text = say_years_urdu(apply(sentence))  # Flux does not yet read Urdu digits as years
        else:
            text = _names_for(self.model, for_voice(sentence))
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
                "far more than even a full-length video needs. Nothing more was charged. Try an offline voice for this book."
            )
        if spent_dollars() + len(text) / 1000 * self.price > self.limit + 1e-9:
            raise DeepgramError(
                f"Stopped before paying: this month's Deepgram limit of ${self.limit:.2f} is reached "
                f"(${spent_dollars():.2f} spent). Raise it in Settings, or choose an offline voice."
            )
        # Counted as spent before sending: if the answer is lost on the way
        # back, Deepgram may still have charged, so the limit stays safe.
        _add_usage(len(text), self.price)
        request = urllib.request.Request(
            f"{self.endpoint}?model={self.model}&encoding=linear16&sample_rate={RATE}&container=wav",
            data=json.dumps({"text": text}).encode("utf-8"),
            headers={"Authorization": f"Token {self._key}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with self._open(request, timeout=60) as response:
                data = response.read()
        except urllib.error.HTTPError as e:
            _add_usage(-len(text), self.price)  # refused: nothing was read, nothing charged
            raise DeepgramError(_explain(e.code, e.read().decode("utf-8", "replace"))) from None
        except urllib.error.URLError:
            _add_usage(-len(text), self.price)  # never reached Deepgram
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
