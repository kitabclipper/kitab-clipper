"""Fitting the work to the computer: how many jobs to run at once on a small
laptop, and how long a video is likely to take on this one.

The estimate learns. Each finished video records how long its parts took, and
the next estimate uses that. Until then it is a first guess.
"""

from __future__ import annotations

import ctypes
import json
import os
import statistics

from . import paths

SMALL_GB = 9.0  # an "8 GB" laptop reports a little under 8
KEEP = 8        # timings remembered for each kind of video

# Seconds of work for each second of video, measured on a 12-thread laptop.
GUESS = {"voice": 0.35, "cover": 0.5, "cover+library": 1.2, "behind": 0.6, "scenes": 0.7, "scenes+library": 1.2,
         "tablescenes": 1.2, "table": 2.0}
GUESS_THREADS = 12


def ram_gb() -> float:
    try:
        class Status(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                (n, ctypes.c_ulonglong) for n in ("total", "free", "page", "page_free", "virtual", "virtual_free", "extended")]

        s = Status()
        s.length = ctypes.sizeof(Status)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)):
            return s.total / 2 ** 30
    except (AttributeError, OSError):
        pass
    return 16.0


def threads() -> int:
    return os.cpu_count() or 2


def small() -> bool:
    return ram_gb() < SMALL_GB


def workers() -> int:
    """How many On a table pieces to draw at once. Each holds full-size frames."""
    return max(1, min(2 if small() else 4, threads() // 2))


def ffmpeg_limits() -> list[str]:
    """Fewer frames held in memory at once on a small laptop."""
    return ["-filter_threads", "2", "-filter_complex_threads", "2"] if small() else []


def encoder_limits() -> list[str]:
    return ["-threads", str(min(4, threads()))] if small() else []


def stay_responsive() -> None:
    """Let other programs go first, so the laptop stays usable meanwhile.
    FFmpeg inherits this."""
    try:
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.SetPriorityClass(ctypes.c_void_p(k.GetCurrentProcess()), 0x00004000)  # below normal
    except (AttributeError, OSError):
        pass


def free_models() -> None:
    """Drop the voice and picture-matching models before the drawing starts."""
    import gc

    from . import clip, voice

    voice._KOKORO = None
    clip._sessions.cache_clear()
    gc.collect()


# ---------- how long it takes ----------

def _file():
    return paths.DATA / "timings.json"


def _load() -> dict:
    try:
        found = json.loads(_file().read_text(encoding="utf-8"))
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def record(kind: str, work: float, video: float) -> None:
    """`work` seconds were spent on this part of a `video`-second video."""
    if video <= 1 or work <= 0:
        return
    data = _load()
    data[kind] = [*data.get(kind, []), round(work / video, 4)][-KEEP:]
    try:
        _file().parent.mkdir(parents=True, exist_ok=True)
        _file().write_text(json.dumps(data), encoding="utf-8")
    except OSError:
        pass  # only an estimate: never stop a video for it


def picture_kind(layout: str, background: str) -> str:
    return f"{layout}+library" if background == "library" else layout


def estimate(video: float, layout: str, background: str = "blur", voice: str = "voice") -> dict:
    """{"seconds", "learned"}: how long a `video`-second video should take."""
    data = _load()
    slower = max(1.0, (GUESS_THREADS / max(1, threads())) ** 0.9)
    total, learned = 4.0, True
    for kind, base in ((voice, "voice"), (picture_kind(layout, background), layout)):
        if voice == "none" and base == "voice":
            continue
        past = data.get(kind)
        if not past:
            learned = False
        rate = statistics.median(past) if past else GUESS.get(kind, GUESS.get(base, 1.0)) * slower
        total += rate * video
    return {"seconds": round(total), "learned": learned}
