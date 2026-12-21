"""FFmpeg video assembly.

The cover is only ever scaled as a whole image. The background behind it is
a separate blurred copy, so the cover itself is never cropped, filtered,
or recoloured.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from . import machine, paths

WIDTH, HEIGHT, FPS = 1080, 1920, 30

# TikTok draws its own UI over the video: the tab header across the top,
# the like/comment/share column on the right, and the caption and sound
# name across the bottom. Everything important stays inside this box.
SAFE_LEFT, SAFE_RIGHT = 90, 910
SAFE_TOP, SAFE_BOTTOM = 220, 1480

COVER_BOX_W, COVER_BOX_H = 720, 1000
COVER_Y = SAFE_TOP + 10
CAPTION_TOP = COVER_Y + COVER_BOX_H + 50

# Windows: stop ffmpeg from flashing a console window when the app runs it.
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _run(cmd: list[str], cwd: Path | None = None) -> str:
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd, creationflags=_NO_WINDOW)
    if result.returncode != 0:
        raise RuntimeError(f"{Path(cmd[0]).stem} failed: {result.stderr.strip()}")
    return result.stdout


# ---------- stock picture layouts ----------

# Stock pictures are prepared a little larger than the frame so they can
# drift slowly. The cover and the book's own pictures only ever grow whole
# inside their box (see MOTION below).
DRIFT = 1.12
CROSSFADE = 0.35
INSET_W, INSET_H = 260, 360
INSET_BORDER = 4
_DRIFT_PATHS = [(0, 0, 1, 1), (1, 0, 0, 1), (0, 1, 1, 0), (1, 1, 0, 0), (0.5, 0, 0.5, 1), (0.5, 1, 0.5, 0)]


def prepare_stock_frame(picture: Path, out: Path) -> Path:
    """Fill a slightly oversized portrait frame with a stock picture (crop to fit)."""
    from PIL import Image, ImageOps

    w, h = round(WIDTH * DRIFT), round(HEIGHT * DRIFT)
    with Image.open(picture) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        ImageOps.fit(im, (w, h), Image.LANCZOS).save(out, "JPEG", quality=92)
    return out


# Ken Burns: how far pictures move. The cover and the book's own pictures
# start slightly smaller than their box and grow to fill it, so they are
# always seen whole; stock pictures zoom in while they drift. "off" is still.
#
# All movement goes through FFmpeg's perspective filter, which places the
# picture at fractions of a pixel. scale/zoompan/crop can only move in whole
# pixels, and a slow zoom made of 1-2 pixel hops looks jittery.
MOTION = {
    "off": {"grow_from": 1.0, "zoom_to": 1.0},
    "gentle": {"grow_from": 0.95, "zoom_to": 1.06},
    "strong": {"grow_from": 0.90, "zoom_to": 1.12},
    "fast": {"grow_from": 0.85, "zoom_to": 1.22},  # sped-up Ken Burns: a bigger move in the same time
}

LIBRARY_PAN = 2  # pixels a frame (60 a second): whole pixels, so the pan is perfectly smooth


def make_library_background(picture: Path, seconds: float, out: Path) -> Path:
    """The moving library behind the cover: a library picture filling the
    screen height, panning sideways at a steady speed for the whole video.
    The picture is joined to its mirror image so the pan wraps round without
    a seam, softly out of focus and warmly lit so the cover stays the subject."""
    from PIL import Image, ImageFilter, ImageOps

    with Image.open(picture) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        w = max(WIDTH, round(im.width * HEIGHT / im.height))
        im = im.resize((w, HEIGHT), Image.LANCZOS)
    strip = Image.new("RGB", (2 * w + WIDTH, HEIGHT))
    strip.paste(im, (0, 0))
    strip.paste(ImageOps.mirror(im), (w, 0))
    strip.paste(im.crop((0, 0, WIDTH, HEIGHT)), (2 * w, 0))  # so the last view wraps to the first
    strip = strip.filter(ImageFilter.GaussianBlur(4))
    still = out.with_suffix(".png")
    strip.save(still)
    _run([
        str(paths.FFMPEG), "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(still), "-t", f"{seconds + 1:.3f}",
        # The picture is read once and repeated; reading it again for every frame took a second per second.
        "-vf", (f"loop=loop=-1:size=1:start=0,settb=1/{FPS},setpts=N,crop={WIDTH}:{HEIGHT}:x='mod({LIBRARY_PAN}*n,{2 * w})':y=0,"
                "eq=brightness=-0.16:saturation=1.0,colorbalance=rs=0.08:gs=0.02:bs=-0.08:rm=0.06:bm=-0.06,"
                "vignette=angle=PI/3.6,format=yuv420p"),
        "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", str(out),
    ])
    still.unlink(missing_ok=True)
    return out


def _fit_size(picture: Path, box_w: int, box_h: int) -> tuple[int, int]:
    """The picture's size when scaled whole into the box (even numbers)."""
    from PIL import Image, ImageOps

    with Image.open(picture) as im:
        w, h = ImageOps.exif_transpose(im).size if im.format == "JPEG" else im.size
    r = min(box_w / w, box_h / h)
    return max(2, int(w * r) // 2 * 2), max(2, int(h * r) // 2 * 2)


def _hold(seconds: float) -> str:
    """Repeat a finished still frame for `seconds`. Inputs are read once as a
    single picture, so decoding, blurring and fitting happen once per scene
    instead of 30 times a second; only the movement runs on every frame."""
    frames = max(1, round(seconds * FPS))
    # A still picture arrives timed at 25 frames a second. Left that way, the
    # 30 a second here land unevenly: some repeat, some are skipped (stutter).
    return f"loop=loop={frames - 1}:size=1:start=0,settb=1/{FPS},setpts=N"


def _progress(seconds: float) -> str:
    """0 at the first frame, 1 at the end of the scene, as a perspective expression."""
    return f"min(in/{max(1, round(seconds * FPS))},1)"


def _window(fraction: str, left: str, top: str) -> str:
    """perspective options showing one rectangle of the frame, scaled to fill it.
    `fraction` is the rectangle's size relative to the frame; `left`/`top` its
    corner as a share of the room left over."""
    x0 = f"W*(1-{fraction})*({left})"
    y0 = f"H*(1-{fraction})*({top})"
    x1 = f"{x0}+W*{fraction}"
    y1 = f"{y0}+H*{fraction}"
    return (f"perspective=x0='{x0}':y0='{y0}':x1='{x1}':y1='{y0}':x2='{x0}':y2='{y1}':x3='{x1}':y3='{y1}'"
            ":sense=source:interpolation=linear:eval=frame")


def _grow(src: str, picture: Path, box_w: int, box_h: int, seconds: float, grow_from: float, out: str) -> str:
    """The picture whole in a transparent box-sized layer, growing from
    `grow_from` of its full size to all of it over `seconds`. Never larger
    than the box, so never cropped.

    The picture is drawn at full size on a canvas 1/grow_from times the box,
    and the view closes in on it: at the end it is shown pixel for pixel."""
    fw, fh = _fit_size(picture, box_w, box_h)
    if grow_from >= 1.0:
        return (f"[{src}]scale={fw}:{fh}:flags=lanczos,format=yuva444p,"
                f"pad={box_w}:{box_h}:(ow-iw)/2:(oh-ih)/2:color=black@0,{_hold(seconds)}[{out}]")
    cw = int(box_w / grow_from) // 2 * 2
    ch = int(box_h / grow_from) // 2 * 2
    p = _progress(seconds)
    fraction = f"(1-{1 - grow_from:.4f}*{p})"
    return (f"[{src}]scale={fw}:{fh}:flags=lanczos,format=yuva444p,"
            f"pad={cw}:{ch}:(ow-iw)/2:(oh-ih)/2:color=black@0,{_hold(seconds)},"
            + _window(fraction, "0.5", "0.5")
            + f",scale={box_w}:{box_h}:flags=bicubic[{out}]")


SHADOW_PAD = 90  # room around the cover for its soft shadow to fade out


def _book_page(i: int, picture: Path, seconds: float, motion: dict, box=(COVER_BOX_W, COVER_BOX_H),
               top: int = COVER_Y, end_screen: bool = False, library: int | None = None) -> str:
    """The cover, or another picture of the book, shown whole in a box over a
    blurred copy of itself.

    The end screen (outro) gets a darker background with a vignette, so the
    gold and white text reads clearly, and a soft shadow under the cover so it
    sits above the page. The shadow is its own layer drawn behind the cover;
    the cover itself is untouched."""
    bw, bh = box
    x0 = (WIDTH - bw) // 2
    if library is not None:
        # The moving library (input `library`, already cut to this shot) behind the cover.
        return (
            f"[{library}:v]setpts=PTS-STARTPTS,fps={FPS}[bg{i}];[{i}:v]null[b{i}];"
            + _grow(f"b{i}", picture, bw, bh, seconds, motion["grow_from"], f"fg{i}") + ";"
            f"[bg{i}][fg{i}]overlay=x={x0}:y={top}:shortest=1"
        )
    if not end_screen:
        return (
            f"[{i}:v]split[a{i}][b{i}];"
            f"[a{i}]scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,crop={WIDTH}:{HEIGHT},"
            f"gblur=sigma=40,eq=brightness=-0.22,{_hold(seconds)}[bg{i}];"
            + _grow(f"b{i}", picture, bw, bh, seconds, motion["grow_from"], f"fg{i}") + ";"
            f"[bg{i}][fg{i}]overlay=x={x0}:y={top}"
        )
    fw, fh = _fit_size(picture, bw, bh)
    pad = SHADOW_PAD
    return (
        f"[{i}:v]split[a{i}][b{i}];"
        f"[a{i}]scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,crop={WIDTH}:{HEIGHT},"
        f"gblur=sigma=48,eq=brightness=-0.34:saturation=0.8,vignette=angle=PI/3.2,{_hold(seconds)}[bg{i}];"
        f"color=c=black@0.62:s={fw}x{fh}:r={FPS}:d={1 / FPS:.4f},format=yuva444p,"
        f"pad={fw + 2 * pad}:{fh + 2 * pad}:{pad}:{pad}:color=black@0,gblur=sigma=24,{_hold(seconds)}[sh{i}];"
        + _grow(f"b{i}", picture, bw, bh, seconds, motion["grow_from"], f"fg{i}") + ";"
        f"[bg{i}][sh{i}]overlay=x={x0 + (bw - fw) // 2 - pad}:y={top + (bh - fh) // 2 - pad + 22}[bs{i}];"
        f"[bs{i}][fg{i}]overlay=x={x0}:y={top}"
    )


def _stock(i: int, seconds: float, drift: int, dim: str, motion: dict) -> str:
    """A stock picture (prepared DRIFT times the screen size) drifting across
    and slowly zooming in; perfectly still when movement is off."""
    if motion["zoom_to"] <= 1.0:
        return f"[{i}:v]crop={WIDTH}:{HEIGHT},{dim},{_hold(seconds)}"
    x0, y0, x1, y1 = _DRIFT_PATHS[drift % len(_DRIFT_PATHS)]
    p = _progress(seconds)
    fraction = f"(1/({DRIFT}*(1+{motion['zoom_to'] - 1:.4f}*{p})))"
    # The dimming is done once, before the still is repeated and moved.
    return (f"[{i}:v]{dim},{_hold(seconds)}," + _window(fraction, f"{x0}+({x1 - x0})*{p}", f"{y0}+({y1 - y0})*{p}")
            + f",scale={WIDTH}:{HEIGHT}:flags=bicubic")


# Ken Burns on the book's own shots (the cover and its own pictures): the
# whole shot slowly zooms in while the view drifts, a different way each
# scene. The drift stays in the middle of the frame, so the cover box is
# always fully on screen, even at the strongest zoom (checked in the tests).
_KB_PATHS = [(0.2, 0.55, 0.8, 0.45), (0.8, 0.55, 0.2, 0.45), (0.3, 0.6, 0.7, 0.4), (0.7, 0.6, 0.3, 0.4)]


def _kb_box(scale: float) -> tuple[int, int, int]:
    """The cover box made `scale` times smaller, centred where the full box is: (w, h, top)."""
    bw = int(COVER_BOX_W * scale) // 2 * 2
    bh = int(COVER_BOX_H * scale) // 2 * 2
    return bw, bh, COVER_Y + (COVER_BOX_H - bh) // 2


def _kb_plan(k: int, picture: Path, move: dict) -> tuple[float, tuple, tuple[int, int, int]]:
    """This shot's Ken Burns: (zoom, drift path, cover box). The shot is made
    with the cover box smaller by the zoom, so the camera's move ends with
    the cover at its usual full size; the zoom and drift are the strongest
    (up to the Movement setting) that keep the whole picture inside TikTok's
    safe area and above the captions for the whole shot, as it also grows."""
    zoom = move["zoom_to"]
    still = (1.0, (0.5, 0.5, 0.5, 0.5), (COVER_BOX_W, COVER_BOX_H, COVER_Y))
    if zoom <= 1.0:
        return still
    g = move["grow_from"]
    base = _KB_PATHS[k % len(_KB_PATHS)]
    for step in range(40):
        z = zoom - (zoom - 1.0) * step / 40
        if z <= 1.005:
            break
        for a in (1.0, 0.6, 0.3, 0.0):  # keep the zoom; give up drift first
            found = _kb_fits(z, tuple(0.5 + (v - 0.5) * a for v in base), picture, g)
            if found:
                return found
    return still


def _kb_fits(z: float, path: tuple, picture: Path, g: float):
    """(zoom, path, box) when this move keeps the whole picture in the safe area, else None."""
    bw, bh, top = _kb_box(1 / z)
    fw, fh = _fit_size(picture, bw, bh)
    for q in (0.0, 0.25, 0.5, 0.75, 1.0):
        s_ = g / (1 - (1 - g) * q) if g < 1.0 else 1.0
        w, h = fw * s_, fh * s_
        rect = ((WIDTH - w) / 2, top + (bh - h) / 2, w, h)
        f = 1 / (1 + (z - 1) * q)
        view = (WIDTH * (1 - f) * (path[0] + (path[2] - path[0]) * q),
                HEIGHT * (1 - f) * (path[1] + (path[3] - path[1]) * q), f)
        x, y, w2, h2 = _through_view(rect, view)
        if x < SAFE_LEFT - 0.5 or x + w2 > SAFE_RIGHT + 0.5 or y < SAFE_TOP - 0.5 or y + h2 > CAPTION_TOP + 0.5:
            return None
    return z, path, (bw, bh, top)


def _ken_burns(k: int, picture: Path, seconds: float, move: dict) -> str:
    """A camera move over a finished full-frame shot (sub-pixel, so smooth)."""
    zoom, (x0, y0, x1, y1), _ = _kb_plan(k, picture, move)
    if zoom <= 1.0:
        return ""
    p = _progress(seconds)
    fraction = f"(1/(1+{zoom - 1:.4f}*{p}))"
    return "," + _window(fraction, f"{x0:.4f}+({x1 - x0:.4f})*{p}", f"{y0:.4f}+({y1 - y0:.4f})*{p}")


def ken_burns_view(k: int, picture: Path, seconds: float, at: float, move: dict) -> tuple[float, float, float]:
    """The Ken Burns view `at` seconds into a shot: its left, top and size as a share of the frame."""
    zoom, (x0, y0, x1, y1), _ = _kb_plan(k, picture, move)
    if zoom <= 1.0:
        return 0.0, 0.0, 1.0
    p = min(round(at * FPS) / max(1, round(seconds * FPS)), 1.0)
    f = 1 / (1 + (zoom - 1) * p)
    return WIDTH * (1 - f) * (x0 + (x1 - x0) * p), HEIGHT * (1 - f) * (y0 + (y1 - y0) * p), f


def _kb_page(i: int, k: int, picture: Path, seconds: float, move: dict, library: int | None = None) -> str:
    """The book's own shot (cover or its own picture) with Ken Burns."""
    _, _, (bw, bh, top) = _kb_plan(k, picture, move)
    return (_book_page(i, picture, seconds, move, (bw, bh), top, library=library)
            + _ken_burns(k, picture, seconds, move))


def _through_view(rect: tuple, view: tuple) -> tuple:
    """A rectangle on the shot, where the Ken Burns view shows it on screen."""
    left, top, f = view
    x, y, w, h = rect
    return ((x - left) / f, (y - top) / f, w / f, h / f)


def _grown_rect(picture: Path, seconds: float, at: float, grow_from: float,
                box: tuple[int, int, int] = (COVER_BOX_W, COVER_BOX_H, COVER_Y)) -> tuple[float, float, float, float]:
    """Where _grow shows the picture `at` seconds into a scene of `seconds`,
    in a cover box (w, h, top), as x, y, w, h in frame pixels."""
    bw, bh, top = box
    fw, fh = _fit_size(picture, bw, bh)
    p = min(round(at * FPS) / max(1, round(seconds * FPS)), 1.0)
    s = grow_from / (1 - (1 - grow_from) * p) if grow_from < 1.0 else 1.0
    w, h = fw * s, fh * s
    return ((WIDTH - bw) // 2 + (bw - w) / 2, top + (bh - h) / 2, w, h)


def _opening_target(cover: Path, segments: list, whole: list[bool], layout: str, move: dict, at: float) -> tuple:
    """Where the cover is on screen `at` seconds in, so the opening's book lands exactly there."""
    first = segments[0]
    if layout == "behind":
        main_end = next((seg.start for seg in segments if seg.kind == "outro"), segments[-1].end)
        return _grown_rect(cover, main_end + 0.5, at, move["grow_from"])
    if first.kind == "cover":
        seconds = first.end - first.start + (CROSSFADE if len(segments) > 1 else 0.0)
        box = _kb_plan(0, cover, move)[2]
        return _through_view(_grown_rect(cover, seconds, at, move["grow_from"], box), ken_burns_view(0, cover, seconds, at, move))
    if first.kind == "stock" and not whole[0]:
        w, h = _fit_size(cover, INSET_W, INSET_H)  # the small cover in the corner
        return (SAFE_LEFT + INSET_BORDER, SAFE_TOP + INSET_BORDER, w, h)
    return _grown_rect(cover, 1.0, 1.0, 1.0)


def render_stock_video(
    cover: Path,
    segments: list,  # scenes.Segment, with .kind/.start/.end
    frames: list[Path | None],  # prepared stock frame per segment, None for cover segments
    layout: str,
    narration_wav: Path,
    captions_ass: Path,
    duration: float,
    out_mp4: Path,
    whole: list[bool] | None = None,  # True where the frame is one of the book's own pictures
    motion: str = "off",
    opening: dict | None = None,  # {"seed": int, "background": Path | None}: the bookcase opening
    shelves: dict | None = None,  # On a table: {"seed", "background", "options", "pages", "title"}
    library: Path | None = None,  # a library picture: the moving library behind the cover shots
) -> Path:
    """Every look: cover only, behind the cover, full scenes, table and scenes, on a table, with an outro
    scene at the end when the segments include one."""
    from . import outro

    move = MOTION[motion]
    whole = whole or [False] * len(segments)
    work = captions_ass.parent
    inputs: list[str] = []
    parts: list[str] = []

    def add_clip(path: Path, seconds: float) -> int:
        # A library video made for this scene (see library_video).
        inputs.extend(["-t", f"{seconds:.3f}", "-i", str(path.resolve())])
        return inputs.count("-i") - 1

    def add_input(path: Path, seconds: float) -> int:
        # One still picture; the filters repeat it for `seconds` (see _hold).
        inputs.extend(["-i", str(path.resolve())])
        return inputs.count("-i") - 1

    library_clip = None
    if library is not None and any(seg.kind == "cover" or (whole and whole[k])
                                   for k, seg in enumerate(segments)):
        library_clip = library if library.suffix == ".mp4" else make_library_background(library, duration, work / "library.mp4")

    def add_library(start: float, seconds: float) -> int | None:
        # The library clip from `start`, so the pan carries on from shot to shot.
        if library_clip is None:
            return None
        inputs.extend(["-ss", f"{start:.3f}", "-t", f"{seconds:.3f}", "-i", str(library_clip)])
        return inputs.count("-i") - 1

    table_scene = None
    last = len(segments) - 1
    for k, (seg, frame) in enumerate(zip(segments, frames)):
        # Every scene but the last runs on by one crossfade so they overlap.
        seconds = (seg.end - seg.start) + (CROSSFADE if k < last else 0.0)
        if seg.kind == "outro":
            i = add_input(cover, seconds)
            gentle = {"grow_from": max(move["grow_from"], 0.95)}
            chain = _book_page(i, cover, seconds, gentle, (outro.COVER_BOX_W, outro.COVER_BOX_H), outro.COVER_Y, end_screen=True)
        elif seg.kind == "cover":
            i = add_input(cover, seconds)
            chain = _kb_page(i, k, cover, seconds, move, add_library(seg.start, seconds))
        elif seg.kind in ("table", "tableback"):
            from . import tabletop

            # "tableback": the same book on the table, seen from behind (its back cover).
            shelves = shelves or {"seed": 0, "background": None}
            options = tabletop.Options.parse(shelves.get("options"))
            face = frame if seg.kind == "tableback" else cover
            shot = tabletop.make_scene(face, shelves["seed"], shelves.get("background"), seconds, motion,
                                       options, shelves.get("pages", ""), shelves.get("title", ""),
                                       back=seg.kind == "tableback")
            if k == 0 and seg.kind == "table":
                table_scene = shot  # the opening lands on this one
            if motion == "off" and not options.light and not options.moving:
                # Nothing moves: one frame, held.
                still = work / f"table-{k}.png"
                shot.frame(0.0).save(still)
                i = add_input(still, seconds)
                chain = f"[{i}:v]{_hold(seconds)}"
            else:
                clip = tabletop.make_clip(shot, work / f"table-{k}.mp4")
                inputs.extend(["-i", str(clip.resolve())])
                i = inputs.count("-i") - 1
                chain = f"[{i}:v]setpts=PTS-STARTPTS"
        elif whole[k]:
            # The book's own picture, shown whole; no cover inset over it.
            i = add_input(frame, seconds)
            chain = _kb_page(i, k, frame, seconds, move, add_library(seg.start, seconds))
        elif layout == "behind" and frame.suffix == ".mp4":
            chain = f"[{add_clip(frame, seconds)}:v]setpts=PTS-STARTPTS"
        elif layout == "behind":
            i = add_input(frame, seconds)
            chain = _stock(i, seconds, k, "gblur=sigma=3,eq=brightness=-0.24:saturation=0.85", move)
        else:
            clip_frame = frame.suffix == ".mp4"
            i = add_clip(frame, seconds) if clip_frame else add_input(frame, seconds)
            c = add_input(cover, seconds)
            parts.append(
                f"[{c}:v]scale={INSET_W}:{INSET_H}:force_original_aspect_ratio=decrease:flags=lanczos,"
                f"pad=iw+{2 * INSET_BORDER}:ih+{2 * INSET_BORDER}:{INSET_BORDER}:{INSET_BORDER}:color=white@0.9,{_hold(seconds)}[in{k}]"
            )
            shown = f"[{i}:v]setpts=PTS-STARTPTS" if clip_frame else _stock(i, seconds, k, "eq=brightness=-0.08", move)
            parts.append(shown + f"[raw{k}]")
            chain = f"[raw{k}][in{k}]overlay=x={SAFE_LEFT}:y={SAFE_TOP}"
        parts.append(f"{chain},fps={FPS},format=yuv420p,setsar=1,settb=AVTB[s{k}]")

    current = "s0"
    for k in range(1, len(segments)):
        parts.append(
            f"[{current}][s{k}]xfade=transition=fade:duration={CROSSFADE}:offset={segments[k - 1].end:.3f}[x{k}]"
        )
        current = f"x{k}"

    audio = inputs.count("-i")
    if layout == "behind":
        main_end = next((seg.start for seg in segments if seg.kind == "outro"), duration)
        c = add_input(cover, main_end + 0.5)
        cover_x = (WIDTH - COVER_BOX_W) // 2
        parts.append(_grow(f"{c}:v", cover, COVER_BOX_W, COVER_BOX_H, main_end + 0.5, move["grow_from"], "fgall"))
        # The front cover steps aside while one of the book's own pictures (or
        # the outro, which has its own cover) is on screen, swapping halfway
        # through each crossfade.
        half = CROSSFADE / 2
        gaps = [f"between(t,{seg.start + half:.3f},{seg.end + half:.3f})"
                for seg, w in zip(segments, whole) if w or seg.kind == "outro"]
        enable = f":enable='not({'+'.join(gaps)})'" if gaps else ""
        parts.append(
            f"[{current}][fgall]overlay=x={cover_x}:y={COVER_Y}:eof_action=pass{enable}[withcover]"
        )
        current = "withcover"
        audio += 1
    if opening is not None:
        # The book comes off a bookcase while the title is read, landing where
        # the cover sits, then the opening fades into the video underneath.
        from . import bookcase

        seconds = bookcase.SECONDS
        if len(segments) > 1:
            seconds = max(bookcase.MIN_SECONDS, min(bookcase.SECONDS, segments[0].end - 0.15))
        if table_scene is not None and segments[0].kind == "table":
            target = table_scene.cover_box(seconds)  # where the cover is on the table by then
        else:
            target = _opening_target(cover, segments, whole, layout, move, seconds)
        clip = bookcase.make_clip(cover, target, work / "opening.mp4", opening["seed"], opening.get("background"), seconds)
        inputs.extend(["-i", str(clip.resolve())])
        b = inputs.count("-i") - 1
        audio += 1
        parts.append(f"[{b}:v]format=yuva420p,fade=t=out:st={seconds - bookcase.FADE:.3f}:d={bookcase.FADE}:alpha=1,"
                     f"setpts=PTS-STARTPTS[open]")
        parts.append(f"[{current}][open]overlay=0:0:eof_action=pass,format=yuv420p[opened]")
        current = "opened"
    # Bundled caption fonts (Noto Nastaliq and Naskh), when present, given as
    # a path relative to the working folder so no drive colon needs escaping.
    fonts = paths.ROOT / "vendor" / "fonts"
    fontsdir = ""
    if fonts.is_dir():
        import os

        fontsdir = ":fontsdir=" + os.path.relpath(fonts, captions_ass.parent).replace(os.sep, "/")
    parts.append(f"[{current}]subtitles={captions_ass.name}{fontsdir},format=yuv420p[v]")

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    _run(
        [
            str(paths.FFMPEG), "-y", "-hide_banner", "-loglevel", "error", *machine.ffmpeg_limits(),
            *inputs,
            "-i", str(narration_wav.resolve()),
            "-filter_complex", ";".join(parts),
            "-map", "[v]", "-map", f"{audio}:a",
            "-t", f"{duration:.2f}",
            # veryfast: quick on a laptop, and TikTok re-encodes anyway. The two
            # x264 options stop it skipping the tiny per-frame changes of a slow
            # zoom, which otherwise come out as small hops (judder).
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-x264-params", "no-fast-pskip=1:deadzone-inter=0", "-r", str(FPS),
            *machine.encoder_limits(),
            "-c:a", "aac", "-b:a", "160k",
            "-af", "apad",
            "-movflags", "+faststart",
            str(out_mp4.resolve()),
        ],
        cwd=work,
    )
    return out_mp4


def probe_duration(video: Path) -> float:
    out = _run([str(paths.FFPROBE), "-v", "error", "-show_entries", "format=duration", "-of", "json", str(video)])
    return float(json.loads(out)["format"]["duration"])
