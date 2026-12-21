"""The drawn bookcase opening, and names and numerals said right."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

from kitab import bookcase, paths, say_as, shelves
from kitab.deepgram_voice import _names_for
from kitab.voice import for_voice


class Shelves(unittest.TestCase):
    def test_same_book_same_bookcase_and_room_for_the_book(self):
        a, x, y, room = shelves.draw(7, 540, 960, 130)
        b, *_ = shelves.draw(7, 540, 960, 130)
        self.assertEqual(a.tobytes(), b.tobytes())
        self.assertNotEqual(a.tobytes(), shelves.draw(8, 540, 960, 130)[0].tobytes())
        px = np.asarray(a, float).mean(axis=2)
        free = px[int(y - room * 0.5):int(y - room * 0.2), int(x - 50):int(x + 50)]
        beside = px[int(y - room * 0.5):int(y - room * 0.2), 40:int(x - 80)]
        self.assertLess(free.mean(), beside.mean() * 0.7)  # only the dark back of the case

    def test_the_cover_ends_whole_and_uncoloured_where_the_video_needs_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            cover = Path(tmp) / "cover.png"
            art = np.zeros((600, 400, 3), np.uint8); art[:300, :200] = (200, 40, 40); art[300:, 200:] = (40, 60, 200)
            art[:300, 200:] = (230, 220, 200); art[300:, :200] = (30, 120, 60)
            Image.fromarray(art).save(cover)
            out = bookcase.make_clip(cover, (240, 300, 600, 900), Path(tmp) / "o.mp4", 3, seconds=1.6)
            last = Path(tmp) / "last.png"
            subprocess.run([str(paths.FFMPEG), "-v", "error", "-y", "-sseof", "-0.05", "-i", str(out), "-update", "1", str(last)], check=True)
            end = np.asarray(Image.open(last).convert("RGB"), int)
        for (x, y), colour in {(390, 525): (200, 40, 40), (690, 525): (230, 220, 200), (390, 975): (30, 120, 60), (690, 975): (40, 60, 200)}.items():
            self.assertLess(np.abs(end[y, x] - np.array(colour)).max(), 14, (x, y))


class SaidRight(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(say_as, "_rules", lambda: []); patch.start(); self.addCleanup(patch.stop)

    def test_part_numbers(self):
        self.assertEqual(for_voice("Parts I and II were authored"), "Parts one and two were authored")
        self.assertEqual(for_voice("Volume IV"), "Volume four")
        for same in ("I and my brother", "the book I wrote", "King Charles II"):
            self.assertEqual(for_voice(same), same)

    def test_a_missing_space_after_a_full_stop(self):
        self.assertIn("upon him. Hadrat", for_voice("its Founder(sa).Hadrat Mirza"))
        for same in ("Dr. Smith", "the U.S. army", "at amibookstore.us today"):
            self.assertEqual(for_voice(same), same)

    def test_names_for_karim_only(self):
        self.assertEqual(_names_for("flux-karim-en", "Mirza Ghulam Ahmad of Qadian"), "Mirza Ghulaam Ahmad of Kaadiyaan")
        self.assertEqual(_names_for("flux-rohan-en", "Ghulam of Qadian"), "Ghulam of Qadian")


if __name__ == "__main__":
    unittest.main()
