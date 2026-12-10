"""Words for posting: built only from the book's own details."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from kitab import paths, posting
from kitab.book import Sourced, add_book, load_book, update_book


class PostTexts(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        for name, value in (("DATA", tmp), ("BOOKS", tmp / "books"), ("RENDERS", tmp / "renders")):
            p = mock.patch.object(paths, name, value)
            p.start()
            self.addCleanup(p.stop)
        (tmp / "books").mkdir()
        cover = tmp / "c.png"
        Image.new("RGB", (60, 90), "navy").save(cover)
        self.book = add_book(Sourced("A <Great> Book"), Sourced("An Author"), Sourced(""),
                             Sourced("THE HEADING. The first real sentence of the blurb is here. A second one."), cover)

    def test_no_link_line_without_a_link(self):
        t = posting.texts(self.book)
        self.assertNotIn("Find it at", t["tiktok"]["caption"])
        self.assertIn("The first real sentence of the blurb is here.", t["tiktok"]["caption"])
        self.assertNotIn("THE HEADING", t["tiktok"]["caption"])

    def test_link_and_tags(self):
        update_book(self.book.book_id, {"store_url": "https://amibookstore.us/products/a-book"})
        book = load_book(self.book.book_id, check_cover=False)
        t = posting.texts(book, tags="books booktok")
        self.assertIn("Find it at https://amibookstore.us/products/a-book", t["tiktok"]["caption"])
        self.assertTrue(t["tiktok"]["caption"].endswith("#books #booktok"))
        self.assertTrue(t["youtube"]["description"].endswith("#Shorts"))

    def test_youtube_rules(self):
        t = posting.texts(self.book)
        self.assertNotIn("<", t["youtube"]["title"] + t["youtube"]["description"])
        long = posting.texts(load_book(self.book.book_id, check_cover=False), template="{title} " * 400)
        self.assertLessEqual(len(long["youtube"]["description"]), posting.YT_DESC_MAX)
        self.assertLessEqual(len(long["tiktok"]["caption"]), posting.TIKTOK_MAX)

    def test_custom_template(self):
        t = posting.texts(self.book, template="New: {title}\n{hook}")
        self.assertEqual(t["tiktok"]["caption"], "New: A <Great> Book\nThe first real sentence of the blurb is here.")

    def test_posted_log(self):
        posting.mark(self.book.book_id, 30, "tiktok", True)
        posting.mark(self.book.book_id, 30, "youtube", True)
        posting.mark(self.book.book_id, 30, "tiktok", False)
        self.assertEqual([e["site"] for e in posting.for_book(self.book.book_id)], ["youtube"])
        with self.assertRaises(ValueError):
            posting.mark(self.book.book_id, 30, "facebook", True)


if __name__ == "__main__":
    unittest.main()
