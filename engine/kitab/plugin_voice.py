"""A slot for a better voice later, without changing the app.

Any text-to-speech program that can turn one line of text into a WAV file
can be added as a folder:

    data/voices/plugins/<name>/voice.json

    {
      "label": "Chatterbox, warm male",
      "command": ["C:/tts/chatterbox.exe", "--text-file", "{text_file}", "--out", "{out}"],
      "timeout": 120
    }

Placeholders: {text} (the sentence itself), {text_file} (a UTF-8 file holding
it, safer for long or quoted text) and {out} (the WAV to write). A relative
first word is found inside the plugin's own folder. The program runs once per
sentence, with no shell, so nothing in the book's text can run as a command.
The app joins the sentences, times the captions and fits the length exactly
as it does for the built-in voices.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

from . import paths
from .voice import Narration, for_voice, join_sentences

PREFIX = "plugin:"
RATE = 24000
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def folder() -> Path:
    return paths.DATA / "voices" / "plugins"


def _load(directory: Path) -> dict | None:
    try:
        spec = json.loads((directory / "voice.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    command = spec.get("command")
    if not isinstance(command, list) or not command or not all(isinstance(c, str) for c in command):
        return None
    if not any("{out}" in c for c in command):
        return None
    return spec


def available() -> list[dict]:
    """Voices for the app's list, one per valid plugin folder."""
    if not folder().is_dir():
        return []
    out = []
    for d in sorted(p for p in folder().iterdir() if p.is_dir()):
        spec = _load(d)
        if spec:
            out.append({"id": PREFIX + d.name, "label": str(spec.get("label") or d.name), "group": "plugin"})
    return out


class PluginVoice:
    CLAUSE_PAUSE = 0.1
    SENTENCE_PAUSE = 0.25

    def __init__(self, voice_id: str):
        name = voice_id.removeprefix(PREFIX)
        self.dir = folder() / name
        if "/" in name or "\\" in name or not self.dir.is_dir():
            raise ValueError(f"There is no voice plug-in named {name!r}.")
        spec = _load(self.dir)
        if spec is None:
            raise ValueError(f"The voice plug-in {name!r} has no usable voice.json.")
        self.name = voice_id
        self.command = spec["command"]
        self.timeout = float(spec.get("timeout", 120))
        self._said: dict[str, tuple[np.ndarray, int]] = {}

    def _program(self) -> str:
        first = Path(self.command[0])
        local = self.dir / first
        return str(local) if not first.is_absolute() and local.exists() else self.command[0]

    def _say(self, sentence: str) -> tuple[np.ndarray, int]:
        if sentence in self._said:
            return self._said[sentence]
        text = for_voice(sentence)
        with tempfile.TemporaryDirectory() as tmp:
            text_file, out = Path(tmp) / "line.txt", Path(tmp) / "line.wav"
            text_file.write_text(text, encoding="utf-8")
            fill = {"{text}": text, "{text_file}": str(text_file), "{out}": str(out)}
            args = [self._program()] + [_fill(a, fill) for a in self.command[1:]]
            try:
                result = subprocess.run(args, cwd=self.dir, capture_output=True, text=True,
                                        timeout=self.timeout, creationflags=_NO_WINDOW)
            except FileNotFoundError:
                raise ValueError(f"The voice plug-in's program was not found: {self.command[0]}") from None
            except subprocess.TimeoutExpired:
                raise ValueError("The voice plug-in took too long on one sentence.") from None
            if result.returncode != 0 or not out.exists():
                detail = (result.stderr or result.stdout).strip().splitlines()[-1:] or ["no WAV was written"]
                raise ValueError(f"The voice plug-in failed: {detail[0][:200]}")
            audio, rate = sf.read(out, dtype="float32")
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        if rate != RATE:
            audio, rate = _resample(audio, rate), RATE
        self._said[sentence] = (audio.astype(np.float32), rate)
        return self._said[sentence]

    def speak(self, sentences: list[str], out_wav: Path, speed: float = 1.0) -> Narration:
        # Plug-ins speak at their own pace; the length is fitted by dropping a
        # sentence or by the gentle speed-up the app applies afterwards.
        return join_sentences(sentences, self._say, out_wav, self.CLAUSE_PAUSE, self.SENTENCE_PAUSE)


def _fill(arg: str, fill: dict[str, str]) -> str:
    for key, value in fill.items():
        arg = arg.replace(key, value)
    return arg


def _resample(audio: np.ndarray, rate: int) -> np.ndarray:
    n = int(round(len(audio) * RATE / rate))
    return np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(np.float32)
