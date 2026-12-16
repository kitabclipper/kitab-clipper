"""Book lists: the checks, the cards and the words for posting."""

import tempfile
import unittest
from pathlib import Path

from PIL import Image

from kitab import lists
from kitab.book import Sourced

from test_edit_and_honorifics import LibraryTest


class Checks(unittest.TestCase):
    def test_counts_and_length(self):
        lists.check(["a", "b"], 30)
        for ids, per, words in ((["a"], 30, "at least"), (list("abcdef"), 20, "at most"),
                                (["a", "a"], 30, "twice"), (["a", "b"], 25, "one of"), (list("abcde"), 45, "3 minutes")):
            with self.assertRaises(ValueError) as e:
                lists.check(ids, per)
            self.assertIn(words, str(e.exception))


class Cards(LibraryTest):
    def setUp(self):
        super().setUp()
        Image.new("RGB", (400, 600), (30, 90, 160)).save(self.cover, "PNG")

    def test_cards_and_texts(self):
        a = self.add(title=Sourced("First Book"), price="7", origin={"from": "store", "url": "https://amibookstore.us/products/first"})
        b = self.add(title=Sourced("Second Book"), price="5", was_price="8", origin={"from": "store", "url": "https://amibookstore.us/products/second"})
        with tempfile.TemporaryDirectory() as tmp:
            for make in (lambda out: lists.title_card([a, b], "Two good books", out),
                         lambda out: lists.closing_card([a, b], "amibookstore.us", out)):
                out = make(Path(tmp) / "card.jpg")
                with Image.open(out) as im:
                    self.assertEqual(im.size, (1080, 1920))
        texts = lists.post_texts([a, b], "Two good books", "#books")
        caption = texts["tiktok"]["caption"]
        self.assertTrue(caption.startswith("Two good books\n\n1. First Book by An Author\n2. Second Book by An Author"))
        self.assertIn("2. amibookstore.us/products/second", caption)
        self.assertEqual(texts["youtube"]["title"], "Two good books")
        self.assertTrue(texts["youtube"]["description"].endswith("#Shorts"))
        self.assertEqual(texts["instagram"]["caption"], caption)


if __name__ == "__main__":
    unittest.main()
