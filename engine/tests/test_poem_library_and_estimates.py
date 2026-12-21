"""The poem behind the voice, library videos, time estimates, WhatsApp and
videos that say a word whose sound has changed."""

import json
import random
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import soundfile as sf

from kitab import google, library_video, machine, made, paths, poem, posting


def reciting(seconds_on=2.0, seconds_off=1.0, lines=4):
    """A stand-in recitation: tones with pauses between them."""
    t = np.arange(int(seconds_on * poem.RATE)) / poem.RATE
    line = 0.3 * np.sin(2 * np.pi * 220 * t)
    return np.concatenate([np.concatenate([line, np.zeros(int(seconds_off * poem.RATE))]) for _ in range(lines)]).astype("float32")


class InTemp(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        for p in (mock.patch.object(paths, "DATA", self.tmp), mock.patch.object(google, "SETTINGS", self.tmp / "settings.json")):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self._tmp.cleanup)


class Poem(InTemp):
    def test_starts_are_where_lines_begin(self):
        starts = poem.line_starts(reciting())
        self.assertEqual(len(starts), 4)
        for got, line in zip(starts, (0, 3, 6, 9)):
            self.assertAlmostEqual(got, line, delta=0.2)

    def test_start_is_random_and_leaves_room(self):
        starts = [0.0, 30.0, 60.0, 90.0]
        picks = {poem.choose_start(starts, 100, 35, random.Random(k)) for k in range(40)}
        self.assertEqual(picks, {0.0, 30.0, 60.0})
        self.assertIn(poem.choose_start(starts, 100, 500), starts)  # longer than the poem: goes round again

    def test_sits_under_the_voice_whatever_its_loudness(self):
        voice = reciting(3, 0.2, 3)
        for gain in (0.05, 1.0):
            for level, db in poem.LEVELS.items():
                under = poem.mix(voice, reciting(2, 0.1, 8) * gain, 0.0, level) - voice
                self.assertAlmostEqual(20 * np.log10(poem._level(voice) / poem._level(under)), db, delta=1.0)

    def test_refuses_silence_and_short_files(self):
        sf.write(self.tmp / "s.wav", np.zeros(poem.RATE * 8), poem.RATE)
        sf.write(self.tmp / "t.wav", reciting(1, 0, 1), poem.RATE)
        for name, word in (("s.wav", "silent"), ("t.wav", "only")):
            with self.assertRaisesRegex(ValueError, word):
                poem.save(self.tmp / name)
        self.assertEqual(poem.status(), {})

    def test_mixing_copies_the_picture_and_keeps_the_length(self):
        sf.write(self.tmp / "p.wav", reciting(), poem.RATE)
        poem.save(self.tmp / "p.wav")
        video = self.tmp / "v.mp4"
        subprocess.run([str(paths.FFMPEG), "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=108x192:d=6", "-f", "lavfi", "-i",
                        "sine=300:d=6", "-shortest", "-pix_fmt", "yuv420p", str(video)], check=True)

        def picture():
            return subprocess.run([str(paths.FFMPEG), "-v", "error", "-i", str(video), "-map", "0:v", "-c", "copy", "-f", "md5", "-"],
                                  capture_output=True, text=True, check=True).stdout

        before = picture()
        poem.add_to_video(video)
        self.assertEqual(before, picture())
        self.assertAlmostEqual(len(poem._decode(video)) / poem.RATE, 6, delta=0.2)

    def test_a_missing_recording_never_loses_the_video(self):
        from kitab import api

        with mock.patch.object(api, "_emit"):
            note = api._add_poem(self.tmp / "v.mp4", {"poem": True})
        self.assertIn("left out", note[0])


class Library(InTemp):
    def test_photos_are_inside_libraries_and_alternate(self):
        found = library_video.sources()
        self.assertGreaterEqual(len({s.path.name for s in found}), 3)
        self.assertNotIn(found[0].path, [found[1].path])

    def test_own_clips_come_first(self):
        clip = self.tmp / "aisle.mp4"
        subprocess.run([str(paths.FFMPEG), "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=720x1280:d=4", "-pix_fmt", "yuv420p", str(clip)], check=True)
        self.assertEqual(library_video.add([clip])["added"], 1)
        self.assertTrue(library_video.sources()[0].is_clip)
        self.assertIn("already", library_video.add([clip])["problems"][0])
        library_video.remove(library_video.own()[0]["name"])
        self.assertEqual(library_video.own(), [])
        self.assertTrue(clip.exists())

    def test_remove_stays_in_its_folder(self):
        outside = self.tmp / "keep.mp4"
        outside.write_bytes(b"x")
        library_video.remove("../keep.mp4")
        self.assertTrue(outside.exists())


class Smooth(InTemp):
    def test_a_camera_move_never_repeats_a_frame(self):
        from kitab import render

        still = library_video._still(library_video.sources()[0], self.tmp / "s.jpg")
        chain = render._stock(0, 2, 0, "null", render.MOTION["strong"]) + f",fps={render.FPS},scale=270:480[v]"
        raw = subprocess.run([str(paths.FFMPEG), "-v", "error", "-i", str(still), "-filter_complex", chain, "-map", "[v]", "-t", "2",
                              "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
        frames = np.frombuffer(raw, np.uint8).reshape(-1, 480, 270).astype(float)
        steps = np.abs(np.diff(frames, axis=0)).mean((1, 2))
        self.assertEqual(len(frames), 60)
        self.assertGreater(steps.min(), steps.mean() * 0.3)  # none repeated
        self.assertLess(steps.max(), steps.mean() * 1.7)     # none skipped


class Estimates(InTemp):
    def test_learns_from_this_computer(self):
        self.assertFalse(machine.estimate(60, "cover")["learned"])
        machine.record("cover", 120, 60)
        machine.record("voice", 60, 60)
        got = machine.estimate(60, "cover")
        self.assertTrue(got["learned"])
        self.assertAlmostEqual(got["seconds"], 184, delta=1)

    def test_a_small_laptop_draws_fewer_pieces(self):
        with mock.patch.object(machine, "ram_gb", return_value=7.9), mock.patch.object(machine, "threads", return_value=4):
            self.assertEqual(machine.workers(), 2)
            self.assertTrue(machine.ffmpeg_limits())
        with mock.patch.object(machine, "ram_gb", return_value=16), mock.patch.object(machine, "threads", return_value=12):
            self.assertEqual((machine.workers(), machine.ffmpeg_limits()), (4, []))


class Sounds(InTemp):
    def words(self, *entries):
        google.SETTINGS.write_text(json.dumps({"say_as": [{"word": w, "say": s} for w, s in entries]}), encoding="utf-8")

    def test_only_a_changed_word_that_is_said_counts(self):
        video = self.tmp / "v.mp4"
        self.words(("Khalifa", "Kha-lee-fa"), ("Other", "Uther"))
        made.save(video, "The Khalifa spoke.", {"voice": "am_michael"})
        self.assertEqual(made.changed_words(video, ""), [])
        self.words(("Khalifa", "Kha-lee-faa"), ("Other", "Udder"))
        self.assertEqual(made.changed_words(video, ""), ["khalifa"])
        self.words()
        self.assertEqual(made.changed_words(video, ""), ["khalifa"])  # taken off the list

    def test_older_videos_and_own_recordings(self):
        self.words(("Khalifa", "Kha-lee-fa"))
        self.assertEqual(made.changed_words(self.tmp / "v.mp4", "A Khalifa."), ["khalifa"])
        made.save(self.tmp / "v.mp4", "A Khalifa.", {"voice": "recording"})
        self.words(("Khalifa", "x"))
        self.assertEqual(made.changed_words(self.tmp / "v.mp4", ""), [])

    def test_deepgram_is_sent_the_respelling(self):
        from kitab.deepgram_voice import DeepgramVoice

        self.words(("Khalifa", "Kha-lee-fa"))
        sent = []

        def answer(request, timeout):
            sent.append(json.loads(request.data)["text"])
            raise TimeoutError

        for voice in ("deepgram:flux:karim", "deepgram:vesta"):
            with self.assertRaises(Exception):
                DeepgramVoice(voice, "k", answer)._read("The Khalifa spoke.")
        self.assertEqual(len(sent), 2)
        self.assertTrue(all("Kha-lee-fa" in t for t in sent), sent)


class WhatsApp(InTemp):
    def test_small_videos_go_as_they_are_and_big_ones_shrink(self):
        video = self.tmp / "v.mp4"
        subprocess.run([str(paths.FFMPEG), "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=360x640:d=5,noise=alls=60:allf=t", "-f", "lavfi", "-i",
                        "sine=300:d=5", "-shortest", "-pix_fmt", "yuv420p", "-b:v", "6M", str(video)], check=True)
        self.assertEqual(posting.whatsapp_copy(video), video)
        with mock.patch.object(posting, "WA_VIDEO_BYTES", 1_500_000):
            small = posting.whatsapp_copy(video)
        self.assertNotEqual(small, video)
        self.assertLess(small.stat().st_size, 1_600_000)


class UnknownBook(unittest.TestCase):
    def test_an_unknown_book_is_named_in_plain_words(self):
        from kitab.book import load_book
        with self.assertRaisesRegex(ValueError, "no book called 'nope'"):
            load_book("nope")


if __name__ == "__main__":
    unittest.main()
