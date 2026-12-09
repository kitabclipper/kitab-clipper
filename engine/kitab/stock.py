"""Stock pictures: the built-in pack plus the person's own.

Built-in pack: stock/pack, CC0 or public domain only, each picture's
licence and source in stock/pack/stock.json (see tools/build_stock_pack.py).
Own pictures: data/stock, copied in byte for byte when added in the app.

Pictures are chosen per scene by meaning: CLIP compares each scene's
sentence with every picture. Without the model, the words of the sentence
are compared with each picture's tags instead.

Stock pictures may be cropped and moved slowly in the video. Book covers
never are; they are not stock pictures and never pass through here.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
import shutil
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
from PIL import Image

from . import clip, paths

PACK_DIR = paths.ROOT / "stock" / "pack"
OWN_DIR = paths.DATA / "stock"
# Pictures the person held back after looking at them: never used in a
# video, still listed so they can be put back. The files stay untouched.
HELD_BACK = OWN_DIR / "held-back.json"
_FORMATS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}

# Labels for tagging the person's own pictures.
SCENES = [
    "mosque", "inside of a mosque", "minaret", "dome", "islamic architecture", "geometric pattern",
    "decorated tiles", "arch", "desert", "sand dunes", "oasis", "mountains", "starry night sky",
    "sunrise", "sunset", "clouds", "sea", "river", "forest", "flowers", "garden", "trees", "palm trees",
    "old books", "library", "lantern", "candle light", "landscape", "moon", "lake",
    "war", "fighter jet", "warship", "tank", "ruins", "explosion", "dove", "science", "microscope",
    "galaxy", "planet earth", "storm", "flood", "volcano", "fire", "coins", "justice", "government building",
    "hourglass", "clock", "globe", "telescope", "factory", "technology", "train", "ship", "wheat", "bread",
    "birds", "horse", "seedling", "rain", "prayer beads", "prayer rug", "pen",
    "people", "city", "food", "animals",
]

# Own pictures were added on purpose, so they win close calls.
OWN_BONUS = 0.015

# CLIP compares the overall feel of a sentence with a picture, so one strong
# word ("war") can be drowned out by a religious sentence around it. When a
# scene's words name one of these subjects, pictures from the matching
# topics get a clear lead. Some topics are also held back unless named:
# a mushroom cloud is the atomic bomb, not war in general.
TOPIC_HINTS = [
    (r"\b(wars?|warfare|battles?|armies|army|soldiers?|military|invasion|troops|enemy|enemies|weapons?|fought|fighting)\b",
     {"army tank", "fighter jet", "warship", "military aircraft", "barbed wire"}),
    (r"\b(atom(ic)?|nuclear|hiroshima|nagasaki|bomb(s|ing|ed)?)\b", {"nuclear explosion"}),
    (r"\b(kings?|queens?|tsars?|czars?|emperors?|empires?|kingdoms?|government|rulers?|parliament)\b",
     {"parliament building"}),
    (r"\b(science|scientists?|scientific|research|experiments?|laborator(y|ies))\b",
     {"laboratory", "microscope", "telescope", "bacteria microscopy"}),
    (r"\b(stars?|universe|cosmos|heavens|galax(y|ies)|planets?|astronom\w*)\b",
     {"galaxy", "night sky stars", "earth from space", "telescope"}),
    (r"\b(earthquakes?)\b", {"earthquake damage"}),
    (r"\b(floods?|deluge)\b", {"flood"}),
    (r"\b(plagues?|diseases?|epidemics?|illness|germs?)\b", {"bacteria microscopy", "microscope"}),
    (r"\b(hourglass|clocks?|passage of time|time passes|time is running out)\b", {"hourglass", "old clock"}),
    (r"\b(peace|peaceful)\b", {"white dove", "olive branch"}),
    (r"\b(books?|knowledge|learning|scholars?|writings?)\b", {"old books", "library books"}),
    (r"\b(harvest|crops?|farm(ers?|ing)?|bread|hunger|famine)\b", {"wheat field", "bread"}),
    (r"\b(railways?|trains?)\b", {"steam train"}),
    (r"\b(ships?|sea|ocean|voyage|sail(ed|ing)?)\b", {"ship at sea", "sea waves", "warship"}),
]
HINT_BONUS = 0.04
TOPIC_REPEAT = 0.012  # per earlier use of the same topic in one video
ONLY_WHEN_NAMED = {"nuclear explosion"}


def _hint_bonus(texts: list[str], pictures: list["Picture"]) -> "np.ndarray":
    """Per scene, a bonus for pictures whose topic the scene's words name, and
    a penalty for topics that are only used when named."""
    import re as _re

    out = np.zeros((len(texts), len(pictures)), np.float32)
    for r, text in enumerate(texts):
        named: set[str] = set()
        for pattern, topics in TOPIC_HINTS:
            if _re.search(pattern, text, _re.IGNORECASE):
                named |= topics
        for c, p in enumerate(pictures):
            if p.topic in named:
                out[r, c] += HINT_BONUS
            elif p.topic in ONLY_WHEN_NAMED:
                out[r, c] -= 1.0
    return out


@dataclass(frozen=True)
class Picture:
    id: str          # "pack/001.jpg" or "own/3f2a....jpg"
    origin: str      # "pack" or "own"
    file: str
    tags: tuple[str, ...]
    title: str = ""
    creator: str = ""
    license: str = ""
    license_url: str = ""
    source: str = ""
    held_back: bool = False
    topic: str = ""  # the search it came from, e.g. "army tank"; empty for own pictures

    @property
    def path(self) -> Path:
        return (PACK_DIR if self.origin == "pack" else OWN_DIR) / self.file

    def to_json(self) -> dict:
        from .thumbs import thumb

        # The pack ships its previews (stock/pack/thumbs); own pictures get one on first listing.
        ready = PACK_DIR / "thumbs" / (Path(self.file).stem + ".jpg") if self.origin == "pack" else None
        try:
            small = str(thumb(self.path, ready))
        except OSError:
            small = str(self.path)
        return {**asdict(self), "tags": list(self.tags), "path": str(self.path), "thumb": small}


# ---------- library ----------

def _manifest(folder: Path) -> list[dict]:
    f = folder / "stock.json"
    return json.loads(f.read_text(encoding="utf-8")).get("pictures", []) if f.exists() else []


def _save_manifest(folder: Path, pictures: list[dict]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "stock.json").write_text(json.dumps({"pictures": pictures}, indent=1, ensure_ascii=False), encoding="utf-8")


def _held_back() -> set[str]:
    if not HELD_BACK.exists():
        return set()
    return set(json.loads(HELD_BACK.read_text(encoding="utf-8")).get("held_back", []))


def library(include_held_back: bool = False) -> list[Picture]:
    """Pictures videos may use; with include_held_back, every picture for review."""
    held = _held_back()
    out = []
    for origin, folder in (("own", OWN_DIR), ("pack", PACK_DIR)):
        for p in _manifest(folder):
            pid = f"{origin}/{p['file']}"
            if (folder / p["file"]).is_file() and (include_held_back or pid not in held):
                out.append(Picture(
                    id=pid, origin=origin, file=p["file"], tags=tuple(p.get("tags", ())), topic=p.get("query", ""),
                    title=p.get("title", ""), creator=p.get("creator", ""), license=p.get("license", ""),
                    license_url=p.get("license_url", ""), source=p.get("source", ""),
                    held_back=pid in held,
                ))
    return out


def set_held_back(picture_id: str, held: bool) -> None:
    if picture_id not in {p.id for p in library(include_held_back=True)}:
        raise ValueError("That picture is not in Kitab Clipper any more.")
    ids = _held_back()
    ids = ids | {picture_id} if held else ids - {picture_id}
    OWN_DIR.mkdir(parents=True, exist_ok=True)
    HELD_BACK.write_text(json.dumps({"held_back": sorted(ids)}, indent=1), encoding="utf-8")


def _filename_words(path: Path) -> list[str]:
    words = re.findall(r"[^\W\d_]{3,}", path.stem.lower())
    return [w for w in words if w not in {"img", "image", "photo", "pxl", "dsc", "copy", "final", "edited"}][:5]


def add_own(files: list[Path]) -> tuple[list[Picture], list[str]]:
    """Copy pictures into data/stock. Returns the new pictures and any problems."""
    entries = _manifest(OWN_DIR)
    known = {e["sha256"] for e in entries}
    OWN_DIR.mkdir(parents=True, exist_ok=True)
    added, problems = [], []
    for src in files:
        try:
            data = src.read_bytes()
            from io import BytesIO
            with Image.open(BytesIO(data)) as im:
                fmt, size = im.format, im.size
                im.verify()
        except Exception:
            problems.append(f"{src.name} is not a picture Kitab Clipper can open.")
            continue
        if fmt not in _FORMATS:
            problems.append(f"{src.name} is a {fmt} file; use JPEG, PNG or WebP.")
            continue
        if min(size) < 600:
            problems.append(f"{src.name} is only {size[0]}×{size[1]}; it would look blurry full screen. Use one at least 600 pixels on each side.")
            continue
        digest = hashlib.sha256(data).hexdigest()
        if digest in known:
            problems.append(f"{src.name} is already in your pictures.")
            continue
        name = f"{digest[:16]}{_FORMATS[fmt]}"
        (OWN_DIR / name).write_bytes(data)
        known.add(digest)
        entries.append({"file": name, "sha256": digest, "tags": _filename_words(src), "title": src.stem, "license": "own"})
        added.append(name)

    if added and clip.available():
        new = [e for e in entries if e["file"] in added]
        probs = clip.zero_shot(clip.embed_images([OWN_DIR / e["file"] for e in new]), SCENES)
        for e, p in zip(new, probs):
            top = [SCENES[i] for i in np.argsort(p)[::-1][:3] if p[i] > 0.05]
            e["tags"] = list(dict.fromkeys(top + e["tags"]))
    _save_manifest(OWN_DIR, entries)
    pics = {p.file: p for p in library() if p.origin == "own"}
    return [pics[n] for n in added if n in pics], problems


def remove_own(picture_id: str) -> None:
    origin, _, name = picture_id.partition("/")
    if origin != "own":
        raise ValueError("Built-in pictures cannot be removed, only your own.")
    entries = _manifest(OWN_DIR)
    _save_manifest(OWN_DIR, [e for e in entries if e["file"] != name])
    (OWN_DIR / name).unlink(missing_ok=True)


def set_tags(picture_id: str, tags: list[str]) -> None:
    origin, _, name = picture_id.partition("/")
    if origin != "own":
        raise ValueError("Only your own pictures can be retagged.")
    entries = _manifest(OWN_DIR)
    for e in entries:
        if e["file"] == name:
            e["tags"] = [t.strip().lower() for t in tags if t.strip()][:12]
    _save_manifest(OWN_DIR, entries)


# ---------- matching ----------

def _vectors(pictures: list[Picture]) -> np.ndarray:
    """CLIP vectors for the pictures, cached next to each manifest."""
    out = np.zeros((len(pictures), 512), np.float32)
    for origin, folder in (("own", OWN_DIR), ("pack", PACK_DIR)):
        idx = [i for i, p in enumerate(pictures) if p.origin == origin]
        if not idx:
            continue
        cache_file = folder / "index.npz"
        cache: dict[str, np.ndarray] = {}
        if cache_file.exists():
            with np.load(cache_file) as z:
                cache = dict(zip(z["files"].tolist(), z["vecs"]))
        missing = [pictures[i] for i in idx if pictures[i].file not in cache]
        if missing:
            for p, v in zip(missing, clip.embed_images([p.path for p in missing])):
                cache[p.file] = v
            files = sorted(cache)
            np.savez(cache_file, files=np.array(files), vecs=np.stack([cache[f] for f in files]))
        for i in idx:
            out[i] = cache[pictures[i].file]
    return out


def _word_scores(texts: list[str], pictures: list[Picture]) -> np.ndarray:
    words = [set(re.findall(r"[a-z]{4,}", t.lower())) for t in texts]
    tags = [set(re.findall(r"[a-z]{4,}", " ".join(p.tags).lower())) for p in pictures]
    return np.array([[len(w & t) * 0.1 for t in tags] for w in words], np.float32)


def sentence_weight(scores: np.ndarray) -> float:
    """How much one sentence's own words decide its picture (0 to 1); the
    rest comes from the whole blurb.

    `scores` is that sentence's CLIP similarity to every picture in the
    library. Measured on the current pack: a sentence whose subject has
    matching pictures ("a storm at sea") has top 0.273, mean 0.199, std
    0.023; one with no matching pictures yet ("the First World War") is
    flat: top 0.250, mean 0.213, std 0.012.
    """
    # How far the best picture stands above the average one. Measured in plain
    # similarity, not in spreads: (top - mean) / std is about 3 for both the
    # storm and the war sentence, so it cannot tell them apart; the raw gap
    # (0.074 against 0.037) can. A gap of 0.03 or less leans on the whole
    # book; 0.08 or more trusts the sentence. The book always keeps some say.
    gap = float(scores.max() - scores.mean())
    return float(np.clip(0.4 + (gap - 0.03) * 10, 0.4, 0.9))


def pick(texts: list[str], context: str, seed: str) -> list[Picture]:
    """One picture per scene text, none repeated while there are enough.

    Each scene is matched on its own sentence, blended with the whole
    book (context) so pictures stay in one mood. The seed makes the same
    book and length get the same pictures every time.
    """
    pictures = library()
    if not pictures or not texts:
        return []
    rng = random.Random(seed)
    if clip.available():
        vecs = _vectors(pictures)
        text_vecs = clip.embed_texts([*texts, context])
        own = text_vecs[:-1] @ vecs.T       # each sentence against each picture
        whole = text_vecs[-1] @ vecs.T      # the whole blurb against each picture
        weights = np.array([sentence_weight(row) for row in own], np.float32)[:, None]
        scores = weights * own + (1 - weights) * whole[None, :]
    else:
        scores = _word_scores(texts, pictures)
    scores = scores + np.array([OWN_BONUS if p.origin == "own" else 0.0 for p in pictures], np.float32)
    scores = scores + _hint_bonus(texts, pictures)
    # A little noise so near-equal pictures take turns across different books.
    scores = scores + np.array([[rng.random() * 0.004 for _ in pictures] for _ in texts], np.float32)

    chosen: list[Picture] = []
    used: set[int] = set()
    topic_uses: dict[str, int] = {}
    for row in scores:
        if len(used) == len(pictures):
            used.clear()
        # Two war scenes should get a tank and a jet, not two barbed wires.
        row = row - np.array([TOPIC_REPEAT * topic_uses.get(p.topic, 0) if p.topic else 0.0 for p in pictures], np.float32)
        order = [int(i) for i in np.argsort(row)[::-1] if int(i) not in used]
        used.add(order[0])
        chosen.append(pictures[order[0]])
        if pictures[order[0]].topic:
            topic_uses[pictures[order[0]].topic] = topic_uses.get(pictures[order[0]].topic, 0) + 1
    return chosen


def credits(pictures: list[Picture]) -> str:
    lines = ["Stock pictures used in this video", ""]
    for p in dict.fromkeys(pictures):
        if p.origin == "own":
            lines.append(f"- {p.title or p.file}: your own picture")
        else:
            by = f" by {p.creator}" if p.creator else ""
            lines.append(f"- {p.title or p.file}{by}. {p.license.upper()} ({p.license_url}). Source: {p.source}")
    return "\n".join(lines) + "\n"
