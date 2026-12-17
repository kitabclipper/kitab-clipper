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


# ---------- Urdu ----------
#
# Deepgram's Urdu voice reads digits but not yet as years ("1896" comes out
# garbled), so years are written out in words, as an Urdu reader says them:
# 1896 is "اٹھارہ سو چھیانوے" (eighteen hundred ninety-six), 2024 is
# "دو ہزار چوبیس" (two thousand twenty-four). Urdu's 1 to 99 are not built
# from tens and ones, so each has its own word.

_UR_1_99 = (
    "ایک دو تین چار پانچ چھ سات آٹھ نو دس "
    "گیارہ بارہ تیرہ چودہ پندرہ سولہ سترہ اٹھارہ انیس بیس "
    "اکیس بائیس تئیس چوبیس پچیس چھبیس ستائیس اٹھائیس انتیس تیس "
    "اکتیس بتیس تینتیس چونتیس پینتیس چھتیس سینتیس اڑتیس انتالیس چالیس "
    "اکتالیس بیالیس تینتالیس چوالیس پینتالیس چھیالیس سینتالیس اڑتالیس انچاس پچاس "
    "اکاون باون ترپن چون پچپن چھپن ستاون اٹھاون انسٹھ ساٹھ "
    "اکسٹھ باسٹھ ترسٹھ چونسٹھ پینسٹھ چھیاسٹھ سڑسٹھ اڑسٹھ انہتر ستر "
    "اکہتر بہتر تہتر چوہتر پچہتر چھہتر ستتر اٹھتر اناسی اسی "
    "اکیاسی بیاسی تراسی چوراسی پچاسی چھیاسی ستاسی اٹھاسی نواسی نوے "
    "اکانوے بانوے ترانوے چورانوے پچانوے چھیانوے ستانوے اٹھانوے ننانوے"
).split()
assert len(_UR_1_99) == 99

# Urdu text may use Western digits, Urdu digits (۱۸۹۶) or Arabic ones (١٨٩٦).
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
# "1896ء": the mark after a year means AD, said "عیسوی".
_UR_YEAR = re.compile(r"(?<![\d۰-۹٠-٩])([1۱١][0-9۰-۹٠-٩]{3}|[2۲٢][0۰٠][0-9۰-۹٠-٩]{2})(?![\d۰-۹٠-٩])(\s?ء)?")
# After these words a number is a count: pages, books, people, rupees, copies.
_UR_COUNTED = re.compile(r"\s*(?:صفحات|صفحے|کتابیں|کتب|لوگ|افراد|روپے|نسخے|سال)")


def urdu_number(n: int) -> str:
    """1 to 9999 in Urdu words, the way years are said."""
    if 1 <= n <= 99:
        return _UR_1_99[n - 1]
    if 2000 <= n <= 2999:  # two thousand ...
        rest = n - 2000
        return "دو ہزار" + (f" {_UR_1_99[rest - 1]}" if rest else "")
    hundreds, rest = divmod(n, 100)  # 1896: eighteen hundred ninety-six
    return f"{urdu_number(hundreds)} سو" + (f" {_UR_1_99[rest - 1]}" if rest else "")


def say_years_urdu(text: str) -> str:
    """Spell out the years in an Urdu sentence for the voice. Counts stay."""

    def swap(m: re.Match) -> str:
        year = int(m[1].translate(_DIGITS))
        if not 1100 <= year <= 2099 or _UR_COUNTED.match(text, m.end()):
            return m[0]
        return urdu_number(year) + (" عیسوی" if m[2] else "")

    return _UR_YEAR.sub(swap, text)
