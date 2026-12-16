"""Translating on Google Translate's website, with no key."""
import unittest
from unittest import mock

from kitab import api, google
from kitab.book import Sourced, load_book

from test_edit_and_honorifics import LibraryTest


class WebSource(unittest.TestCase):
    def test_title_then_blurb_as_paragraphs(self):
        text = google.web_source(["کتاب", "پہلی سطر\nدوسری سطر"], "")
        self.assertEqual(text, "کتاب\n\nپہلی سطر دوسری سطر")

    def test_glossary_terms_go_in_as_english(self):
        with mock.patch("kitab.tasnif.glossary_pairs", return_value=[]):
            text = google.web_source(["", "یہ قرآن کی بات ہے"], "قرآن = Holy Qur'an")
        self.assertIn("Holy Qur'an", text)
        self.assertNotIn("قرآن", text)

    def test_honorific_signs_stay_as_written(self):
        text = google.web_source(["", "محمد ﷺ نے فرمایا"], "")
        self.assertIn("ﷺ", text)


class SplitResult(unittest.TestCase):
    def test_first_paragraph_is_the_title(self):
        self.assertEqual(google.split_web_result("The Title\n\nOne.\n\nTwo.", 2), ["The Title", "One. Two."])

    def test_spaces_and_windows_line_ends_are_tidied(self):
        self.assertEqual(google.split_web_result("  The  Title \r\n\r\n One. ", 2), ["The Title", "One."])

    def test_too_few_parts_is_an_error(self):
        with self.assertRaises(ValueError):
            google.split_web_result("Only one part", 2)


class Signs(unittest.TestCase):
    def test_sign_put_back_as_written(self):
        text, ok = google.restore_signs("محمد ﷺ نے فرمایا", "Muhammad (PBUH) said")
        self.assertEqual((text, ok), ("Muhammad ﷺ said", True))

    def test_left_alone_when_they_dont_match_up(self):
        text, ok = google.restore_signs("محمد ﷺ اور ﷺ", "Muhammad (PBUH) said")
        self.assertEqual((text, ok), ("Muhammad (PBUH) said", False))

    def test_no_signs_is_fine(self):
        self.assertEqual(google.restore_signs("کتاب", "The Book"), ("The Book", True))


class Commands(LibraryTest):
    def test_text_for_the_website(self):
        b = self.add(language="ur", title=Sourced("کتاب"), blurb=Sourced("یہ کتاب اہم ہے۔"))
        with mock.patch.object(google, "load_settings", return_value={}):
            out = api.cmd_web_translate_text(b.book_id)
        self.assertEqual(out["source"], "ur")
        self.assertEqual(out["text"].split("\n\n")[0], "کتاب")

    def test_english_book_is_refused(self):
        b = self.add()
        with self.assertRaises(ValueError):
            api.cmd_web_translate_text(b.book_id)

    def test_too_long_for_the_website(self):
        b = self.add(language="ur", blurb=Sourced("ا" * (google.WEB_LIMIT + 1)))
        with mock.patch.object(google, "load_settings", return_value={}):
            with self.assertRaisesRegex(ValueError, "5,000"):
                api.cmd_web_translate_text(b.book_id)

    def test_using_the_english_waits_for_approval(self):
        b = self.add(language="ur", title=Sourced("کتاب"), blurb=Sourced("یہ کتاب اہم ہے۔"))
        api.cmd_use_web_translation({"book_id": b.book_id, "text": "The Book\n\nThis book matters."})
        t = load_book(b.book_id).translation
        self.assertEqual((t.title, t.blurb, t.from_lang, t.approved), ("The Book", "This book matters.", "ur", False))
        self.assertIn("website", t.engine)

    def test_signs_come_back_and_mismatch_warns(self):
        b = self.add(language="ur", title=Sourced("کتاب"), blurb=Sourced("محمد ﷺ نے فرمایا"))
        out = api.cmd_use_web_translation({"book_id": b.book_id, "text": "The Book\n\nMuhammad (PBUH) said"})
        self.assertEqual(load_book(b.book_id).translation.blurb, "Muhammad ﷺ said")
        self.assertNotIn("warning", out)
        out = api.cmd_use_web_translation({"book_id": b.book_id, "text": "The Book\n\nMuhammad said"})
        self.assertIn("warning", out)


if __name__ == "__main__":
    unittest.main()
