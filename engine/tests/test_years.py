"""Years are read the way people say them; counts stay counts."""

import unittest

from kitab.voice import for_voice
from kitab.years import say_years, year_words


class Years(unittest.TestCase):
    def test_year_words(self):
        for year, words in ((1896, "eighteen ninety-six"), (1900, "nineteen hundred"), (1905, "nineteen oh five"),
                            (1974, "nineteen seventy-four"), (2000, "two thousand"), (2008, "two thousand eight"),
                            (2010, "twenty ten"), (2024, "twenty twenty-four"), (1100, "eleven hundred")):
            self.assertEqual(year_words(year), words)
        self.assertEqual(year_words(1890, plural=True), "eighteen nineties")

    def test_in_a_sentence(self):
        self.assertEqual(say_years("Written in 1896 in Qadian."), "Written in eighteen ninety-six in Qadian.")
        self.assertEqual(say_years("In the 1890s."), "In the eighteen nineties.")
        self.assertEqual(say_years("(1893–1985) dispels"), "(eighteen ninety-three to nineteen eighty-five) dispels")

    def test_counts_and_money_stay_numbers(self):
        for text in ("It has 1896 pages.", "It costs $1896.", "1,896 people came.", "Over 1500 copies.", "12.1896 m"):
            self.assertEqual(say_years(text), text)

    def test_voice_gets_it(self):
        self.assertEqual(for_voice("In 1896 (as) he wrote."), "In eighteen ninety-six, peace be upon him, he wrote.")


if __name__ == "__main__":
    unittest.main()
