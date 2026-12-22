"""ElevenLabs' online voices, read sentence by sentence with Eleven v4.

Brian is the narrator the client's reviewer chose (2026-12-22), from samples
of thirteen voices reading the same script.

Needs an ElevenLabs API key (Settings) and an internet connection. ElevenLabs
charges per character read, so every sentence is kept once read: making the
same video again, or trying a shorter length, costs nothing extra. The key is
sent only to api.elevenlabs.io, in a header, never in an address.
"""

from __future__ import annotations

import hashlib
import json
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

import numpy as np
import soundfile as sf

from . import paths
from .deepgram_voice import _trim_tail
from .voice import Narration, for_voice, join_sentences

PREFIX = "elevenlabs:"
ENDPOINT = "https://api.elevenlabs.io/v1/text-to-speech/"
MODEL = "eleven_v4"
RATE = 24000
MAX_CHARS = 5000  # far above any sentence; a longer one means something is wrong
PRICE_PER_1000 = 0.08  # US dollars, Eleven v4 (December 2026)

# As in the sample that was chosen. Changing these changes how Brian sounds,
# so they are part of what a kept sentence is filed under.
SETTINGS = {"stability": 0.5, "similarity_boost": 0.75}

# Spending guards, as for Deepgram: checked before anything is sent.
PER_RUN_CHARS = 6000
DEFAULT_MONTHLY_LIMIT = 5.00  # US dollars; changeable in Settings

# ElevenLabs' own ready-made voices, by the name used in this app.
VOICES = {
    "brian": ("nPczCjzI2devNBz1zQrb", "American, deep"),
    "george": ("JBFqnCBsd6RMkjVDRZzb", "British, warm"),
    "daniel": ("onwK4e9ZLuTAKqWW03F9", "British, formal"),
}


class ElevenLabsError(ValueError):
    """A plain-language reason the online voice could not read."""


def voices(language: str = "en") -> list[dict]:
    if language != "en":
        return []
    return [{"id": PREFIX + k, "label": f"{k.capitalize()} ({accent})", "group": "elevenlabs"} for k, (_, accent) in VOICES.items()]


def cache_dir() -> Path:
    return paths.DATA / "elevenlabs-cache"


def _usage_file() -> Path:
    return paths.DATA / "elevenlabs-usage.json"


def _usage() -> dict:
    try:
        usage = json.loads(_usage_file().read_text(encoding="utf-8"))
        return usage if isinstance(usage, dict) else {}
    except (OSError, ValueError):
        return {}


def _month() -> str:
    return date.today().strftime("%Y-%m")


def spent_dollars() -> float:
    """US dollars spent with ElevenLabs this calendar month, by this app.
    Characters a paid plan already includes are counted at the same price."""
    try:
        return max(0.0, int(_usage().get(_month(), 0)) / 1000 * PRICE_PER_1000)
    except (TypeError, ValueError):
        return 0.0


def _add_usage(chars: int) -> None:
    usage = _usage()
    try:
        before = int(usage.get(_month(), 0))
    except (TypeError, ValueError):
        before = 0
    usage[_month()] = max(0, before + chars)
    f = _usage_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(usage, indent=1), encoding="utf-8")


def monthly_limit(settings: dict) -> float:
    try:
        return max(0.0, float(settings.get("elevenlabs_monthly_limit", DEFAULT_MONTHLY_LIMIT)))
    except (TypeError, ValueError):
        return DEFAULT_MONTHLY_LIMIT


def _explain(code: int, body: str) -> str:
    status = message = ""
    try:
        detail = json.loads(body).get("detail", "")
        if isinstance(detail, dict):
            status = str(detail.get("status") or detail.get("code") or "")
            message = str(detail.get("message") or "")
        elif isinstance(detail, str):
            message = detail
    except (ValueError, AttributeError):
        pass
    # ElevenLabs answers 401 for a used-up quota as well as for a bad key.
    if status == "quota_exceeded":
        return "The ElevenLabs account is out of credits. Add credits at elevenlabs.io, or choose another voice."
    if code == 402:
        return "This ElevenLabs voice needs a paid plan. Choose another voice, or upgrade at elevenlabs.io."
    if status == "missing_permissions":
        return "The ElevenLabs key is not allowed to make speech. Create one with Text to Speech access, then add it in Settings."
    if code in (401, 403):
        return "ElevenLabs refused the API key. Check it in Settings."
    if code == 429:
        return "ElevenLabs is limiting requests right now. Wait a minute and try again."
    return f"ElevenLabs could not read the text ({code}{': ' + message if message else ''})."


class ElevenLabsVoice:
    timing = "deepgram"  # an online voice: timed with the others (see machine.py)
    CLAUSE_PAUSE = 0.1
    SENTENCE_PAUSE = 0.25
    price = PRICE_PER_1000

    def __init__(self, voice_id: str, key: str, opener=urllib.request.urlopen, limit: float = DEFAULT_MONTHLY_LIMIT):
        name = voice_id.removeprefix(PREFIX)
        if name not in VOICES:
            raise ElevenLabsError(f"ElevenLabs has no voice named {name!r} in this app.")
        if not key.strip():
            raise ElevenLabsError("Add an ElevenLabs API key in Settings to use the ElevenLabs voices.")
        self.name = voice_id
        self._voice = VOICES[name][0]
        self._folder = name
        self._key = key.strip()
        self._open = opener
        self.characters = 0  # characters sent this run (what is charged)
        self.limit = limit  # US dollars a month
        self._before: list[str] = []  # the requests just before this one, so sentences flow on

    def _cached(self, text: str) -> Path:
        filed = f"{MODEL}\n{self._voice}\n{json.dumps(SETTINGS, sort_keys=True)}\n{text}"
        return cache_dir() / self._folder / f"{hashlib.sha256(filed.encode('utf-8')).hexdigest()[:24]}.wav"

    def _say(self, sentence: str) -> tuple[np.ndarray, int]:
        audio, rate = self._read(for_voice(sentence))
        return _trim_tail(audio, rate), rate

    def _read(self, text: str) -> tuple[np.ndarray, int]:
        """ElevenLabs' own reading of a sentence, kept from before or online."""
        if len(text) > MAX_CHARS:
            raise ElevenLabsError(f"A sentence is too long for ElevenLabs (over {MAX_CHARS:,} characters).")
        cached = self._cached(text)
        if cached.exists():
            self._before = []  # its request is long gone, so the next sentence starts afresh
            return sf.read(cached, dtype="float32")
        if self.characters + len(text) > PER_RUN_CHARS:
            raise ElevenLabsError(
                f"Stopped before paying: this video would send ElevenLabs over {PER_RUN_CHARS:,} characters, "
                "far more than even a full-length video needs. Nothing more was charged. Try an offline voice for this book."
            )
        if spent_dollars() + len(text) / 1000 * PRICE_PER_1000 > self.limit + 1e-9:
            raise ElevenLabsError(
                f"Stopped before paying: this month's ElevenLabs limit of ${self.limit:.2f} is reached "
                f"(${spent_dollars():.2f} spent). Raise it in Settings, or choose another voice."
            )
        body = {"text": text, "model_id": MODEL, "voice_settings": SETTINGS}
        if self._before:
            body["previous_request_ids"] = self._before[-3:]  # the most ElevenLabs accepts
        request = urllib.request.Request(
            f"{ENDPOINT}{self._voice}?output_format=pcm_{RATE}",
            data=json.dumps(body).encode("utf-8"),
            headers={"xi-api-key": self._key, "Content-Type": "application/json"},
            method="POST",
        )
        # Counted as spent before sending: if the answer is lost on the way
        # back, ElevenLabs may still have charged, so the limit stays safe.
        _add_usage(len(text))
        unreachable = "ElevenLabs could not be reached. Check the internet connection, or choose an offline voice."
        try:
            with self._open(request, timeout=90) as response:
                data = response.read()
                request_id = getattr(response, "headers", {}).get("request-id")
        except urllib.error.HTTPError as e:
            _add_usage(-len(text))  # refused: nothing was read, nothing charged
            raise ElevenLabsError(_explain(e.code, e.read().decode("utf-8", "replace"))) from None
        except urllib.error.URLError:
            _add_usage(-len(text))  # never reached ElevenLabs
            raise ElevenLabsError(unreachable) from None
        except OSError:
            raise ElevenLabsError(unreachable) from None
        self.characters += len(text)
        if len(data) < RATE // 5 or len(data) % 2:  # under a tenth of a second, or not 16-bit sound
            raise ElevenLabsError("ElevenLabs sent back something that is not audio. Try again in a moment.")
        audio = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768
        self._before = [*self._before, request_id][-3:] if request_id else []
        cached.parent.mkdir(parents=True, exist_ok=True)
        sf.write(cached, audio, RATE)
        return audio, RATE

    def speak(self, sentences: list[str], out_wav: Path, speed: float = 1.0) -> Narration:
        return join_sentences(sentences, self._say, out_wav, self.CLAUSE_PAUSE, self.SENTENCE_PAUSE)
