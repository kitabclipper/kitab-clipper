"""AI bookcase pictures, against a stand-in OpenAI: no key or credit is used."""

import base64
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from PIL import Image

from kitab import imagegen, paths


def jpeg_b64() -> str:
    buf = io.BytesIO()
    Image.new("RGB", (64, 96), (90, 60, 30)).save(buf, "JPEG")
    return base64.b64encode(buf.getvalue()).decode()


class FakeOpenAI:
    def __init__(self, fail=None):
        self.requests = []
        self.fail = fail

    def __call__(self, request, timeout=None):
        self.requests.append(json.loads(request.data))
        if isinstance(self.fail, int):
            raise urllib.error.HTTPError(request.full_url, self.fail, "err", {}, io.BytesIO(b'{"error": {"message": "no"}}'))
        if self.fail == "offline":
            raise urllib.error.URLError("no route")
        if self.fail == "timeout":
            raise TimeoutError()
        return io.BytesIO(json.dumps({"data": [{"b64_json": jpeg_b64()}]}).encode())


class ImageGen(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        p = mock.patch.object(paths, "DATA", tmp)
        p.start()
        self.addCleanup(p.stop)

    def test_makes_pictures_with_a_fixed_request(self):
        ai = FakeOpenAI()
        got = imagegen.make(2, "sk-test", limit=1.0, opener=ai)
        self.assertEqual(len(got["made"]), 2)
        for body in ai.requests:  # one picture, fixed size and quality: a known price
            self.assertEqual((body["model"], body["size"], body["quality"], body["n"]), ("gpt-image-2", "1024x1536", "medium", 1))
            self.assertIn("No people", body["prompt"])
            self.assertIn("no text", body["prompt"])
        self.assertAlmostEqual(imagegen.spent_this_month(), 2 * imagegen.COST_PER_PICTURE)

    def test_at_most_four_per_press_and_twelve_kept(self):
        ai = FakeOpenAI()
        self.assertEqual(len(imagegen.make(50, "sk-test", limit=100.0, opener=ai)["made"]), imagegen.MAX_PER_PRESS)
        imagegen.make(4, "sk-test", limit=100.0, opener=ai)
        imagegen.make(4, "sk-test", limit=100.0, opener=ai)
        with self.assertRaisesRegex(imagegen.ImageGenError, "already 12"):
            imagegen.make(4, "sk-test", limit=100.0, opener=ai)
        self.assertEqual(len(ai.requests), 12)

    def test_monthly_limit_stops_before_sending(self):
        ai = FakeOpenAI()
        got = imagegen.make(4, "sk-test", limit=0.13, opener=ai)  # room for two at $0.06
        self.assertEqual(len(got["made"]), 2)
        self.assertIn("Stopped before paying", got["stopped"])
        self.assertEqual(len(ai.requests), 2)
        with self.assertRaisesRegex(imagegen.ImageGenError, "Stopped before paying"):
            imagegen.make(1, "sk-test", limit=0.13, opener=ai)
        with self.assertRaisesRegex(imagegen.ImageGenError, "Stopped before paying"):
            imagegen.make(1, "sk-test", limit=0, opener=ai)
        self.assertEqual(len(ai.requests), 2)

    def test_refused_is_not_counted_but_a_timeout_is(self):
        for fail in (401, 429, 400, "offline"):
            with self.assertRaises(imagegen.ImageGenError):
                imagegen.make(1, "sk-test", limit=1.0, opener=FakeOpenAI(fail))
        self.assertEqual(imagegen.spent_this_month(), 0)
        ai = FakeOpenAI("timeout")
        with self.assertRaisesRegex(imagegen.ImageGenError, "counted"):
            imagegen.make(3, "sk-test", limit=1.0, opener=ai)
        self.assertEqual(len(ai.requests), 1)  # never retried
        self.assertAlmostEqual(imagegen.spent_this_month(), imagegen.COST_PER_PICTURE)

    def test_needs_a_key_and_removes_only_its_own(self):
        with self.assertRaisesRegex(imagegen.ImageGenError, "OpenAI API key"):
            imagegen.make(1, " ", limit=1.0)
        made = imagegen.make(1, "sk-test", limit=1.0, opener=FakeOpenAI())["made"][0]
        with self.assertRaises(imagegen.ImageGenError):
            imagegen.remove("../settings.json")
        self.assertEqual(imagegen.remove(Path(made).name), [])


class Opening(unittest.TestCase):
    def test_lands_on_the_cover_and_never_touches_it(self):
        import hashlib

        from kitab import bookcase, render
        from kitab.scenes import Segment

        tmp = Path(tempfile.mkdtemp())
        cover = tmp / "cover.jpg"
        Image.new("RGB", (600, 900), (40, 90, 60)).save(cover)
        before = hashlib.sha256(cover.read_bytes()).hexdigest()
        segs = [Segment("cover", 0.0, 30.0, "")]
        x, y, w, h = render._opening_target(cover, segs, [False], "cover", render.MOTION["off"], 2.0)
        fw, fh = render._fit_size(cover, render.COVER_BOX_W, render.COVER_BOX_H)
        self.assertEqual((round(w), round(h)), (fw, fh))
        _, _, w2, _ = render._opening_target(cover, segs, [False], "cover", render.MOTION["gentle"], 2.0)
        self.assertLess(w2, fw)  # still growing, as the first shot is at that moment
        clip = bookcase.make_clip(cover, (x, y, w, h), tmp / "open.mp4", 7, seconds=1.0)
        self.assertAlmostEqual(render.probe_duration(clip), 1.0, delta=0.1)
        self.assertEqual(hashlib.sha256(cover.read_bytes()).hexdigest(), before)

    def test_each_book_keeps_its_own_picture(self):
        from kitab import bookcase

        with mock.patch.object(bookcase, "pictures", return_value=[Path("a.jpg"), Path("b.jpg"), Path("c.jpg")]):
            self.assertEqual(bookcase.choose_background("book-1", "ai"), bookcase.choose_background("book-1", "ai"))
            self.assertIsNone(bookcase.choose_background("book-1", "drawn"))
        with mock.patch.object(bookcase, "pictures", return_value=[]):
            self.assertIsNone(bookcase.choose_background("book-1", "ai"))  # none made yet: drawn


if __name__ == "__main__":
    unittest.main()
