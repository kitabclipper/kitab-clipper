"""Locations inside the portable app folder.

Everything resolves relative to the app root so the whole folder can be
copied to another laptop or a USB stick and keep working.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

DATA = ROOT / "data"
BOOKS = DATA / "books"
RENDERS = DATA / "renders"

KOKORO_MODEL = ROOT / "models" / "kokoro" / "kokoro-v1.0.int8.onnx"
KOKORO_VOICES = ROOT / "models" / "kokoro" / "voices-v1.0.bin"

FFMPEG = ROOT / "vendor" / "ffmpeg" / "ffmpeg.exe"
FFPROBE = ROOT / "vendor" / "ffmpeg" / "ffprobe.exe"
