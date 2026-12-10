"""AI bookcase pictures for the opening, made with OpenAI's image model.

Only ever used for the bookcase behind the book, never for the book itself
(the cover is always the real one, see bookcase.py). Pictures are made only
when the person presses the button in Settings, then saved and reused for
every video, so making a video never costs anything.

Spending guards, all checked before a request is sent:
- the request is fixed: one picture, one size, "medium" quality, so each
  costs about the same small amount (COST_PER_PICTURE is set above it);
- at most MAX_PER_PRESS pictures per press and MAX_STORED kept in all;
- a monthly limit (Settings, $1 to start; 0 turns it off);
- nothing is retried automatically, and nothing runs on its own.
A request is counted as spent before it is sent (if the answer is lost on the
way back, OpenAI may still have charged) and taken off again only when
OpenAI refused it or could not be reached.
"""

from __future__ import annotations

import base64
import io
import json
import time
import uuid
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

from . import bookcase, paths

ENDPOINT = "https://api.openai.com/v1/images/generations"
MODEL = "gpt-image-2"
SIZE = "1024x1536"  # portrait, like the video
QUALITY = "medium"  # never "auto": auto may choose high, about four times the price
COST_PER_PICTURE = 0.06  # US dollars; OpenAI lists about $0.041 for this size and quality, plus the prompt
MAX_PER_PRESS = 4
MAX_STORED = 12
DEFAULT_MONTHLY_LIMIT = 1.00

LOOKS = [
    "a warm old library with dark oak shelves and soft lamp light",
    "a bright modern bookcase with pale wood shelves and daylight",
    "a cosy study with deep walnut shelves and evening light",
    "a quiet bookshop wall with painted shelves and gentle light",
]
RULES = (
    "Photograph, straight-on front view of a tall bookcase filling the whole frame, shelves full of "
    "hardback books seen by their plain spines, a little space on the middle shelf. "
    "No people, no hands, no faces, no animals, no text, no letters, no writing, no titles, no logos, "
    "no symbols, no religious objects or buildings, no flags. Realistic, calm, shallow depth of field."
)


class ImageGenError(ValueError):
    """A plain-language reason the pictures could not be made."""


# ---------- spending ----------

def _usage_file() -> Path:
    return paths.DATA / "imagegen-usage.json"


def _month() -> str:
    return date.today().strftime("%Y-%m")


def spent_this_month() -> float:
    try:
        return float(json.loads(_usage_file().read_text(encoding="utf-8")).get(_month(), 0.0))
    except (OSError, ValueError, AttributeError, TypeError):
        return 0.0


def _add(dollars: float) -> None:
    f = _usage_file()
    try:
        usage = json.loads(f.read_text(encoding="utf-8"))
        if not isinstance(usage, dict):
            usage = {}
    except (OSError, ValueError):
        usage = {}
    usage[_month()] = round(max(0.0, float(usage.get(_month(), 0.0)) + dollars), 4)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(usage, indent=1), encoding="utf-8")


def monthly_limit(settings: dict) -> float:
    try:
        return max(0.0, float(settings.get("imagegen_monthly_limit", DEFAULT_MONTHLY_LIMIT)))
    except (TypeError, ValueError):
        return DEFAULT_MONTHLY_LIMIT


def _explain(code: int, body: str) -> str:
    if code in (401, 403):
        return "OpenAI refused the API key. Check it in Settings."
    if code == 429:
        return "OpenAI is limiting requests, or the account has no credit left. Wait, or add credit at platform.openai.com."
    detail = ""
    try:
        detail = json.loads(body).get("error", {}).get("message", "")
    except (ValueError, AttributeError):
        pass
    if code == 400 and "safety" in detail.lower():
        return "OpenAI declined to make this picture. Nothing was charged; try again."
    return f"OpenAI could not make the picture ({code}{': ' + detail[:160] if detail else ''})."


# ---------- making pictures ----------

def make(count: int, key: str, limit: float, on_progress=lambda s: None, opener=urllib.request.urlopen) -> dict:
    """Makes up to `count` bookcase pictures. Stops before any request that
    would pass a limit. Returns what was made, the cost and why it stopped."""
    key = (key or "").strip()
    if not key:
        raise ImageGenError("Add an OpenAI API key in Settings to make bookcase pictures.")
    room = MAX_STORED - len(bookcase.pictures())
    if room <= 0:
        raise ImageGenError(f"There are already {MAX_STORED} bookcase pictures. Remove some to make new ones.")
    count = max(0, min(int(count), MAX_PER_PRESS, room))
    from PIL import Image

    folder = bookcase.pictures_dir()
    folder.mkdir(parents=True, exist_ok=True)
    made: list[str] = []
    stopped = None
    for n in range(count):
        if spent_this_month() + COST_PER_PICTURE > limit + 1e-9:
            stopped = (f"Stopped before paying: this month's limit for AI pictures is ${limit:.2f} "
                       f"(${spent_this_month():.2f} used). Raise it in Settings to make more.")
            break
        on_progress(f"Making bookcase picture {n + 1} of {count}")
        look = LOOKS[(len(bookcase.pictures()) + n) % len(LOOKS)]
        body = json.dumps({"model": MODEL, "prompt": f"{RULES} The look: {look}.", "size": SIZE,
                           "quality": QUALITY, "n": 1, "output_format": "jpeg"}).encode("utf-8")
        request = urllib.request.Request(ENDPOINT, data=body, method="POST", headers={
            "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
        _add(COST_PER_PICTURE)  # counted before sending (see the module note)
        try:
            with opener(request, timeout=240) as r:
                answer = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            _add(-COST_PER_PICTURE)  # refused: nothing made, nothing charged
            stopped = _explain(e.code, e.read().decode("utf-8", "replace"))
            break
        except urllib.error.URLError:
            _add(-COST_PER_PICTURE)  # never reached OpenAI
            stopped = "OpenAI could not be reached. Check the internet connection."
            break
        except (TimeoutError, OSError, ValueError):
            stopped = "OpenAI took too long to answer. It may still have charged for one picture; that is counted."
            break
        try:
            data = base64.b64decode(answer["data"][0]["b64_json"])
            with Image.open(io.BytesIO(data)) as im:
                pic = im.convert("RGB")
        except Exception:
            stopped = "OpenAI sent back something that is not a picture. It is counted as spent."
            break
        out = folder / f"ai-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}.jpg"  # never overwrites one already paid for
        pic.save(out, quality=92)
        made.append(str(out))
    if not made and stopped:
        raise ImageGenError(stopped)
    return {"made": made, "stopped": stopped, "spent": round(spent_this_month(), 2), "limit": limit,
            "pictures": [str(p) for p in bookcase.pictures()]}


def remove(name: str) -> list[str]:
    """Deletes one AI bookcase picture by file name (only from its own folder)."""
    target = bookcase.pictures_dir() / Path(name).name
    if target.suffix.lower() != ".jpg" or not target.is_file():
        raise ImageGenError("That bookcase picture was not found.")
    target.unlink()
    return [str(p) for p in bookcase.pictures()]
