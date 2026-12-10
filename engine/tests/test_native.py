"""Videos in a book's own language: its own text, intro in that language,
captions in the right font and direction, never labelled as translated."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from kitab import captions, paths, posting, recording
from kitab.book import NeedsTranslation, Sourced, add_book, load_book
from kitab.script import build_intro, build_script
from kitab.voice import Narration, Word


class OwnLanguage(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        for name, value in (("DATA", tmp), ("BOOKS", tmp / "books"), ("RENDERS", tmp / "renders")):
            p = mock.patch.object(paths, name, value)
            p.start()
            self.addCleanup(p.stop)
        (tmp / "books").mkdir()
        cover = tmp / "c.png"
        Image.new("RGB", (60, 90), "navy").save(cover)
        self.urdu = add_book(Sourced("دعوۃ الامیر"), Sourced("مرزا محمود احمد"), Sourced("432"),
                             Sourced("یہ کتاب ایک خط ہے۔ اس میں اسلام کا پیغام ہے۔"), cover, language="ur")
        self.english = add_book(Sourced("A Book"), Sourced("An Author"), Sourced(""), Sourced("One. Two."), cover)

    def test_own_text_without_translation(self):
        with self.assertRaises(NeedsTranslation):
            build_script(self.urdu, 30)  # English still needs the approved translation
        script = build_script(self.urdu.in_own_language(), 30)
        self.assertEqual(script.intro, ("دعوۃ الامیر، از مرزا محمود احمد۔", "432 صفحات۔"))
        self.assertEqual(script.sentences, ("یہ کتاب ایک خط ہے۔", "اس میں اسلام کا پیغام ہے۔"))

    def test_spanish_intro(self):
        book = self.urdu.in_own_language()
        es = book.__class__(**{**book.__dict__, "language": "es"})
        self.assertEqual(build_intro(es)[1], "432 páginas.")

    def test_english_book_has_no_own_language_copy(self):
        with self.assertRaises(ValueError):
            self.english.in_own_language()

    def test_never_saved_as_native(self):
        from kitab.book import save_book

        save_book(self.urdu.in_own_language())
        self.assertFalse(load_book(self.urdu.book_id, check_cover=False).native)

    def test_captions_font_direction_and_no_translated_tag(self):
        book = self.urdu.in_own_language()
        spoken = build_script(book, 30).spoken
        words, t = [], 0.0
        for i, line in enumerate(spoken):
            for w in line.split():
                words.append(Word(w, t, t + 0.3, i))
                t += 0.3
        events = captions.build_events(book, Narration(Path("x.wav"), t, tuple(words)))
        self.assertFalse(any(e.style == "Tag" for e in events))
        body = [e for e in events if e.style == "Caption"]
        self.assertTrue(all("\\fnSegoe UI\\i0}" in e.text for e in body))
        title = next(e for e in events if e.style == "Title")
        self.assertIn("از مرزا محمود احمد", title.text)
        # Every style detects its own direction, so a highlighted word does
        # not flip a right-to-left line.
        out = Path(tempfile.mkdtemp()) / "c.ass"
        captions.write_ass(events, out)
        styles = [l for l in out.read_text(encoding="utf-8").splitlines() if l.startswith("Style:")]
        self.assertTrue(styles and all(l.endswith(",-1") for l in styles))

    def test_english_captions_unchanged(self):
        self.assertIsNone(captions.font_for("plain words", "en"))
        self.assertEqual(captions.font_for("हिंदी", "hi"), "Nirmala UI")

    def test_recordings_kept_apart_by_language(self):
        native = self.urdu.in_own_language()
        self.assertEqual(recording._name(native, 30), "30s-ur")
        self.assertEqual(recording._name(self.english, 30), "30s")

    def test_posting_words_in_own_language(self):
        t = posting.texts(self.urdu.in_own_language())
        self.assertTrue(t["tiktok"]["caption"].startswith("دعوۃ الامیر از مرزا محمود احمد"))
        self.assertIn("یہ کتاب ایک خط ہے۔", t["tiktok"]["caption"])


if __name__ == "__main__":
    unittest.main()
