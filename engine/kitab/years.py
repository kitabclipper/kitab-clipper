"""Years read the way people say them.

The voices read "1896" as "one thousand eight hundred ninety-six". Written
in a blurb, a four-digit number from 1100 to 2099 is almost always a year,
so it is spelled out for the voice as "eighteen ninety-six". Captions keep
the digits as written. A count stays a count: "1896 pages" is untouched.
"""

from __future__ import annotations

import re

_ONES = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
         "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_TENS_PLURAL = {"twenty": "twenties", "thirty": "thirties", "forty": "forties", "fifty": "fifties", "sixty": "sixties",
                "seventy": "seventies", "eighty": "eighties", "ninety": "nineties", "hundred": "hundreds"}

# After these words a number is a count, not a year.
_COUNTED = re.compile(
    r"\s*(?:pages?|books?|copies|volumes?|people|persons|men|women|children|members|years?|verses?|"
    r"words?|letters?|times|miles?|km|kilometres?|kilometers?|dollars?|pounds?|rupees?|%|percent)\b",
    re.I)

_YEAR = re.compile(r"(?<![\d$£€.,])(1[1-9]\d\d|20\d\d)(s|['’]s)?(?![\d%]|[.,]\d)")
# "1835-1908", "1835–1908": a span of years, read "1835 to 1908".
_SPAN = re.compile(r"(?<![\d$£€.,])(1[1-9]\d\d|20\d\d)\s*[-–—]\s*(1[1-9]\d\d|20\d\d)(?![\d%]|[.,]\d)")


def _two(n: int) -> str:
    """0-99 in words: 5 -> "five", 96 -> "ninety-six"."""
    if n < 20:
        return _ONES[n]
    tens, ones = divmod(n, 10)
    return _TENS[tens] + (f"-{_ONES[ones]}" if ones else "")


def year_words(year: int, plural: bool = False) -> str:
    """1896 -> "eighteen ninety-six", 1900 -> "nineteen hundred",
    1905 -> "nineteen oh five", 2000 -> "two thousand",
    2008 -> "two thousand eight", 2024 -> "twenty twenty-four"."""
    hi, lo = divmod(year, 100)
    if year % 1000 == 0:
        words = f"{_ONES[year // 1000]} thousand"
    elif 2000 < year < 2010:
        words = f"two thousand {_ONES[lo]}"
    elif lo == 0:
        words = f"{_two(hi)} hundred"
    elif lo < 10:
        words = f"{_two(hi)} oh {_ONES[lo]}"
    else:
        words = f"{_two(hi)} {_two(lo)}"
    if plural:  # "1890s" -> "eighteen nineties"
        last = words.rsplit(" ", 1)[-1].rsplit("-", 1)[-1]
        if last in _TENS_PLURAL:
            words = words[: len(words) - len(last)] + _TENS_PLURAL[last]
        else:  # "2000s" -> "two thousands", "1905s" is not written
            words += "s"
    return words


def say_years(text: str) -> str:
    """Spell out the years in a sentence for the voice."""
    text = _SPAN.sub(lambda m: f"{m[1]} to {m[2]}", text)

    def swap(m: re.Match) -> str:
        if not m[2] and _COUNTED.match(text, m.end()):
            return m[0]
        return year_words(int(m[1]), plural=bool(m[2]))

    return _YEAR.sub(swap, text)
