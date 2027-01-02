"""Working files are removed, and a video that fails never harms the one before."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kitab import paths, pipeline, working


class WorkingFiles(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(paths, "RENDERS", Path(tempfile.mkdtemp()) / "renders")
        p.start()
        self.addCleanup(p.stop)

    def files(self):
        return sorted(str(f.relative_to(paths.RENDERS)).replace("\\", "/") for f in paths.RENDERS.rglob("*") if f.is_file())

    def make(self, text, fail=False):
        def fake(book_id, length, voice, *, work):
            (work / "table-0.mp4").write_text("big")
            (work / "credits.txt").write_text("who")
            (work / "a-book-30s.mp4").write_text(text)
            if fail:
                raise RuntimeError("stopped")
            return pipeline.Result(work / "a-book-30s.mp4", None, 30.0)

        with mock.patch.object(pipeline, "_make", fake):
            return pipeline.make_video("a-book", 30, None)

    def test_only_the_video_and_credits_stay(self):
        self.assertEqual(self.make("one").video, paths.RENDERS / "a-book" / "30s" / "a-book-30s.mp4")
        self.assertEqual(self.files(), ["a-book/30s/a-book-30s.mp4", "a-book/30s/credits.txt"])

    def test_a_failed_video_keeps_the_old_one(self):
        video = self.make("one").video
        with self.assertRaises(RuntimeError):
            self.make("two", fail=True)
        self.assertEqual(video.read_text(), "one")
        self.assertEqual(len(self.files()), 2)
        self.assertEqual(self.make("two").video.read_text(), "two")

    @unittest.skipUnless(sys.platform == "win32", "Windows file locks")
    def test_a_stopped_video_is_tidied_but_never_one_still_being_made(self):
        stopped, busy = paths.RENDERS / ".working-1", paths.RENDERS / ".working-2"
        book = paths.RENDERS / "working-3"  # a book called "Working 3"
        for d in (stopped, busy, book):
            d.mkdir(parents=True)
            (d / "x.mp4").write_text("x")
        (stopped / working.IN_USE).write_text("")
        code = "import sys; f = open(sys.argv[1], 'w'); print('open', flush=True); sys.stdin.read()"
        with subprocess.Popen([sys.executable, "-c", code, str(busy / working.IN_USE)], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as other:
            other.stdout.readline()
            with working.folder():
                self.assertEqual([d.exists() for d in (stopped, busy, book)], [False, True, True])
            other.stdin.close()
        with working.folder():
            self.assertFalse(busy.exists())


if __name__ == "__main__":
    unittest.main()
