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
            for motion in ("gentle", "strong", "fast"):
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

    def test_fast_is_a_bigger_move_than_strong(self):
        def growth(k, motion):
            # How much bigger the cover is on screen at the end of a shot than at its start.
            move = R.MOTION[motion]
            box = R._kb_plan(k, self.cover, move)[2]
            h = [R._through_view(R._grown_rect(self.cover, 6.0, at, move["grow_from"], box),
                                 R.ken_burns_view(k, self.cover, 6.0, at, move))[3] for at in (0.0, 6.0)]
            return h[1] / h[0]

        for size in [(600, 900), (1000, 1000), (1000, 600)]:
            Image.new("RGB", size).save(self.cover)
            for k in range(4):
                self.assertGreater(growth(k, "fast"), growth(k, "strong") + 0.03, (size, k))

    def test_moving_library_pans_and_fills_the_screen(self):
        import subprocess

        import numpy as np

        from kitab import paths

        pic = Path(self.tmp.name) / "library.png"
        rng = np.random.default_rng(1)
        Image.fromarray(rng.integers(0, 255, (300, 450, 3), dtype=np.uint8)).save(pic)
        clip = R.make_library_background(pic, 2.0, Path(self.tmp.name) / "library.mp4")
        frames = []
        for n in (0, 30):
            raw = subprocess.run([str(paths.FFMPEG), "-v", "error", "-i", str(clip), "-vf", f"select=eq(n\\,{n})",
                                  "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                                 capture_output=True, check=True).stdout
            self.assertEqual(len(raw), R.WIDTH * R.HEIGHT)
            frames.append(np.frombuffer(raw, np.uint8).reshape(R.HEIGHT, R.WIDTH).astype(int))
        # One second in, the view has moved LIBRARY_PAN pixels a frame to the right.
        shift = R.LIBRARY_PAN * 30
        a, b = frames[0][600:1300, 300 + shift:700 + shift], frames[1][600:1300, 300:700]
        self.assertLess(np.abs(a - b).mean(), 6)
        self.assertGreater(np.abs(frames[0] - frames[1]).mean(), 6)


if __name__ == "__main__":
    unittest.main()
