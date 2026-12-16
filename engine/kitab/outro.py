"""The outro: the last few seconds of every video.

Shows the cover, "Get it for $7.00 at" (the price when the book has one) and the book's store link as it was given to
Kitab Clipper, plus an optional line of the person's own from Settings. The
voice says "Available at amibookstore dot u s": the site, not the whole
link, which would be a mouthful nobody can type from memory anyway.

The outro's seconds come out of the chosen 30/45/60, so the video stays
that length.
"""

from __future__ import annotations

import urllib.parse

from .render import SAFE_TOP, WIDTH

MIN_SECONDS = 3.0
GAP_BEFORE = 0.7     # quiet moment between the blurb and the outro
PAD_AFTER = 0.9      # the outro stays up a little after its last word

# Where things sit on the outro screen (inside TikTok's safe area), top to
# bottom: cover, a short gold rule, GET IT AT, the site large, the rest of
# the link small, then the person's own line from Settings.
COVER_BOX_W, COVER_BOX_H = 580, 800
COVER_Y = SAFE_TOP + 20
RULE_Y = COVER_Y + COVER_BOX_H + 44
LABEL_Y = RULE_Y + 32
SITE_Y = LABEL_Y + 56
SITE_SIZE = 80
PATH_Y = SITE_Y + 104
PATH_LINE = 52
LINK_CHARS = 36      # about what fits across the safe area at the path's size
LINK_CHARS_SMALL = 46
RULE_W = 160

# Each line fades in and rises a little, one after another.
RISE = 22
FADE_MS = 420
STAGGER = 0.14
GOLD = "&H4EC1F2&"


def display_link(url: str) -> str:
    """The link as given, without the "https://" every link starts with."""
    for prefix in ("https://", "http://"):
        if url.lower().startswith(prefix):
            return url[len(prefix):]
    return url


def spoken_site(url: str) -> str:
    """"https://www.amibookstore.us/products/x" -> "amibookstore dot u s"."""
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    parts = [p for p in host.split(".") if p]
    if not parts:
        return ""
    # Short endings are said letter by letter: "u s", "c o m" reads oddly, so
    # the common ones keep their usual sound.
    said = {"com": "com", "org": "org", "net": "net"}
    words = parts[:-1] + [said.get(parts[-1], " ".join(parts[-1]) if len(parts[-1]) <= 3 else parts[-1])]
    return " dot ".join(words)


def spoken_price(price: str) -> str:
    """"$7.00" -> "7 dollars", "$12.50" -> "12 dollars and 50 cents", "$1.00" -> "1 dollar"."""
    if not price:
        return ""
    dollars, _, cents = price.lstrip("$").partition(".")
    words = f"{int(dollars)} dollar{'' if int(dollars) == 1 else 's'}"
    if cents and int(cents):
        words += f" and {int(cents)} cent{'' if int(cents) == 1 else 's'}"
    return words


def spoken_lines(link: str, note: str, speak_note: bool, price: str = "", was: str = "") -> list[str]:
    lines = []
    site = spoken_site(link) if link else ""
    said_price = spoken_price(price)
    # On sale: "On sale for 7 dollars, down from 10 dollars, at ...".
    offer = f"On sale for {said_price}, down from {spoken_price(was)}," if said_price and was else f"Available for {said_price}"
    if site and said_price:
        lines.append(f"{offer} at {site}.")
    elif site:
        lines.append(f"Available at {site}.")
    elif said_price:
        lines.append(f"{offer.rstrip(',')}.")
    if note.strip() and speak_note:
        lines.append(note.strip())
    return lines


def wrap_link(text: str, width: int = LINK_CHARS) -> list[str]:
    """Break a long link so it never runs off the screen: after a "/" where
    possible, inside a part (after "-") only when that part alone is too long."""
    lines, current = [], ""
    for part in _pieces(text, "/?&"):
        pieces = [part] if len(part) <= width else _pieces(part, "-")
        for piece in pieces:
            if current and len(current) + len(piece) > width:
                lines.append(current)
                current = ""
            current += piece
            while len(current) > width:  # one piece longer than a line
                lines.append(current[:width])
                current = current[width:]
    if current:
        lines.append(current)
    return lines


def _pieces(text: str, breaks: str) -> list[str]:
    out, current = [], ""
    for ch in text:
        current += ch
        if ch in breaks:
            out.append(current)
            current = ""
    if current:
        out.append(current)
    return out


def _ass(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "(").replace("}", ")").replace("\n", " ")


def split_link(url: str) -> tuple[str, str]:
    """The link as given, cut into the site ("amibookstore.us") and the rest
    ("/products/a-book"). Shown together they still read as the exact link."""
    shown = display_link(url)
    cut = len(shown)
    for mark in "/?#":
        i = shown.find(mark)
        if i != -1:
            cut = min(cut, i)
    site, rest = shown[:cut], shown[cut:]
    return site, "" if rest in ("", "/") else rest


def _enter(x: int, y: int, delay: float) -> str:
    """Override tags: fade in while rising RISE pixels into place."""
    ms = int(delay * 1000)
    return (f"\\an8\\move({x},{y + RISE},{x},{y},{ms},{ms + FADE_MS})"
            f"\\fade(255,0,0,{ms},{ms + FADE_MS},999999,999999)")


def shown_price(price: str, was: str = "") -> str:
    """The price as the outro shows it. On sale, the old price comes first,
    struck through and dimmed: "$10.00 $7.00" with "$10.00" crossed out."""
    if price and was:
        return f"{{\\s1\\alpha&H70&}}{was}{{\\s0\\alpha&H00&}} {price}"
    return price


def events(start: float, end: float, link: str, note: str, price: str = "", was: str = "") -> list:
    """Caption events drawing the outro's words, positioned on the screen."""
    from .captions import Event

    if not link and not note.strip() and not price:
        return []
    cx = WIDTH // 2
    out = []
    step = 0

    def add(style: str, y: int, text: str, extra: str = "") -> None:
        nonlocal step
        out.append(Event(start, end, style, f"{{{_enter(cx, y, 0.25 + step * STAGGER)}{extra}}}{text}"))
        step += 1

    # A short gold rule that draws outwards from the middle.
    out.append(Event(start, end, "OutroLabel",
                     f"{{\\an8\\pos({cx},{RULE_Y})\\bord0\\shad0\\1c{GOLD}\\fscx0\\t(150,650,\\fscx100)\\p1}}"
                     f"m 0 0 l {RULE_W} 0 l {RULE_W} 3 l 0 3{{\\p0}}"))
    y = LABEL_Y
    if link:
        site, rest = split_link(link)
        add("OutroLabel", y, f"GET IT FOR {shown_price(price, was)} AT" if price else "GET IT AT")
        # Long site names get a smaller size so they stay on one line.
        size = min(SITE_SIZE, int(SITE_SIZE * 17 / max(17, len(site))))
        add("OutroSite", SITE_Y, _ass(site), f"\\fs{size}")
        y = PATH_Y
        if rest:
            # A long link drops to a smaller size so it takes at most two
            # lines and everything stays above TikTok's caption area.
            lines, size, step_y = wrap_link(rest), "", PATH_LINE
            if len(lines) > 2:
                lines, size, step_y = wrap_link(rest, LINK_CHARS_SMALL), "\\fs34", 44
            for line in lines:
                add("OutroLink", y, _ass(line), size)
                y += step_y
        y += 34
    elif price:
        add("OutroLabel", y, f"GET IT FOR {shown_price(price, was)}")
        y += 60
    if note.strip():
        add("OutroNote", y, _ass(note.strip()), "\\q0")
    return out
