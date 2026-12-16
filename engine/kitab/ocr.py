"""Read text from a picture (a back cover's blurb), offline.

Uses the text recognition built into Windows 10 and 11 (Windows.Media.Ocr),
reached through Windows PowerShell, so nothing extra is downloaded. Which
languages it reads depends on the language packs installed in Windows
Settings; English comes with an English Windows.

The text only ever goes into the form for the person to check; it is never
put straight into a book.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

# Windows OCR reads up to this size; bigger pictures are scaled down first.
_MAX_SIDE = 2600

_SCRIPT = Path(__file__).with_name("data") / "ocr.ps1"

_LANG_TAGS = {"en": "en-US", "ar": "ar", "ur": "ur", "fa": "fa", "es": "es-ES", "fr": "fr-FR", "de": "de-DE"}


class OcrError(Exception):
    pass


def languages() -> list[str]:
    """Language tags Windows can read on this computer."""
    script = (
        "$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime];"
        "[Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages | ForEach-Object { $_.LanguageTag }"
    )
    out = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                         capture_output=True, text=True, timeout=30, creationflags=_NO_WINDOW)
    return [line.strip() for line in out.stdout.splitlines() if line.strip()]


_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _readable_copy(picture: Path, work: Path) -> Path:
    """A grey copy sized for reading (the book's own file is never changed).
    Windows refuses very large pictures, and reads small print better at
    twice the size: on a photo of a back cover, doubling fixed words like
    "delay" and "Parts" that it misread at the store's 760 pixels."""
    from PIL import Image, ImageOps

    with Image.open(picture) as im:
        im = ImageOps.exif_transpose(im).convert("L")
        if max(im.size) < _MAX_SIDE / 2:
            im = im.resize((im.width * 2, im.height * 2), Image.Resampling.LANCZOS)
        im.thumbnail((_MAX_SIDE, _MAX_SIDE))
        work.mkdir(parents=True, exist_ok=True)
        out = work / "ocr-input.png"
        im.save(out)
        return out


def read_text(picture: Path, language: str = "en", work: Path | None = None) -> dict:
    """{"text": the blurb as paragraphs, "language": what Windows read it as}."""
    data = read_lines(picture, language, work)
    return {"text": tidy(data["lines"]), "language": data["language"]}


def read_lines(picture: Path, language: str = "en", work: Path | None = None) -> dict:
    """{"lines": [{"text", "top", "height"}, ...] as printed, "language"}."""
    from . import paths

    src = _readable_copy(picture, work or paths.DATA / "incoming")
    import os

    # Passed by environment, so a path with spaces or quotes never needs escaping.
    env = {**os.environ, "KC_OCR_FILE": str(src.resolve()), "KC_OCR_LANG": _LANG_TAGS.get(language, "")}
    try:
        out = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(_SCRIPT)],
            capture_output=True, timeout=90, creationflags=_NO_WINDOW, env=env,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        raise OcrError(f"Text recognition did not run: {e}") from None
    if out.returncode != 0:
        raise OcrError("Windows could not read text from this picture.")
    data = json.loads(out.stdout.decode("utf-8-sig"))
    lines = data.get("lines") or []
    if isinstance(lines, dict):
        lines = [lines]
    return {"lines": lines, "language": data.get("language", "")}


_WEB = re.compile(r"(www\.|https?://|\.(org|com|net|us)\b)", re.I)


def tidy(lines: list[dict]) -> str:
    """Join printed lines back into paragraphs.

    A back cover puts the blurb in short lines; a bigger gap between lines
    starts a new paragraph. The big title at the top and web addresses at
    the bottom are left out: they are not the blurb.
    """
    lines = [l for l in lines if str(l.get("text", "")).strip()]
    if not lines:
        return ""
    heights = sorted(float(l.get("height") or 0) for l in lines)
    body = heights[len(heights) // 2] or 1.0  # the typical text size
    kept = [l for l in lines if float(l.get("height") or 0) < body * 1.6 and not _WEB.search(l["text"])]
    paragraphs, current, last_top = [], "", None
    for l in kept:
        top = float(l.get("top") or 0)
        if last_top is not None and top - last_top > body * 2.2 and current:
            paragraphs.append(current)
            current = ""
        text = l["text"].strip()
        if current.endswith("-") and text[:1].islower():
            current = current[:-1] + text  # a word broken across lines
        else:
            current = f"{current} {text}".strip()
        last_top = top
    if current:
        paragraphs.append(current)
    return unstick_honorifics("\n\n".join(paragraphs))


# Printed books set honorifics as small raised letters after a name
# (Messiah with a small "as"); Windows reads them as part of the word, giving
# "Messiahas". After these names, which the books honour, such an ending can
# only be an honorific, so the brackets are put back: "Messiah(as)".
_HONOURED = (
    r"Messiah|Ma['’]ud|Muhammad|Prophet|Ahmad|Masih|Khalifa|Khalifatul|Musleh|Mahmud|Nuruddin|"
    r"Jesus|Moses|Abraham|Noah|Adam|Joseph|David|Solomon|Mary|Abu Bakr|Umar|Uthman|(?<=Hazrat )Ali|Aisha|Khadija|Fatima|God|Allah"
)
_STUCK = re.compile(rf"\b({_HONOURED})(['’]s)?(sa|saw|as|ra|rh|aba|swt)\b")


def unstick_honorifics(text: str) -> str:
    return _STUCK.sub(lambda m: f"{m[1]}{m[2] or ''}({m[3]})", text)
