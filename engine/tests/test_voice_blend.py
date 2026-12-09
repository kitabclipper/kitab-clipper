"""Voice blends: two Kokoro voices mixed by weight."""

import unittest

from kitab.voice import MALE_CANDIDATES, parse_blend, voice_label


class Blend(unittest.TestCase):
    def test_plain_name(self):
        self.assertEqual(parse_blend("am_michael"), [("am_michael", 1.0)])

    def test_weights_add_to_one(self):
        parts = parse_blend("am_michael:6+am_fenrir:4")
        self.assertEqual([n for n, _ in parts], ["am_michael", "am_fenrir"])
        self.assertAlmostEqual(sum(w for _, w in parts), 1.0)
        self.assertAlmostEqual(parts[0][1], 0.6)

    def test_bad_weights(self):
        for bad in ("am_michael:0", "am_michael:-1+am_fenrir:2"):
            with self.assertRaises(ValueError):
                parse_blend(bad)

    def test_labels(self):
        self.assertEqual(voice_label("am_michael:6+am_fenrir:4"), MALE_CANDIDATES["am_michael:6+am_fenrir:4"])
        self.assertEqual(voice_label("am_adam:1+bm_daniel:1"), "Adam and Daniel blend")

    def test_candidates_are_male(self):
        for spec in MALE_CANDIDATES:
            for name, _ in parse_blend(spec):
                self.assertIn(name[:2], ("am", "bm"))


if __name__ == "__main__":
    unittest.main()
