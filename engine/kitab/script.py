"""Builds the narration text from a locked book record.

The narration is "<Title>, by <Author>. <N> pages." followed by the blurb.
The blurb is only ever shortened by dropping whole sentences from the end,
so every spoken word is a verbatim slice of the original.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .book import Book
from .honorifics import DOTTED

# Full: the whole blurb, as long as the book needs, up to 3 minutes (the
# longest a YouTube Short can be). The video ends when the outro does, so a
# short blurb makes a short video.
FULL = 180
LENGTHS = (30, 45, 60, FULL)


def length_tag(length: int) -> str:
    """The length in folder and file names: "30s", or "full"."""
    return "full" if length == FULL else f"{length}s"


def length_words(length: int) -> str:
    """The length in messages: "30s", or "3 minutes" for Full."""
    return "3 minutes" if length == FULL else f"{length}s"

# Kokoro at speed 1.0 lands near 2.5 spoken words per second for English
# prose. This is only the first guess: the pipeline measures the real audio
# and drops another sentence if the guess was too generous.
WORDS_PER_SECOND = 2.5

# Seconds kept free at the end so the video does not cut off mid-breath.
TAIL_SECONDS = 1.5

# Sentence end: . ! ? or the Urdu/Arabic full stop and question mark, plus any
# closing quotes or brackets, then whitespace. The punctuation is captured and
# kept; only the whitespace after it becomes the split point.
_SENTENCE_END = re.compile("([.!?۔؟।][\"'”’)]*)\\s+")
_SPLIT = "\x00"


@dataclass(frozen=True)
class Script:
    intro: tuple[str, ...]
    sentences: tuple[str, ...]
    dropped: int

    @property
    def spoken(self) -> list[str]:
        """Every line in speaking order. Line 0 is always the title line."""
        return [*self.intro, *self.sentences]

    @property
    def text(self) -> str:
        return " ".join(self.spoken)


# A period after these is not a sentence end ("Mr. Bennet", "Umar R.A. said").
_ABBREVIATIONS = {
    "mr", "mrs", "ms", "dr", "st", "prof", "sr", "jr", "rev", "vol",
    "vs", "e.g", "i.e", "pp", "ed", "eds", "trans", "ca",
    *DOTTED,
}


def _continues(previous: str, following: str) -> bool:
    """True when a split point is a false sentence break."""
    last_word = previous.rstrip("\"'”’)").rsplit(" ", 1)[-1].rstrip(".").lower()
    if last_word in _ABBREVIATIONS:
        return True
    # A single capital letter followed by a period is an initial ("J. K.").
    if len(last_word) == 1 and last_word.isalpha():
        return True
    # A quote ending in ? or ! followed by a lowercase word is one sentence:
    # "Who has taken it?" cried his wife.
    return following[:1].islower()


# A blank line always ends a sentence. Store blurbs often open with heading
# lines ("Unity of God", "by Hazrat ...") that have no full stop.
_PARAGRAPH = re.compile(r"\n\s*\n")


def split_sentences(blurb: str) -> list[str]:
    """Split on sentence-ending punctuation, including the Urdu full stop."""
    text = " ".join(blurb.split())
    sentences: list[str] = []
    for paragraph in _PARAGRAPH.split(blurb):
        paragraph = " ".join(paragraph.split())
        pieces = [p for p in _SENTENCE_END.sub(r"\1" + _SPLIT, paragraph).split(_SPLIT) if p]
        start = len(sentences)
        for piece in pieces:
            # Only join pieces inside one paragraph, never across a blank line.
            if len(sentences) > start and _continues(sentences[-1], piece):
                sentences[-1] = f"{sentences[-1]} {piece}"
            else:
                sentences.append(piece)

    # Splitting must never add, drop, or alter a character.
    if " ".join(sentences) != text:
        raise AssertionError("sentence split changed the blurb text")
    return sentences


def word_count(text: str) -> int:
    return len(text.split())


# How the title line and page count are said in each video language:
# (title line with {title} and {author}, page line with {n}).
INTRO = {
    "en": ("{title}, by {author}.", "{n} pages."),
    "es": ("{title}, de {author}.", "{n} páginas."),
    "fr": ("{title}, de {author}.", "{n} pages."),
    "pt": ("{title}, de {author}.", "{n} páginas."),
    "de": ("{title}, von {author}.", "{n} Seiten."),
    "ur": ("{title}، از {author}۔", "{n} صفحات۔"),
    "fa": ("{title}، اثر {author}.", "{n} صفحه."),
    "ar": ("{title}، تأليف {author}.", "{n} صفحة."),
    "hi": ("{title}, लेखक {author}।", "{n} पृष्ठ।"),
    "bn": ("{title}, লেখক {author}।", "{n} পৃষ্ঠা।"),
}


def by_word(language: str) -> str:
    """The word between title and author on the title card ("by", "از")."""
    line = INTRO.get(language, INTRO["en"])[0]
    return line.split("{title}")[1].split("{author}")[0].strip(" ,،")


def build_intro(book: Book) -> tuple[str, ...]:
    title_line, pages_line = INTRO.get(book.video_language, INTRO["en"])
    if book.author.value.strip():
        lines = [title_line.format(title=book.spoken_title(), author=book.author.value)]
    else:
        # No author known: just the title, ended the language's way.
        lines = [f"{book.spoken_title()}{title_line[-1]}"]
    if book.pages.value.strip():
        lines.append(pages_line.format(n=book.pages.value.strip()))
    return tuple(lines)


def trim_to_budget(sentences: list[str], max_words: int) -> list[str]:
    """Return the sentences to keep so the blurb fits in max_words.

    Rules this must follow (the no-changes promise depends on them):
      * never edit, shorten, or reorder a sentence, only drop whole ones
      * the result is always a prefix of the input (sentences[:n])
      * return [] if not even the first sentence fits
    """
    # Stop at the first sentence that does not fit instead of skipping ahead
    # to a shorter one: skipping would leave a gap and the spoken blurb would
    # no longer be a straight slice of the original.
    kept: list[str] = []
    used = 0
    for sentence in sentences:
        used += word_count(sentence)
        if used > max_words:
            break
        kept.append(sentence)
    return kept


def _title_words(text: str) -> list[str]:
    """Lower-case words, "&" read as "and", brackets and punctuation dropped."""
    text = re.sub(r"\([^)]*\)", " ", text.replace("&", " and "))
    return re.findall(r"[^\W_]+", text.lower())


def drop_title_heading(sentences: list[str], title: str) -> list[str]:
    """Store blurbs sometimes open with the title as a heading
    ("ISLAM & HUMAN RIGHTS"). The intro has just read the title, so a first
    line that only repeats it is left out. Only a line with no full stop,
    and only when its words are the title's (all of them, or most of a long
    title), so a real first sentence is never lost."""
    if not sentences:
        return sentences
    first = sentences[0].strip()
    if first.endswith((".", "!", "?", "۔", "؟")):
        return sentences
    heading, words = _title_words(first), _title_words(title)
    if heading and words and (heading == words or (len(heading) >= 3 and heading == words[: len(heading)])):
        return sentences[1:]
    return sentences


def build_script(book: Book, length_seconds: int, words_per_second: float = WORDS_PER_SECOND, reserve: float = 0.0) -> Script:
    # The app offers LENGTHS for one book; a book list makes shorter clips.
    if not 10 <= length_seconds <= LENGTHS[-1]:
        raise ValueError(f"length must be between 10 and {LENGTHS[-1]} seconds")

    intro = build_intro(book)
    budget = int((length_seconds - TAIL_SECONDS - reserve) * words_per_second) - word_count(" ".join(intro))
    sentences = drop_title_heading(split_sentences(book.narration_blurb().value), book.narration_title().value)
    kept = trim_to_budget(sentences, max(budget, 0))
    return Script(intro=intro, sentences=tuple(kept), dropped=len(sentences) - len(kept))
