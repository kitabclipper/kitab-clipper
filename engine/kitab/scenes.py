"""When each picture is on screen.

Layouts:
  cover   the cover alone over its own blurred copy (the original look)
  behind  the cover stays big at the top for the whole video; slowly moving
          stock pictures replace the blurred background, one per scene
  scenes  title read over the full cover, then full-screen stock pictures
          with a small cover in the corner, then the full cover again
  tablescenes  in between: title read with the book on the table, then
          full-screen stock pictures with a small cover in the corner, then
          the book on the table again
  table   the book standing on a table in front of blurred library shelves,
          the camera slowly moving in (one scene, no stock pictures)

A scene follows the narration: one per blurb sentence, long sentences split
at a word, very short ones merged, so pictures change with what is said.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .voice import Word

LAYOUTS = ("cover", "behind", "scenes", "tablescenes", "table")
MIN_SCENE = 2.5
MAX_SCENE = 6.5
END_COVER_MIN = 0.8


@dataclass(frozen=True)
class Segment:
    kind: str     # "cover", "stock", "table" or "outro"
    start: float
    end: float
    text: str     # what is said during it, for picking a picture

    @property
    def length(self) -> float:
        return self.end - self.start


def _chunks(words: list[Word]) -> list[list[Word]]:
    """Blurb words grouped by sentence, long sentences cut at a word."""
    sentences: dict[int, list[Word]] = {}
    for w in words:
        sentences.setdefault(w.sentence, []).append(w)
    out = []
    for group in sentences.values():
        span = group[-1].end - group[0].start
        parts = max(1, math.ceil(span / MAX_SCENE))
        size = math.ceil(len(group) / parts)
        out += [group[i : i + size] for i in range(0, len(group), size)]
    return out


def plan(words: list[Word], intro_lines: int, video_len: float, layout: str) -> list[Segment]:
    if layout not in LAYOUTS:
        raise ValueError(f"layout must be one of {LAYOUTS}")
    if layout == "table":
        return [Segment("table", 0.0, video_len, "")]
    if layout == "cover" or not words:
        return [Segment("cover", 0.0, video_len, "")]

    intro = [w for w in words if w.sentence < intro_lines]
    body = [w for w in words if w.sentence >= intro_lines]
    chunks = _chunks(body)
    title_text = " ".join(w.text for w in intro)
    first = chunks[0][0].start if chunks else video_len

    # Scene boundaries sit where a chunk starts speaking.
    spans: list[tuple[float, str]] = [(c[0].start, " ".join(w.text for w in c)) for c in chunks]
    merged: list[list] = []
    for i, (start, text) in enumerate(spans):
        end = spans[i + 1][0] if i + 1 < len(spans) else video_len
        if merged and end - start < MIN_SCENE:
            merged[-1][1] = end
            merged[-1][2] += " " + text
        else:
            merged.append([start, end, text])
    # A short opening chunk joins the next one instead.
    if len(merged) > 1 and merged[0][1] - merged[0][0] < MIN_SCENE:
        merged[1] = [merged[0][0], merged[1][1], merged[0][2] + " " + merged[1][2]]
        merged.pop(0)

    segments = []
    if layout == "behind":
        segments.append(Segment("stock", 0.0, first, title_text))
    else:
        segments.append(Segment("cover", 0.0, first, title_text))
    segments += [Segment("stock", s, e, t) for s, e, t in merged]

    if layout in ("scenes", "tablescenes") and body:
        end_cover = body[-1].end + 0.2
        last = segments[-1]
        if video_len - end_cover >= END_COVER_MIN and end_cover - last.start >= MIN_SCENE:
            segments[-1] = Segment("stock", last.start, end_cover, last.text)
            segments.append(Segment("cover", end_cover, video_len, ""))

    if layout == "tablescenes":
        # The book's own shots are on the table instead of the flat cover.
        segments = [Segment("table", s.start, s.end, s.text) if s.kind == "cover" else s for s in segments]

    # The very first scene can be short when the title is short; fold it in.
    if len(segments) > 1 and segments[0].length < 1.0:
        a, b = segments[0], segments[1]
        segments[:2] = [Segment(b.kind, 0.0, b.end, f"{a.text} {b.text}".strip())]
    return segments


BACK_SECONDS = 5.0   # how long the back cover shows when a shot is split for it


def with_back_cover(segments: list[Segment]) -> tuple[list[Segment], int | None]:
    """Give the back cover its own shot by splitting the longest shot of the
    book (before the outro): the front, then about 5 seconds of the back from
    a little before the middle, then the front again when there is time.
    Returns the new segments and the index of the back cover's shot (None
    when no shot is long enough to split)."""
    candidates = [(s.length, k) for k, s in enumerate(segments) if s.kind != "outro" and s.length >= 4.0]
    if not candidates:
        return segments, None
    _, k = max(candidates)
    seg = segments[k]
    kind = "tableback" if seg.kind == "table" else "back"
    start = seg.start + seg.length * 0.45
    end = start + min(BACK_SECONDS, max(2.5, seg.length * 0.3))
    if seg.end - end < MIN_SCENE:  # too little left to come back to the front
        end = seg.end
    pieces = [Segment(seg.kind, seg.start, start, seg.text), Segment(kind, start, end, "")]
    if end < seg.end:
        pieces.append(Segment(seg.kind, end, seg.end, ""))
    return segments[:k] + pieces + segments[k + 1:], k + 1
