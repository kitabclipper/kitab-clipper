"""Every video shows the back cover; the outro says the price; the title is
read without what is in parentheses."""

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np
from PIL import Image

from kitab import outro, scenes, tabletop
from kitab.book import Book, Sourced, normalize_price


def _book(title: str) -> Book:
    return Book("b", Sourced(title), Sourced("An Author"), Sourced(""), Sourced("Blurb."), "en", "cover.jpg", "x")


class Title(unittest.TestCase):
    def test_parentheses_are_not_read(self):
        self.assertEqual(_book("Islam and Human Rights (Hardcover)").spoken_title(), "Islam and Human Rights")
        self.assertEqual(_book("Life of Muhammad (sa) (Softcover) Vol 2").spoken_title(), "Life of Muhammad Vol 2")
        self.assertEqual(_book("Plain Title").spoken_title(), "Plain Title")
        self.assertEqual(_book("(Only brackets)").spoken_title(), "(Only brackets)")  # never read nothing

    def test_title_itself_is_unchanged(self):
        book = _book("Islam and Human Rights (Hardcover)")
        book.spoken_title()
        self.assertEqual(book.title.value, "Islam and Human Rights (Hardcover)")

    def test_intro_reads_the_short_title(self):
        from kitab.script import build_intro

        self.assertEqual(build_intro(_book("Islam and Human Rights (Hardcover)"))[0],
                         "Islam and Human Rights, by An Author.")


class Price(unittest.TestCase):
    def test_normalize(self):
        for raw, want in [("7", "$7.00"), ("7.0", "$7.00"), ("$7.00", "$7.00"), ("USD 12.5", "$12.50"),
                          ("1,250", "$1250.00"), ("", ""), ("  ", "")]:
            self.assertEqual(normalize_price(raw), want, raw)
        for bad in ("seven", "7.999", "-3"):
            with self.assertRaises(ValueError):
                normalize_price(bad)

    def test_spoken(self):
        self.assertEqual(outro.spoken_price("$7.00"), "7 dollars")
        self.assertEqual(outro.spoken_price("$1.00"), "1 dollar")
        self.assertEqual(outro.spoken_price("$12.50"), "12 dollars and 50 cents")
        self.assertEqual(outro.spoken_lines("https://amibookstore.us/products/x", "", False, "$7.00"),
                         ["Available for 7 dollars at amibookstore dot u s."])
        self.assertEqual(outro.spoken_lines("https://amibookstore.us/products/x", "", False),
                         ["Available at amibookstore dot u s."])

    def test_shown(self):
        texts = " ".join(e.text for e in outro.events(0, 3, "https://amibookstore.us/products/x", "", "$7.00"))
        self.assertIn("GET IT FOR $7.00 AT", texts)
        self.assertIn("GET IT FOR $7.00", " ".join(e.text for e in outro.events(0, 3, "", "", "$7.00")))
        self.assertNotIn("$", " ".join(e.text for e in outro.events(0, 3, "https://amibookstore.us/p/x", "")))

    def test_old_books_have_no_price(self):
        self.assertEqual(_book("T").price, "")


class BackCover(unittest.TestCase):
    def test_longest_shot_is_split_front_back_front(self):
        segs = [scenes.Segment("cover", 0.0, 24.0, ""), scenes.Segment("outro", 24.0, 28.0, "")]
        out, at = scenes.with_back_cover(segs)
        self.assertEqual([s.kind for s in out], ["cover", "back", "cover", "outro"])
        self.assertEqual(at, 1)
        self.assertAlmostEqual(out[1].length, scenes.BACK_SECONDS)
        self.assertEqual(out[0].start, 0.0)
        self.assertEqual(out[2].end, 24.0)
        for a, b in zip(out, out[1:]):
            self.assertAlmostEqual(a.end, b.start)

    def test_table_gets_the_back_on_the_table(self):
        out, at = scenes.with_back_cover([scenes.Segment("table", 0.0, 20.0, "")])
        self.assertEqual([s.kind for s in out], ["table", "tableback", "table"])

    def test_too_short_to_split(self):
        out, at = scenes.with_back_cover([scenes.Segment("cover", 0.0, 3.0, "")])
        self.assertIsNone(at)

    def test_back_on_the_table_shows_the_picture_exactly_and_in_the_safe_area(self):
        with tempfile.TemporaryDirectory() as tmp:
            pic = Path(tmp) / "back.png"
            rng = np.random.default_rng(5)
            Image.fromarray(rng.integers(0, 255, (900, 600, 3), dtype=np.uint8)).save(pic)
            for motion in tabletop.MOVES:
                for low in (False, True):
                    scene = tabletop.make_scene(pic, 1, None, 4.0, motion, tabletop.Options(low=low), back=True)
                    for t in np.linspace(0, 4.0, 5):
                        x, y, w, h = scene.cover_box(float(t))
                        where = (motion, low, t)
                        self.assertGreaterEqual(x, tabletop.SAFE_LEFT, where)
                        self.assertLessEqual(x + w, tabletop.SAFE_RIGHT, where)
                        self.assertGreaterEqual(y, tabletop.SAFE_TOP, where)
                        self.assertLessEqual(y + h, tabletop.CAPTION_TOP, where)
            # The picture is not mirrored on screen: dark on its left, bright on
            # its right, and the same way round in the frame.
            sided = np.zeros((900, 600, 3), np.uint8)
            sided[:, 300:] = 230
            Image.fromarray(sided).save(pic)
            scene = tabletop.make_scene(pic, 1, None, 4.0, "off", tabletop.Options(), back=True)
            frame = np.asarray(scene.frame(0.0), np.int16)
            x, y, w, h = (int(v) for v in scene.cover_box(0.0))
            row = frame[y + h // 2, x + 15:x + w - 15].mean(axis=1)
            self.assertLess(row[: len(row) // 4].mean() + 120, row[-len(row) // 4:].mean())

if __name__ == "__main__":
    unittest.main()
