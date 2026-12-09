"""CLIP, offline: one number list ("embedding") per picture and per sentence.

Pictures and sentences that mean similar things get similar embeddings, so
a sentence about a mosque at dawn lands near a photo of one. Used to pick
stock pictures that fit what is being read, to tag pictures, and to keep
people out of the built-in pack.

Model: Xenova/clip-vit-base-patch32, quantised ONNX, in vendor/clip.
The word splitter below is CLIP's own byte-pair encoding, written out here
so no extra package is needed (some have no Windows ARM64 build).
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

from . import paths

CLIP_DIR = paths.ROOT / "vendor" / "clip"
VISION = CLIP_DIR / "vision_model_quantized.onnx"
TEXT = CLIP_DIR / "text_model_quantized.onnx"

SIZE = 224
MEAN = np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32)
STD = np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32)
CONTEXT = 77
START, END = 49406, 49407


def available() -> bool:
    return VISION.is_file() and TEXT.is_file() and (CLIP_DIR / "vocab.json").is_file()


# ---------- word splitter (CLIP byte-pair encoding) ----------

def _bytes_to_unicode() -> dict[int, str]:
    keep = list(range(ord("!"), ord("~") + 1)) + list(range(ord("¡"), ord("¬") + 1)) + list(range(ord("®"), ord("ÿ") + 1))
    chars = keep[:]
    n = 0
    for b in range(256):
        if b not in keep:
            keep.append(b)
            chars.append(256 + n)
            n += 1
    return dict(zip(keep, map(chr, chars)))


_WORDS = re.compile(r"'s|'t|'re|'ve|'m|'ll|'d|[^\W\d_]+|\d|[^\s\w]+", re.IGNORECASE)


class _Tokenizer:
    def __init__(self) -> None:
        self.vocab: dict[str, int] = json.loads((CLIP_DIR / "vocab.json").read_text(encoding="utf-8"))
        lines = (CLIP_DIR / "merges.txt").read_text(encoding="utf-8").splitlines()[1:]
        self.ranks = {tuple(line.split()): i for i, line in enumerate(lines) if line and len(line.split()) == 2}
        self.byte_map = _bytes_to_unicode()
        self.cache: dict[str, list[str]] = {}

    def _bpe(self, word: str) -> list[str]:
        if word in self.cache:
            return self.cache[word]
        parts = list(word[:-1]) + [word[-1] + "</w>"]
        while len(parts) > 1:
            pairs = {(parts[i], parts[i + 1]) for i in range(len(parts) - 1)}
            best = min(pairs, key=lambda p: self.ranks.get(p, float("inf")))
            if best not in self.ranks:
                break
            merged, i = [], 0
            while i < len(parts):
                if i < len(parts) - 1 and (parts[i], parts[i + 1]) == best:
                    merged.append(parts[i] + parts[i + 1])
                    i += 2
                else:
                    merged.append(parts[i])
                    i += 1
            parts = merged
        self.cache[word] = parts
        return parts

    def encode(self, text: str) -> list[int]:
        text = " ".join(text.lower().split())
        ids = [START]
        for word in _WORDS.findall(text):
            mapped = "".join(self.byte_map[b] for b in word.encode("utf-8"))
            ids += [self.vocab[p] for p in self._bpe(mapped) if p in self.vocab]
        return ids[: CONTEXT - 1] + [END]


# ---------- models ----------

@lru_cache(maxsize=1)
def _sessions():
    import onnxruntime as ort

    opts = ort.SessionOptions()
    opts.log_severity_level = 3
    vision = ort.InferenceSession(str(VISION), opts, providers=["CPUExecutionProvider"])
    text = ort.InferenceSession(str(TEXT), opts, providers=["CPUExecutionProvider"])
    return vision, text, _Tokenizer()


def _normalise(v: np.ndarray) -> np.ndarray:
    return v / np.linalg.norm(v, axis=-1, keepdims=True)


def _pixels(source: "Path | Image.Image") -> np.ndarray:
    if isinstance(source, Image.Image):
        return _prepare(source.convert("RGB"))
    with Image.open(source) as im:
        return _prepare(im.convert("RGB"))


def _prepare(im: Image.Image) -> np.ndarray:
    """CLIP's input: shortest side to 224, centre square, normalised."""
    w, h = im.size
    scale = SIZE / min(w, h)
    im = im.resize((max(SIZE, round(w * scale)), max(SIZE, round(h * scale))), Image.BICUBIC)
    w, h = im.size
    left, top = (w - SIZE) // 2, (h - SIZE) // 2
    im = im.crop((left, top, left + SIZE, top + SIZE))
    arr = (np.asarray(im, dtype=np.float32) / 255.0 - MEAN) / STD
    return arr.transpose(2, 0, 1)


def embed_images(files: "list[Path] | list[Image.Image]", batch: int = 16) -> np.ndarray:
    vision, _, _ = _sessions()
    name = vision.get_inputs()[0].name
    out = []
    for i in range(0, len(files), batch):
        pixels = np.stack([_pixels(f) for f in files[i : i + batch]])
        out.append(vision.run(None, {name: pixels})[0])
    return _normalise(np.concatenate(out)) if out else np.zeros((0, 512), np.float32)


def embed_texts(texts: list[str]) -> np.ndarray:
    _, text_model, tok = _sessions()
    inputs = {i.name for i in text_model.get_inputs()}
    out = []
    for t in texts:
        ids = np.array([tok.encode(t)], dtype=np.int64)
        feed = {"input_ids": ids}
        if "attention_mask" in inputs:
            feed["attention_mask"] = np.ones_like(ids)
        out.append(text_model.run(None, feed)[0][0])
    return _normalise(np.stack(out)) if out else np.zeros((0, 512), np.float32)


def zero_shot(image_vecs: np.ndarray, labels: list[str], template: str = "a photo of {}.") -> np.ndarray:
    """Probability of each label for each picture (CLIP's usual temperature)."""
    text_vecs = embed_texts([template.format(label) for label in labels])
    logits = 100.0 * image_vecs @ text_vecs.T
    logits -= logits.max(axis=1, keepdims=True)
    probs = np.exp(logits)
    return probs / probs.sum(axis=1, keepdims=True)
