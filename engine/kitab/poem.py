"""A poem (or any recitation) playing quietly behind the voice.

The person adds one recording. Each video starts it at a different line,
picked at random from the pauses in the recording, so it never comes in
halfway through a word. It is kept well under the voice, whatever the
loudness of either recording.

The recording stays in the data folder: it is never packed into the installer.
"""

from __future__ import annotations

import json
import random
import shutil
import subprocess
from pathlib import Path

import numpy as np

from . import paths

RATE = 44100
# How far under the voice the poem sits, in decibels.
LEVELS = {"quiet": 26.0, "low": 20.0, "medium": 15.0}
DEFAULT_LEVEL = "low"
FADE_IN, FADE_OUT = 1.2, 2.0
MIN_SECONDS = 5.0
MAX_SECONDS = 30 * 60
FRAME = 0.05
MIN_PAUSE = 0.6

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _folder() -> Path:
    return paths.DATA / "poem"


def _audio() -> Path:
    return _folder() / "poem.flac"


def _note() -> Path:
    return _folder() / "poem.json"


def status() -> dict:
    """{"name", "seconds", "path", "lines"} for the saved recording, or {}."""
    try:
        note = json.loads(_note().read_text(encoding="utf-8"))
        if _audio().is_file():
            return {"name": note["name"], "seconds": note["seconds"], "lines": len(note["starts"]), "path": str(_audio())}
    except (OSError, ValueError, KeyError):
        pass
    return {}


def _decode(source: Path, most: float | None = None) -> np.ndarray:
    limit = ["-t", str(most)] if most else []
    r = subprocess.run([str(paths.FFMPEG), "-hide_banner", "-loglevel", "error", "-i", str(source), *limit, "-vn",
                        "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"], capture_output=True, creationflags=_NO_WINDOW)
    if r.returncode != 0 or not r.stdout:
        raise ValueError("That file has no sound Kitab Clipper can read. Try an MP3, M4A, WAV, MP4 or MOV.")
    return np.frombuffer(r.stdout, dtype="<f4")


def _loudness(sound: np.ndarray) -> np.ndarray:
    n = int(RATE * FRAME)
    whole = sound[: len(sound) // n * n].reshape(-1, n)
    return np.sqrt((whole ** 2).mean(axis=1) + 1e-12)


def _level(sound: np.ndarray) -> float:
    """Loudness while someone is speaking or reciting, with the pauses left out."""
    frames = _loudness(sound)
    if not len(frames) or frames.max() < 1e-4:
        return 0.0
    return float(np.sqrt((frames[frames > frames.max() * 0.08] ** 2).mean()))


def line_starts(sound: np.ndarray) -> list[float]:
    """Where lines begin: the end of each pause, in seconds."""
    frames = _loudness(sound)
    if not len(frames):
        return [0.0]
    quiet = frames < max(np.percentile(frames, 95) * 0.12, 1e-4)
    starts, run = [], 0
    for k, q in enumerate(quiet):
        if q:
            run += 1
            continue
        if run * FRAME >= MIN_PAUSE or not starts:
            starts.append(round(max(0.0, k * FRAME - 0.1), 2))
        run = 0
    return starts or [0.0]


def save(source: Path) -> dict:
    """Keep a copy of the recording's sound (a video's picture is dropped)."""
    import soundfile as sf

    sound = _decode(Path(source), MAX_SECONDS)
    seconds = len(sound) / RATE
    if seconds < MIN_SECONDS:
        raise ValueError(f"That recording is only {seconds:.0f} seconds long. Use one of at least {MIN_SECONDS:.0f} seconds.")
    if _level(sound) == 0.0:
        raise ValueError("That recording is silent.")
    _folder().mkdir(parents=True, exist_ok=True)
    fresh = _folder() / "new.flac"
    sf.write(fresh, np.clip(sound, -1, 1), RATE)
    fresh.replace(_audio())
    _note().write_text(json.dumps({"name": Path(source).name, "seconds": round(seconds, 1),
                                   "starts": line_starts(sound)}, ensure_ascii=False), encoding="utf-8")
    return status()


def remove() -> dict:
    shutil.rmtree(_folder(), ignore_errors=True)
    return status()


def choose_start(starts: list[float], seconds: float, needed: float, rng=random) -> float:
    """A random line, from those with enough poem after them when there are any."""
    roomy = [s for s in starts if s + needed <= seconds]
    return rng.choice(roomy or starts)


def bed(poem: np.ndarray, start: float, count: int) -> np.ndarray:
    """`count` samples of the poem from `start`, going round again if it ends, faded in and out."""
    at = int(start * RATE)
    out = np.take(poem, np.arange(at, at + count), mode="wrap").astype("float32")
    a, b = min(int(FADE_IN * RATE), count // 3), min(int(FADE_OUT * RATE), count // 3)
    out[:a] *= np.linspace(0, 1, a, dtype="float32")
    if b:
        out[-b:] *= np.linspace(1, 0, b, dtype="float32")
    return out


def mix(voice: np.ndarray, poem: np.ndarray, start: float, level: str = DEFAULT_LEVEL) -> np.ndarray:
    """The voice untouched, with the poem LEVELS[level] decibels under it."""
    under = bed(poem, start, len(voice))
    loud, own = _level(voice), _level(poem)
    if not own:
        return voice
    target = (loud or 0.1) * 10 ** (-LEVELS[level] / 20)
    return np.clip(voice + under * (target / own), -1.0, 1.0)


def add_to_video(video: Path, level: str = DEFAULT_LEVEL, rng=random) -> float:
    """Mix the poem into a finished video. The picture is copied, not made
    again. Returns where in the poem it started, in seconds."""
    if level not in LEVELS:
        raise ValueError(f"The poem's volume must be one of {tuple(LEVELS)}.")
    if not status():
        raise ValueError("Add the poem's recording first, under Sound.")
    note = json.loads(_note().read_text(encoding="utf-8"))
    voice, poem = _decode(video), _decode(_audio())
    start = choose_start(note["starts"], len(poem) / RATE, len(voice) / RATE, rng)
    sound = mix(voice, poem, start, level)
    done = video.with_name(video.stem + "-poem.mp4")
    r = subprocess.run([str(paths.FFMPEG), "-y", "-hide_banner", "-loglevel", "error", "-i", str(video),
                        "-f", "f32le", "-ar", str(RATE), "-ac", "1", "-i", "-", "-map", "0:v", "-map", "1:a",
                        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(done)],
                       input=sound.astype("<f4").tobytes(), capture_output=True, creationflags=_NO_WINDOW)
    if r.returncode != 0:
        done.unlink(missing_ok=True)
        raise RuntimeError("The poem could not be mixed in: " + r.stderr.decode(errors="replace").strip()[-300:])
    done.replace(video)
    return start
