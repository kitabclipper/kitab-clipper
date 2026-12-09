"""Holding back built-in pictures: never used in videos, still listed for review."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from kitab import stock


class HeldBack(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.pack, self.own = tmp / "pack", tmp / "own"
        self.pack.mkdir()
        for name in ("001.jpg", "002.jpg"):
            Image.new("RGB", (900, 1600), "navy").save(self.pack / name)
        (self.pack / "stock.json").write_text(json.dumps({"pictures": [
            {"file": "001.jpg", "tags": ["mosque"]}, {"file": "002.jpg", "tags": ["desert"]},
        ]}), encoding="utf-8")
        patches = [
            mock.patch.object(stock, "PACK_DIR", self.pack),
            mock.patch.object(stock, "OWN_DIR", self.own),
            mock.patch.object(stock, "HELD_BACK", self.own / "held-back.json"),
            mock.patch.object(stock.clip, "available", return_value=False),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_held_back_picture_is_never_picked(self):
        stock.set_held_back("pack/001.jpg", True)
        self.assertEqual([p.id for p in stock.library()], ["pack/002.jpg"])
        chosen = stock.pick(["a mosque at dawn", "a mosque at night"], "mosque", seed="x")
        self.assertNotIn("pack/001.jpg", {p.id for p in chosen})

    def test_review_list_still_shows_it(self):
        stock.set_held_back("pack/001.jpg", True)
        everything = {p.id: p.held_back for p in stock.library(include_held_back=True)}
        self.assertEqual(everything, {"pack/001.jpg": True, "pack/002.jpg": False})

    def test_put_back(self):
        stock.set_held_back("pack/001.jpg", True)
        stock.set_held_back("pack/001.jpg", False)
        self.assertEqual(len(stock.library()), 2)

    def test_files_untouched(self):
        before = (self.pack / "001.jpg").read_bytes()
        stock.set_held_back("pack/001.jpg", True)
        self.assertEqual((self.pack / "001.jpg").read_bytes(), before)

    def test_unknown_picture(self):
        with self.assertRaises(ValueError):
            stock.set_held_back("pack/999.jpg", True)


if __name__ == "__main__":
    unittest.main()
