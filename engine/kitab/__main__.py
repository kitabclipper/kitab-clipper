"""Developer entry point for testing the engine before the desktop app exists.

    python -m kitab add --title ... --author ... --pages ... --blurb-file ... --cover ...
    python -m kitab render <book-id> --length 30
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .book import Sourced, add_book
from .pipeline import DoesNotFit, make_video
from .script import LENGTHS
from .voice import KokoroVoice


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="kitab")
    sub = parser.add_subparsers(dest="cmd", required=True)

    add = sub.add_parser("add", help="add a book by hand")
    add.add_argument("--title", required=True)
    add.add_argument("--author", required=True)
    add.add_argument("--pages", default="")
    add.add_argument("--blurb-file", type=Path, required=True)
    add.add_argument("--cover", type=Path, required=True)
    add.add_argument("--language", default="en")

    render = sub.add_parser("render", help="make a video for a saved book")
    render.add_argument("book_id")
    render.add_argument("--length", type=int, choices=LENGTHS, default=30)
    render.add_argument("--voice", default="am_michael")

    args = parser.parse_args(argv)

    if args.cmd == "add":
        book = add_book(
            title=Sourced(args.title),
            author=Sourced(args.author),
            pages=Sourced(args.pages),
            blurb=Sourced(args.blurb_file.read_text(encoding="utf-8").strip()),
            cover_source=args.cover,
            language=args.language,
        )
        print(f"added {book.book_id}")
        return 0

    try:
        result = make_video(args.book_id, args.length, KokoroVoice(args.voice))
    except DoesNotFit as e:
        print(f"does not fit: {e}", file=sys.stderr)
        return 2
    print(f"video:   {result.video}")
    print(f"length:  {result.seconds:.1f}s")
    print(f"script:  {result.script.text}")
    for w in result.warnings:
        print(f"warning: {w}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
