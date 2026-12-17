"""Islamic honorifics: shown as written, read out in full.

Blurbs write honorifics in short form: "(sa)", "PBUH", "(as)", "R.A.", or
the Arabic signs such as ﷺ. Captions keep exactly what the book says. Only
the voice reads the full phrase, because a voice saying "P B U H" or
"open bracket S A" would be wrong and disrespectful.

Matching rules:
  * parenthesised forms in any case: (sa) (SA) (saw) (as) (ra) (rh) (aba)
  * dotted forms: R.A.  A.S.  S.A.W.  P.B.U.H.  R.H.
  * a few bare upper-case forms that cannot be ordinary words: PBUH, SAW,
    SAWS, SWT, ATBA. Bare "AS" or "RA" are never touched, because "as" is
    an English word.
  * the Arabic honorific signs, alone or attached to a name.
"""

from __future__ import annotations

import re

# Spoken form for each honorific. Keys are the short form in lower case
# without dots or brackets. English meanings, not Arabic transliteration:
# the narration voice is English and pronounces these clearly, while
# "radiyallahu anhu" comes out with the stress in odd places.
# {him} and {his} are filled in for the person being honoured (see _person).
SPOKEN: dict[str, str] = {
    # The Holy Prophet Muhammad
    "sa": "peace and blessings of Allah be upon him",
    "saw": "peace and blessings of Allah be upon him",
    "saws": "peace and blessings of Allah be upon him",
    "pbuh": "peace be upon him",
    # Prophets, and the Promised Messiah
    "as": "peace be upon {him}",
    # Companions and the Khulafa
    "ra": "may Allah be pleased with {him}",
    # Righteous people who have passed away
    "rh": "may Allah have mercy on {him}",
    # The present Khalifa (ayyadahullahu ta'ala binasrihil aziz)
    "aba": "may Allah be his Helper",
    "atba": "may Allah be his Helper",
    # Allah
    "swt": "glorified and exalted is He",
    "jj": "glorious is His majesty",
}

# ---------- who is being honoured ----------
#
# (as), (ra) and (rh) change with the person: "pleased with him", "with her",
# "with them". The person is read from the few words before the honorific,
# back to the end of the previous sentence or the previous honorific.
# Order matters: two people joined by "and" are plural even if one is a
# woman; otherwise a woman's name or title makes it "her"; otherwise "him",
# which is right for most uses in these books.

GENDERED = {"as", "ra", "rh"}

PRONOUNS = {
    "m": {"him": "him", "his": "his"},
    "f": {"him": "her", "his": "her"},
    "p": {"him": "them", "his": "their"},
}

FEMALE = {
    # titles and roles
    "umm", "ummul", "ummulmomineen", "ummul-momineen", "bibi", "sayyida", "sayyidah",
    "begum", "amma", "ammajan", "mother", "wife", "wives", "daughter", "sister", "lady",
    # names
    "aisha", "ayesha", "aishah", "khadija", "khadijah", "fatima", "fatimah", "maryam", "mary",
    "hafsa", "hafsah", "zainab", "zaynab", "ruqayya", "ruqayyah", "kulthum", "asma", "sumayya",
    "sumayyah", "hajira", "hajra", "hagar", "asiya", "asiyah", "safiyya", "safiyyah", "sauda",
    "sawda", "maimuna", "maymunah", "juwairiyya", "halima", "halimah", "amina", "aminah",
    "sarah", "hawwa", "eve", "nusrat", "mubaraka", "salma", "rabia",
}

PLURAL = {
    "companions", "sahaba", "sahabah", "followers", "family", "prophets", "messengers",
    "khulafa", "caliphs", "martyrs", "believers", "both", "all",
}

_BOUNDARY = re.compile(r"[.!?;:۔؟]")
# "Abu Bakr and Umar": a name, "and", another name. The first name must be
# in the window too; "(sa) and Ali (ra)" is one person per honorific.
_AND_NAME = re.compile(r"[A-Za-z]\s*,?\s+(?:and|&)\s+(?:the\s+)?(?:Hazrat\s+|Prophet\s+|Imam\s+)?[A-Z]")
_WORD = re.compile(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*")


def _person(before: str) -> str:
    """'m', 'f' or 'p' for the words that lead up to an honorific."""
    cut = max((m.end() for m in _BOUNDARY.finditer(before)), default=0)
    window = before[cut:]
    # "Islam and Human Rights, by The Promised Messiah (as)": the person is
    # the one named after "by"; the title before it is not about them.
    by = list(re.finditer(r"\bby\b", window, re.I))
    if by:
        window = window[by[-1].end():]
    words = [w.lower() for w in _WORD.findall(window)][-6:]
    if _AND_NAME.search(window) or PLURAL & set(words):
        return "p"
    if FEMALE & {w.replace("’", "'") for w in words[-4:]}:
        return "f"
    return "m"

# Arabic honorific signs, mapped to the key whose spoken form they share.
SIGNS = {
    "ﷺ": "sa",   # ﷺ  sallallahu alaihi wa sallam
    "ؐ": "sa",   # ؐ   small sign of the same phrase
    "ؑ": "as",   # ؑ   alaihis salam
    "ؓ": "ra",   # ؓ   radiyallahu anhu
    "ؒ": "rh",   # ؒ   rahmatullah alaih
    "ﷻ": "jj",   # ﷻ  jalla jalaluhu
}

_BARE_UPPER = {"PBUH", "SAW", "SAWS", "SWT", "ATBA"}

# The short forms that also appear with dots ("R.A."); used by the sentence
# splitter so "Umar R.A. said" is not cut in two.
DOTTED = {"r.a", "a.s", "s.a", "s.a.w", "s.a.w.s", "p.b.u.h", "r.h", "s.w.t", "a.b.a"}

_KEY = r"(?:sa|saw|saws|pbuh|as|ra|rh|aba|atba|swt|jj)"
_PATTERN = re.compile(
    r"\((" + _KEY + r")\)"                                  # (sa)
    r"|(?<![\w.])((?:[A-Za-z]\.){2,5})(?=[\s,;:)!?]|$)"     # R.A.  S.A.W.
    r"|(?<![\w])(" + "|".join(_BARE_UPPER) + r")(?![\w])"   # PBUH
    r"|([" + "".join(SIGNS) + r"])",                        # ﷺ
    re.IGNORECASE,
)


def _key_for(match: re.Match) -> str | None:
    paren, dotted, bare, sign = match.groups()
    if paren:
        return paren.lower()
    if dotted:
        key = dotted.replace(".", "").lower()
        return key if dotted.lower().rstrip(".") in DOTTED else None
    if bare:
        return bare.lower() if bare.isupper() else None
    if sign:
        return SIGNS[sign]
    return None


def speakable(text: str) -> str:
    """The text as the voice should say it. Display text is never changed."""

    previous_end = 0

    def swap(match: re.Match) -> str:
        nonlocal previous_end
        key = _key_for(match)
        spoken = SPOKEN.get(key or "", "").strip()
        start, end = match.span()
        # The person lookup never reaches back past an earlier honorific:
        # "Muhammad (sa) and Ali (ra)" is about Ali alone.
        before = text[previous_end:start]
        previous_end = end
        if not spoken:
            return match.group(0)
        if key in GENDERED:
            spoken = spoken.format(**PRONOUNS[_person(before)])
        # Read mid-sentence like a person would, as an aside between pauses:
        # "Muhammad's, peace and blessings of Allah be upon him, exemplary conduct".
        prev = text[:start].rstrip()[-1:]
        lead = ", " if prev.isalnum() or prev in "’'" else ""
        rest = text[end:].lstrip()
        if match.group(2) and not rest:
            tail = "."  # "Umar R.A." at the end: the dot was also the full stop.
        else:
            tail = "," if rest[:1].isalnum() else ""
        return f"{lead}{spoken}{tail}"

    # A space before an added comma ("Ahmad , may Allah") is dropped.
    return re.sub(r"\s+,", ",", _PATTERN.sub(swap, text))


def protected_spans(text: str) -> list[tuple[int, int]]:
    """Character ranges a translator must leave alone (signs and short forms)."""
    return [m.span() for m in _PATTERN.finditer(text) if _key_for(m)]
