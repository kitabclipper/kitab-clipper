"""Checks for the rules that protect the book's text.

Run from the engine folder:  ..\\.venv\\Scripts\\python.exe -m unittest
"""

import unittest

from kitab.captions import MAX_CHARS, MAX_WORDS, group_words
from kitab.script import split_sentences, trim_to_budget, word_count
from kitab.voice import Word, time_words

TRICKY = (
    '"My dear Mr. Bennet," said his lady, "have you heard?" Mr. Bennet had not. '
    'Written by J. K. Rowling in 1997! "Who is it?" cried his wife. '
    "یہ کتاب اہم ہے۔ کیا آپ نے پڑھی؟ Yes (twice.) Done."
)


class SentenceSplit(unittest.TestCase):
    def test_never_changes_text(self):
        self.assertEqual(" ".join(split_sentences(TRICKY)), " ".join(TRICKY.split()))

    def test_abbreviations_and_initials_stay_joined(self):
        s = split_sentences(TRICKY)
        self.assertTrue(s[0].startswith('"My dear Mr. Bennet,"'))
        self.assertIn("J. K. Rowling in 1997!", s[2])

    def test_quote_then_lowercase_is_one_sentence(self):
        self.assertIn('"Who is it?" cried his wife.', split_sentences(TRICKY))

    def test_urdu_full_stop(self):
        self.assertIn("یہ کتاب اہم ہے۔", split_sentences(TRICKY))


class Trim(unittest.TestCase):
    SENTENCES = ["One two three.", "Four five six seven eight.", "Nine."]

    def test_result_is_prefix(self):
        for budget in range(0, 12):
            kept = trim_to_budget(self.SENTENCES, budget)
            self.assertEqual(kept, self.SENTENCES[: len(kept)])
            self.assertLessEqual(sum(map(word_count, kept)), budget)

    def test_stops_at_first_misfit(self):
        # "Nine." would fit in the leftover budget, but skipping ahead is not allowed.
        self.assertEqual(trim_to_budget(self.SENTENCES, 5), ["One two three."])

    def test_nothing_fits(self):
        self.assertEqual(trim_to_budget(self.SENTENCES, 2), [])


class Timing(unittest.TestCase):
    def test_words_in_order_and_inside_sentence(self):
        words = time_words("Hello, this is 432 pages. Mr. Smith agrees.", 2.0, 4.0, 0.1, 0.25, 1)
        self.assertEqual([w.text for w in words], "Hello, this is 432 pages. Mr. Smith agrees.".split())
        for a, b in zip(words, words[1:]):
            self.assertLessEqual(a.end, b.start + 1e-6)
        self.assertGreaterEqual(words[0].start, 2.0)
        self.assertLessEqual(words[-1].end, 6.0 + 1e-6)


class Grouping(unittest.TestCase):
    def test_groups_cover_every_word_once_in_limits(self):
        text = "It is a truth universally acknowledged, that a single man must be in want of a wife."
        words = [Word(t, i, i + 0.5, 1) for i, t in enumerate(text.split())]
        groups = group_words(words)
        self.assertEqual([w.text for g in groups for w in g], text.split())
        for g in groups:
            self.assertLessEqual(len(g), MAX_WORDS)
            if len(g) > 1:
                self.assertLessEqual(len(" ".join(w.text for w in g)), MAX_CHARS)


if __name__ == "__main__":
    unittest.main()
