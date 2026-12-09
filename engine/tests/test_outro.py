"""The outro: what is said, what is shown, and the store link field."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from kitab import outro, paths
from kitab.book import Sourced, add_book, load_book, update_book


class Words(unittest.TestCase):
    def test_site_is_said_not_spelled(self):
        self.assertEqual(outro.spoken_site("https://amibookstore.us/products/a-book"), "amibookstore dot u s")
        self.assertEqual(outro.spoken_site("https://www.alislam.org/library/"), "alislam dot org")

    def test_spoken_lines(self):
        link = "https://amibookstore.us/products/x"
        self.assertEqual(outro.spoken_lines(link, "Follow us.", False), ["Available at amibookstore dot u s."])
        self.assertEqual(outro.spoken_lines(link, "Follow us.", True), ["Available at amibookstore dot u s.", "Follow us."])
        self.assertEqual(outro.spoken_lines("", "Follow us.", True), ["Follow us."])

    def test_link_shown_as_given_and_wrapped_at_slashes(self):
        shown = outro.display_link("https://amibookstore.us/products/signs-of-the-living-god")
        self.assertEqual(shown, "amibookstore.us/products/signs-of-the-living-god")
        lines = outro.wrap_link(shown)
        self.assertEqual("".join(lines), shown)  # nothing added or lost
        self.assertEqual(lines, ["amibookstore.us/products/", "signs-of-the-living-god"])
        self.assertTrue(all(len(l) <= outro.LINK_CHARS for l in outro.wrap_link("a" * 80)))

    def test_events_only_for_what_there_is(self):
        none = outro.events(0, 3, "", "")
        self.assertEqual(none, [])
        both = outro.events(0, 3, "https://amibookstore.us/products/x", "Follow us.")
        # the gold rule, GET IT AT, the site, the rest of the link, the note
        self.assertEqual([e.style for e in both], ["OutroLabel", "OutroLabel", "OutroSite", "OutroLink", "OutroNote"])

    def test_link_split_keeps_it_exact(self):
        site, rest = outro.split_link("https://amibookstore.us/products/a-book")
        self.assertEqual((site, rest), ("amibookstore.us", "/products/a-book"))
        self.assertEqual(outro.split_link("https://amibookstore.us/"), ("amibookstore.us", ""))


class LinkField(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        for name, value in (("DATA", tmp), ("BOOKS", tmp / "books"), ("RENDERS", tmp / "renders")):
            p = mock.patch.object(paths, name, value)
            p.start()
            self.addCleanup(p.stop)
        (tmp / "books").mkdir()
        cover = tmp / "c.png"
        Image.new("RGB", (60, 90), "navy").save(cover)
        self.book = add_book(Sourced("B"), Sourced("A"), Sourced(""), Sourced("Blurb."), cover,
                             origin={"from": "store", "url": "https://amibookstore.us/products/b"})

    def test_store_link_from_history(self):
        self.assertEqual(load_book(self.book.book_id).link, "https://amibookstore.us/products/b")

    def test_unchanged_link_is_not_an_edit(self):
        b = update_book(self.book.book_id, {"store_url": "https://amibookstore.us/products/b"})
        self.assertEqual(len(b.history), 1)

    def test_new_link_and_bad_link(self):
        b = update_book(self.book.book_id, {"store_url": "https://example.org/b"})
        self.assertEqual(b.link, "https://example.org/b")
        with self.assertRaises(ValueError):
            update_book(self.book.book_id, {"store_url": "not a link"})


if __name__ == "__main__":
    unittest.main()
