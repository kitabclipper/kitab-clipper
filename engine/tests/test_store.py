"""Store picks: address checks, original cover links, sources, duplicates."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kitab import api, paths, store


class Addresses(unittest.TestCase):
    def test_resize_options_are_dropped(self):
        url = "https://amibookstore.us/cdn/shop/files/A.jpg?v=17&width=1920&crop=center"
        self.assertEqual(store.original_image_url(url), "https://amibookstore.us/cdn/shop/files/A.jpg?v=17")

    def test_other_sites_are_refused(self):
        for url in ("https://evil.example/a.jpg", "https://amibookstore.us.evil.example/a.jpg", "file:///C:/a.jpg"):
            with self.subTest(url=url), self.assertRaises(store.StoreError):
                store.original_image_url(url)

    def test_language_names(self):
        self.assertEqual([store.language_code(n) for n in ("Urdu", "farsi", "Swahili", "Klingon")], ["ur", "fa", "sw", None])

    def test_page_without_title_is_refused(self):
        with self.assertRaises(store.StoreError):
            store.prepare({"url": "https://amibookstore.us/products/x", "title": "", "image": "https://amibookstore.us/a.jpg"})


class AddFromStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.patch = mock.patch.object(paths, "BOOKS", root / "books")
        self.patch.start()
        self.cover = root / "c.jpg"
        self.cover.write_bytes(b"cover bytes")

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def test_sources_follow_what_the_person_changed(self):
        url = "https://amibookstore.us/products/a-book"
        data = api.cmd_add({
            "title": "A Book", "author": "Someone", "pages": "120", "blurb": "Store blurb.", "cover": str(self.cover),
            "store": {"url": url, "title": "A Book", "author": "عبد", "pages": "", "blurb": "Store blurb.", "isbn": "978-1"},
        })
        self.assertEqual(data["title"]["source"], "store")
        self.assertEqual(data["blurb"]["source"], "store")
        self.assertEqual(data["author"], {"value": "Someone", "source": "manual", "note": "changed from the store's text"})
        self.assertEqual(data["pages"]["source"], "manual")  # the store had none, so it was typed, not changed
        self.assertEqual(data["history"][0]["url"], url)
        self.assertEqual(store.already_added(url, ""), "A Book")
        self.assertEqual(store.already_added("https://amibookstore.us/products/other", "9781"), "A Book")
        self.assertIsNone(store.already_added("https://amibookstore.us/products/other", ""))


if __name__ == "__main__":
    unittest.main()
