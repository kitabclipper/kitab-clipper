"""The On a table look: the cover is only warped as a whole picture, it stays
inside the safe area for the whole camera move, the options behave, and the
look needs no stock pictures."""

import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from kitab import scenes, tabletop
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

    def _scene(self, **options):
        motion = options.pop("motion", "strong")
        return tabletop.make_scene(self.cover, 1, None, 4.0, motion, tabletop.Options(**options))

    def test_cover_in_a_frame_is_the_cover_only_warped_whole(self):
        for low in (False, True):
            scene = self._scene(low=low)
            for t in (0.0, 2.0, 4.0):
                got = np.asarray(scene.frame(t))
                ref = Image.new("RGBA", (tabletop.W, tabletop.H), (0, 0, 0, 0))
                scene._warp(ref, scene._cover_rgba, scene.cover_quad(t), Image.BICUBIC)
                inside = np.asarray(ref.getchannel("A").point(lambda a: 255 if a == 255 else 0)
                                    .filter(ImageFilter.MinFilter(5))) > 0
                self.assertGreater(inside.sum(), 100_000)
                # Every pixel inside the cover is the cover's own: nothing drawn over it.
                np.testing.assert_array_equal(got[inside], np.asarray(ref.convert("RGB"))[inside])

    def test_light_option_is_off_by_default_and_only_then_touches_the_cover(self):
        self.assertFalse(tabletop.Options.parse({}).light)
        plain, lit = self._scene(), self._scene(light=True)
        a, b = np.asarray(plain.frame(1.5), np.int16), np.asarray(lit.frame(1.5), np.int16)
        self.assertGreater(np.abs(a - b).max(), 10)

    def test_moving_library_slides_even_when_the_camera_is_still(self):
        self.assertFalse(tabletop.Options.parse({}).moving)
        self.assertTrue(tabletop.Options.parse({"background": "library"}).moving)
        pic = self.dir / "shelves.png"
        rng = np.random.default_rng(3)
        Image.fromarray(rng.integers(0, 255, (400, 600, 3), dtype=np.uint8)).save(pic)
        scene = tabletop.make_scene(self.cover, 1, pic, 4.0, "off", tabletop.Options(moving=True))
        a, b = np.asarray(scene.frame(0.0), np.int16), np.asarray(scene.frame(3.0), np.int16)
        self.assertGreater(np.abs(a[60:300] - b[60:300]).mean(), 3)  # the shelves above the book moved
        x, y, w, h = (int(v) for v in scene.cover_box(0.0))
        inner = (slice(y + 8, y + h - 8), slice(x + 8, x + w - 8))
        self.assertEqual(np.abs(a[inner] - b[inner]).max(), 0)  # the cover did not

    def test_cover_stays_in_safe_area_above_captions_for_the_whole_move(self):
        for size in [(600, 900), (900, 900), (400, 1000), (1000, 700)]:
            Image.new("RGB", size, "red").save(self.cover)
            for motion in tabletop.MOVES:
                for low in (False, True):
                    scene = self._scene(motion=motion, low=low)
                    for t in np.linspace(0, scene.seconds, 9):
                        x, y, w, h = scene.cover_box(float(t))
                        self.assertGreaterEqual(x, tabletop.SAFE_LEFT, (size, motion, low, t))
                        self.assertLessEqual(x + w, tabletop.SAFE_RIGHT, (size, motion, low, t))
                        self.assertGreaterEqual(y, tabletop.SAFE_TOP, (size, motion, low, t))
                        self.assertLessEqual(y + h, tabletop.CAPTION_TOP, (size, motion, low, t))

    def test_camera_moves_in(self):
        scene = self._scene()
        self.assertGreater(scene.cover_box(4.0)[3], scene.cover_box(0.0)[3] * 1.15)
        still = self._scene(motion="off")
        self.assertAlmostEqual(still.cover_box(0.0)[3], still.cover_box(4.0)[3])

    def test_thickness(self):
        self.assertLess(tabletop.depth_ratio("thin"), tabletop.depth_ratio("medium"))
        self.assertLess(tabletop.depth_ratio("medium"), tabletop.depth_ratio("thick"))
        self.assertGreater(tabletop.depth_ratio("auto", "600"), tabletop.depth_ratio("auto", "150"))
        self.assertGreater(tabletop.depth_ratio("auto", "", "Islam (Hardcover)"), tabletop.depth_ratio("auto", "", "Islam"))
        self.assertEqual(tabletop.Options.parse({"thickness": "huge"}).thickness, "auto")

    def test_table_is_one_scene_and_needs_no_stock(self):
        words = [Word("Title", 0.0, 0.5, 0), Word("Blurb", 1.0, 1.5, 1), Word("words", 6.0, 6.5, 2)]
        segs = scenes.plan(words, 1, 20.0, "table")
        self.assertEqual([(s.kind, s.start, s.end) for s in segs], [("table", 0.0, 20.0)])
        self.assertIn("table", scenes.LAYOUTS)

    def test_table_and_scenes_opens_and_closes_on_the_table_with_pictures_between(self):
        words = [Word("The", 0.0, 0.4, 0), Word("Title", 0.4, 1.4, 0)]
        t = 1.6
        for sentence in (1, 2, 3):
            for _ in range(8):
                words.append(Word("word", t, t + 0.4, sentence))
                t += 0.45
        segs = scenes.plan(words, 1, t + 1.5, "tablescenes")
        kinds = [s.kind for s in segs]
        self.assertEqual(kinds[0], "table")
        self.assertEqual(kinds[-1], "table")
        self.assertIn("stock", kinds)
        self.assertNotIn("cover", kinds)
        # Full scenes is the same plan with the flat cover instead of the table.
        same = scenes.plan(words, 1, t + 1.5, "scenes")
        self.assertEqual([(s.start, s.end) for s in segs], [(s.start, s.end) for s in same])


if __name__ == "__main__":
    unittest.main()
