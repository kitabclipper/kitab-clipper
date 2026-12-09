"""Scene timing, picture picking and the CLIP word splitter."""

import unittest
from unittest import mock

from kitab import clip, stock
from kitab.scenes import MIN_SCENE, MAX_SCENE, plan
from kitab.voice import Word


def words(spec):
    """spec: list of (sentence, seconds, word_count); words evenly spaced."""
    out, t = [], 0.0
    for sentence, seconds, count in spec:
        step = seconds / count
        for i in range(count):
            out.append(Word(f"w{sentence}_{i}", t, t + step * 0.8, sentence))
            t += step
        t += 0.35
    return out


NARRATION = words([(0, 3.0, 6), (1, 1.2, 2), (2, 4.0, 10), (3, 9.0, 22), (4, 1.0, 2), (5, 5.0, 12)])
VIDEO = NARRATION[-1].end + 1.5


class Planning(unittest.TestCase):
    def check_timeline(self, segments):
        self.assertEqual(segments[0].start, 0.0)
        self.assertAlmostEqual(segments[-1].end, VIDEO)
        for a, b in zip(segments, segments[1:]):
            self.assertAlmostEqual(a.end, b.start)  # no gaps, no overlaps

    def test_cover_layout_is_one_cover(self):
        segs = plan(NARRATION, 2, VIDEO, "cover")
        self.assertEqual([(s.kind, s.start, s.end) for s in segs], [("cover", 0.0, VIDEO)])

    def test_behind_is_all_stock(self):
        segs = plan(NARRATION, 2, VIDEO, "behind")
        self.check_timeline(segs)
        self.assertTrue(all(s.kind == "stock" for s in segs))
        for s in segs[1:]:
            self.assertGreaterEqual(s.length, MIN_SCENE - 1e-6)
            self.assertLessEqual(s.length, MAX_SCENE + 2.0)  # a chunk plus its trailing pause

    def test_scenes_starts_and_ends_on_the_cover(self):
        segs = plan(NARRATION, 2, VIDEO, "scenes")
        self.check_timeline(segs)
        self.assertEqual(segs[0].kind, "cover")
        self.assertEqual(segs[-1].kind, "cover")
        self.assertTrue(all(s.kind == "stock" for s in segs[1:-1]))
        # the title card is on the full cover until the blurb starts
        first_blurb = next(w for w in NARRATION if w.sentence >= 2)
        self.assertAlmostEqual(segs[0].end, first_blurb.start)

    def test_long_sentence_is_split(self):
        segs = plan(NARRATION, 2, VIDEO, "behind")
        long_words = [w.text for w in NARRATION if w.sentence == 3]
        holders = [s for s in segs if any(t in s.text.split() for t in long_words)]
        self.assertGreaterEqual(len(holders), 2)


class Picking(unittest.TestCase):
    PICS = [
        stock.Picture(id=f"pack/{n}.jpg", origin="pack", file=f"{n}.jpg", tags=tuple(tags))
        for n, tags in enumerate([["mosque", "dome"], ["desert", "dunes"], ["books", "library"], ["night", "stars"]])
    ]

    def pick(self, texts):
        with mock.patch.object(stock, "library", return_value=self.PICS), mock.patch.object(clip, "available", return_value=False):
            return stock.pick(texts, "context", seed="x")

    def test_matches_words_without_the_model(self):
        got = self.pick(["The mosque and its dome.", "Across the desert dunes.", "In the library, books."])
        self.assertEqual([p.file for p in got], ["0.jpg", "1.jpg", "2.jpg"])

    def test_no_repeats_until_all_used(self):
        got = self.pick(["mosque"] * 6)
        self.assertEqual(len({p.file for p in got[:4]}), 4)
        self.assertEqual(len(got), 6)

    def test_same_seed_same_pictures(self):
        texts = ["something plain", "another plain line", "a third"]
        self.assertEqual(self.pick(texts), self.pick(texts))


@unittest.skipUnless(clip.available(), "CLIP model not downloaded")
class WordSplitter(unittest.TestCase):
    def test_known_ids(self):
        # 320 "a", 1125 "photo", 539 "of": CLIP's published vocabulary.
        self.assertEqual(clip._sessions()[2].encode("a photo of")[:4], [49406, 320, 1125, 539])


if __name__ == "__main__":
    unittest.main()
