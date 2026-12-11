"""Ken Burns on the book's own shots: a real zoom and drift, and the whole
cover always inside TikTok's safe area and above the captions."""

import tempfile
import unittest
from pathlib import Path

from PIL import Image

from kitab import render as R


class KenBurns(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cover = Path(self.tmp.name) / "cover.png"

    def tearDown(self):
        self.tmp.cleanup()

    def test_cover_always_whole_inside_the_safe_area(self):
        for size in [(600, 900), (720, 1000), (1000, 1000), (1000, 600), (400, 1000)]:
            Image.new("RGB", size).save(self.cover)
            for motion in ("gentle", "strong"):
                move = R.MOTION[motion]
                for k in range(4):
                    box = R._kb_plan(k, self.cover, move)[2]
                    for n in range(21):
                        at = 6.0 * n / 20
                        rect = R._through_view(R._grown_rect(self.cover, 6.0, at, move["grow_from"], box),
                                               R.ken_burns_view(k, self.cover, 6.0, at, move))
                        x, y, w, h = rect
                        where = (size, motion, k, at)
                        self.assertGreaterEqual(x, R.SAFE_LEFT - 1, where)
                        self.assertLessEqual(x + w, R.SAFE_RIGHT + 1, where)
                        self.assertGreaterEqual(y, R.SAFE_TOP - 1, where)
                        self.assertLessEqual(y + h, R.CAPTION_TOP + 1, where)

    def test_a_real_move_and_none_when_still(self):
        Image.new("RGB", (600, 900)).save(self.cover)
        self.assertGreaterEqual(R._kb_plan(0, self.cover, R.MOTION["gentle"])[0], 1.05)
        self.assertGreaterEqual(R._kb_plan(2, self.cover, R.MOTION["strong"])[0], 1.10)
        self.assertEqual(R._kb_plan(0, self.cover, R.MOTION["off"])[0], 1.0)
        self.assertEqual(R._ken_burns(0, self.cover, 5.0, R.MOTION["off"]), "")

    def test_ends_at_the_usual_full_size(self):
        Image.new("RGB", (600, 900)).save(self.cover)
        move = R.MOTION["gentle"]
        box = R._kb_plan(0, self.cover, move)[2]
        end = R._through_view(R._grown_rect(self.cover, 6.0, 6.0, move["grow_from"], box),
                              R.ken_burns_view(0, self.cover, 6.0, 6.0, move))
        full = R._grown_rect(self.cover, 6.0, 6.0, move["grow_from"])
        self.assertAlmostEqual(end[3], full[3], delta=full[3] * 0.02)


if __name__ == "__main__":
    unittest.main()
