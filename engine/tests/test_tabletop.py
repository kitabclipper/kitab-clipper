"""The On a table look: the cover is only scaled, the camera keeps it whole
and centred, and the look needs no stock pictures."""

import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from kitab import render, scenes, tabletop
from kitab.voice import Word


class TableTop(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        rng = np.random.default_rng(3)
        self.cover = self.dir / "cover.png"
        Image.fromarray(rng.integers(0, 255, (900, 600, 3), dtype=np.uint8)).save(self.cover)

    def tearDown(self):
        self.tmp.cleanup()

    def test_cover_in_the_still_is_the_cover_only_scaled(self):
        still = self.dir / "table.png"  # lossless, so the check can be exact
        place = tabletop.compose(self.cover, still, seed=1)
        x, y = round(place.x * tabletop.SCALE), round(place.y * tabletop.SCALE)
        w, h = round(place.w * tabletop.SCALE), round(place.h * tabletop.SCALE)
        expected = np.asarray(Image.open(self.cover).convert("RGB").resize((w, h), Image.LANCZOS))
        got = np.asarray(Image.open(still).convert("RGB"))[y:y + h, x:x + w]
        # Every pixel of the cover is the cover's own, scaled: nothing drawn over it.
        np.testing.assert_array_equal(got, expected)

    def test_book_fits_safe_area_and_stays_above_captions_at_strongest_zoom(self):
        for size in [(600, 900), (900, 900), (400, 1000)]:
            Image.new("RGB", size, "red").save(self.cover)
            place = tabletop.placement(self.cover)
            x, y, w, h = tabletop.zoomed_rect(place, tabletop.ZOOM["strong"])
            self.assertGreaterEqual(x, render.SAFE_LEFT)
            self.assertLessEqual(x + w, render.SAFE_RIGHT)
            self.assertGreaterEqual(y, render.SAFE_TOP)
            self.assertLessEqual(y + h, render.CAPTION_TOP)

    def test_camera_keeps_the_cover_centre_still(self):
        place = tabletop.placement(self.cover)
        x, y, w, h = tabletop.zoomed_rect(place, 1.2)
        self.assertAlmostEqual(x + w / 2, place.focus[0])
        self.assertAlmostEqual(y + h / 2, place.focus[1])
        self.assertAlmostEqual(w, place.w * 1.2)

    def test_table_is_one_scene_and_needs_no_stock(self):
        words = [Word("Title", 0.0, 0.5, 0), Word("Blurb", 1.0, 1.5, 1), Word("words", 6.0, 6.5, 2)]
        segs = scenes.plan(words, 1, 20.0, "table")
        self.assertEqual([(s.kind, s.start, s.end) for s in segs], [("table", 0.0, 20.0)])
        self.assertIn("table", scenes.LAYOUTS)


if __name__ == "__main__":
    unittest.main()
