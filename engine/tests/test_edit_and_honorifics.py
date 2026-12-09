"""Editing, honorifics and translation protection."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kitab import honorifics, paths
from kitab.book import NeedsTranslation, Sourced, Translation, add_book, load_book, set_google_value, set_translation, update_book
from kitab.google import protect, unprotect
from kitab.script import split_sentences


class LibraryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.patch = mock.patch.object(paths, "BOOKS", root / "books")
        self.patch.start()
        self.cover = root / "c.png"
        self.cover.write_bytes(b"\x89PNG fake cover bytes")

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def add(self, **kw):
        args = dict(title=Sourced("A Book"), author=Sourced("An Author"), pages=Sourced(""), blurb=Sourced("One. Two."), cover_source=self.cover)
        args.update(kw)
        return add_book(**args)


class Editing(LibraryTest):
    def test_edit_records_old_and_new(self):
        b = self.add()
        b2 = update_book(b.book_id, {"title": "A Better Book", "pages": "120"})
        self.assertEqual(b2.title.value, "A Better Book")
        self.assertEqual(b2.book_id, b.book_id)  # folder stays put
        edits = [h for h in b2.history if h["change"] == "edited"]
        self.assertEqual({(h["field"], h["old"], h["new"]) for h in edits}, {("title", "A Book", "A Better Book"), ("pages", "", "120")})
        self.assertTrue(b2.edited_at)

    def test_no_change_is_not_an_edit(self):
        b = self.add()
        self.assertEqual(update_book(b.book_id, {"title": "A Book"}).history, b.history)

    def test_required_fields_cannot_be_blanked(self):
        b = self.add()
        with self.assertRaises(ValueError):
            update_book(b.book_id, {"author": "  "})

    def test_new_cover_is_fingerprinted(self):
        b = self.add()
        other = Path(self.tmp.name) / "d.jpg"
        other.write_bytes(b"another cover")
        b2 = update_book(b.book_id, {}, new_cover=other)
        self.assertEqual(b2.cover_file, "cover.jpg")
        self.assertNotEqual(b2.cover_sha256, b.cover_sha256)
        self.assertFalse((b.folder / "cover.png").exists())
        load_book(b.book_id)  # fingerprint check passes

    def test_google_never_overwrites(self):
        b = self.add(pages=Sourced("300"))
        with self.assertRaises(ValueError):
            set_google_value(b.book_id, "pages", "310", "vol1")
        b2 = self.add(title=Sourced("Second"))
        filled = set_google_value(b2.book_id, "pages", "310", "vol1")
        self.assertEqual((filled.pages.value, filled.pages.source), ("310", "google"))

    def test_same_title_gets_its_own_folder(self):
        self.assertNotEqual(self.add().book_id, self.add().book_id)


class Translations(LibraryTest):
    def test_needs_approved_translation(self):
        b = self.add(language="ur", blurb=Sourced("یہ کتاب اہم ہے۔"))
        with self.assertRaises(NeedsTranslation):
            b.narration_blurb()
        set_translation(b.book_id, Translation("T", "This book matters.", "ur", "google"), "translated")
        with self.assertRaises(NeedsTranslation):
            load_book(b.book_id).narration_blurb()
        set_translation(b.book_id, Translation("T", "This book matters.", "ur", "google", approved=True), "approved")
        self.assertEqual(load_book(b.book_id).narration_blurb().value, "This book matters.")

    def test_editing_original_clears_translation(self):
        b = self.add(language="ur", blurb=Sourced("یہ کتاب اہم ہے۔"))
        set_translation(b.book_id, Translation("T", "x", "ur", "google", approved=True), "approved")
        self.assertIsNone(update_book(b.book_id, {"blurb": "یہ کتاب بہت اہم ہے۔"}).translation)


class Honorifics(unittest.TestCase):
    TEXT = "The Holy Prophet Muhammadﷺ, Hazrat Umar R.A. and the Promised Messiah (as) PBUH; as he was (SA)."

    def test_finds_every_form_but_not_plain_words(self):
        found = [self.TEXT[a:b] for a, b in honorifics.protected_spans(self.TEXT)]
        self.assertEqual(found, ["ﷺ", "R.A.", "(as)", "PBUH", "(SA)"])

    def test_spoken_form_replaces_only_the_honorific(self):
        with mock.patch.dict(honorifics.SPOKEN, {"sa": "SA-PHRASE", "ra": "RA-PHRASE", "as": "AS-PHRASE", "pbuh": "PB-PHRASE"}, clear=True):
            spoken = honorifics.speakable(self.TEXT)
        self.assertIn("Muhammad, SA-PHRASE, Hazrat", spoken)
        self.assertIn("Umar, RA-PHRASE, and", spoken)
        self.assertIn("Messiah, AS-PHRASE, PB-PHRASE; as he was, SA-PHRASE.", spoken)

    def test_unknown_spoken_form_leaves_text_alone(self):
        with mock.patch.dict(honorifics.SPOKEN, {}, clear=True):
            self.assertEqual(honorifics.speakable(self.TEXT), self.TEXT)

    def test_who_is_honoured(self):
        cases = {
            "Hazrat Umar (ra) ruled.": "pleased with him, ruled.",
            "Hazrat Aisha (ra) narrated it.": "pleased with her, narrated it.",
            "Hazrat Abu Bakr and Hazrat Umar (ra) agreed.": "pleased with them, agreed.",
            "The Companions (ra) gathered.": "pleased with them, gathered.",
            "Hazrat Maryam (as) is honoured.": "peace be upon her, is honoured.",
            "The Holy Prophet (sa) and Hazrat Ali (ra) prayed.": "upon him, and Hazrat Ali, may Allah be pleased with him, prayed.",
            "Hazrat Khadija (ra) and Hazrat Ali (ra) believed.": "with her, and Hazrat Ali, may Allah be pleased with him, believed.",
            "Aisha said it. Then Hazrat Umar (ra) spoke.": "with him, spoke.",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertIn(expected, honorifics.speakable(text))

    def test_glued_and_sentence_end_spacing(self):
        self.assertEqual(honorifics.speakable("by Ahmad(ra) here"), "by Ahmad, may Allah be pleased with him, here")
        self.assertEqual(honorifics.speakable("It was Hazrat Umar R.A."), "It was Hazrat Umar, may Allah be pleased with him.")

    def test_blank_line_ends_a_heading(self):
        blurb = "Unity of God\n\nby Hazrat Ahmad(ra)\n\nThis lecture explores it. It is short."
        self.assertEqual(split_sentences(blurb), ["Unity of God", "by Hazrat Ahmad(ra)", "This lecture explores it.", "It is short."])

    def test_glued_honorific_is_found(self):
        self.assertEqual(["Ahmad(ra)"[a:b] for a, b in honorifics.protected_spans("Ahmad(ra)")], ["(ra)"])

    def test_dotted_form_does_not_end_a_sentence(self):
        self.assertEqual(split_sentences("Hazrat Umar R.A. was just. He ruled."), ["Hazrat Umar R.A. was just.", "He ruled."])


class TranslationProtection(unittest.TestCase):
    def test_round_trip_keeps_honorifics_and_escapes(self):
        text = "Muhammadﷺ & Umar (ra) <said>"
        protected = protect(text, [])
        self.assertIn('<span class="notranslate">ﷺ</span>', protected)
        self.assertIn("&amp;", protected)
        self.assertEqual(unprotect(protected), text)

    def test_glossary_term_swapped_for_english(self):
        self.assertEqual(unprotect(protect("قرآن کریم", [("قرآن کریم", "Holy Quran")])), "Holy Quran")


if __name__ == "__main__":
    unittest.main()
