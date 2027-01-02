"""Your own recording: finding the voice, timing the captions, and refusing a
take that no longer matches the words."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import soundfile as sf
from PIL import Image

from kitab import paths, recording
from kitab.book import Sourced, add_book, load_book, update_book

RATE = recording.RATE


def tone(seconds: float, loud: float = 0.3) -> np.ndarray:
    t = np.arange(int(seconds * RATE)) / RATE
    # A voice-like buzz with a little noise, so loudness varies like speech.
    return (loud * np.sin(2 * np.pi * 180 * t) * (0.7 + 0.3 * np.sin(2 * np.pi * 4 * t))).astype(np.float32)


def quiet(seconds: float) -> np.ndarray:
    return (0.002 * np.random.default_rng(0).standard_normal(int(seconds * RATE))).astype(np.float32)


class Timing(unittest.TestCase):
    def test_mask_finds_speech_and_pauses(self):
        audio = np.concatenate([quiet(1.0), tone(2.0), quiet(0.6), tone(1.0), quiet(1.0)])
        mask = recording.speech_mask(audio)
        speaking = np.flatnonzero(mask) * recording.FRAME
        self.assertAlmostEqual(speaking[0], 1.0, delta=0.06)
        self.assertAlmostEqual(speaking[-1], 4.6 - recording.FRAME, delta=0.06)
        self.assertGreater(len(recording._pauses(mask)), 0)

    def test_short_breaths_stay_inside_speech(self):
        audio = np.concatenate([tone(1.0), quiet(0.1), tone(1.0)])
        self.assertFalse(len(recording._pauses(recording.speech_mask(audio))))

    def test_sentences_snap_to_pauses(self):
        # Two sentences of very different length read at different speeds:
        # the second must start right after the real pause.
        audio = np.concatenate([quiet(0.3), tone(3.5), quiet(0.8), tone(1.5), quiet(0.3)])
        lines = ["One two three.", "Four five six seven eight nine ten eleven."]
        words = recording.time_words(lines, recording.speech_mask(audio))
        second = next(w for w in words if w.sentence == 1)
        self.assertAlmostEqual(second.start, 0.3 + 3.5 + 0.8, delta=0.1)
        self.assertEqual([w.text for w in words], " ".join(lines).split())
        self.assertTrue(all(a.end <= b.start + 1e-6 for a, b in zip(words, words[1:])))

    def test_silence_only_is_refused(self):
        with self.assertRaises(ValueError):
            recording.time_words(["Hello."], np.zeros(50, bool))


class Takes(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        for name, value in (("DATA", tmp), ("BOOKS", tmp / "books"), ("RENDERS", tmp / "renders")):
            p = mock.patch.object(paths, name, value)
            p.start()
            self.addCleanup(p.stop)
        (tmp / "books").mkdir()
        cover = tmp / "c.png"
        Image.new("RGB", (60, 90), "navy").save(cover)
        self.book = add_book(Sourced("A Book"), Sourced("An Author"), Sourced(""),
                             Sourced("The first sentence is here. The second one follows."), cover)
        self.take = tmp / "take.wav"
        sf.write(self.take, np.concatenate([quiet(1.0), tone(4.0), quiet(1.0)]), RATE)

    def test_save_trims_and_fits(self):
        info = recording.save(self.book, 30, self.take, outro=False)
        self.assertEqual(info["state"], "fits")
        self.assertAlmostEqual(info["seconds"], 4.0 + 2 * recording.EDGE, delta=0.15)

    def test_edited_blurb_makes_take_outdated(self):
        recording.save(self.book, 30, self.take, outro=False)
        update_book(self.book.book_id, {"blurb": "A different blurb now."})
        book = load_book(self.book.book_id, check_cover=False)
        self.assertEqual(recording.status(book, 30, outro=False)["state"], "outdated")
        with self.assertRaises(ValueError):
            recording.narration(book, 30, False, "", self.take.with_name("n.wav"))

    def test_room_is_kept_for_an_outro_with_only_a_price(self):
        self.assertEqual(recording.outro_reserve(self.book, True, ""), 0.0)  # nothing to show
        b = update_book(self.book.book_id, {"price": "7"})
        room = recording.outro_reserve(b, True, "")
        self.assertGreater(room, 0)
        self.assertEqual(room, recording.outro_reserve(self.book, True, "A line of my own"))
        self.assertEqual(recording.outro_reserve(b, False, ""), 0.0)

    def test_too_long_take_is_refused(self):
        sf.write(self.take, tone(40.0), RATE)
        info = recording.save(self.book, 30, self.take, outro=False)
        self.assertEqual(info["state"], "too_long")
        self.assertGreater(info["over"], 0)


if __name__ == "__main__":
    unittest.main()
