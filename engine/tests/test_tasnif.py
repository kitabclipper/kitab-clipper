"""Approved titles from the TASNIF style guide: matching, glossary, voice."""

import unittest
from unittest import mock

from kitab import google, tasnif
from kitab.voice import for_voice


class TitleMatching(unittest.TestCase):
    def test_list_loaded(self):
        books = tasnif.titles()
        self.assertEqual(len(books), 80)
        self.assertEqual({b.n for b in books}, {1} | set(range(14, 93)))

    def test_transliterated_titles_match_with_or_without_marks(self):
        for title in ("Kashtī-e-Nūḥ", "Kashti-e-Nuh", "KASHTI-E-NUH", "Kashti-e-Nuh (Noah's Ark)"):
            self.assertEqual(tasnif.suggestion(title)["english"], "Noah’s Ark", title)

    def test_hyphenation_may_differ(self):
        self.assertEqual(tasnif.match("Haqiqat-ul-Wahi").english, "The Philosophy of Divine Revelation")

    def test_approved_title_needs_no_suggestion(self):
        for title in ("Noah's Ark", "Noah’s Ark", "Jesus in India", "Barahin-e-Ahmadiyya (Part V)"):
            self.assertIsNone(tasnif.suggestion(title), title)

    def test_parts_stay_apart(self):
        self.assertEqual(tasnif.match("Nurul-Haqq, Part 2").english, "The Light of Truth, Part 2")

    def test_unrelated_titles(self):
        for title in ("Signs of the Living God", "The Will of God", "Pride and Prejudice", ""):
            self.assertIsNone(tasnif.match(title), title)


class Glossary(unittest.TestCase):
    def test_guide_titles_are_kept_through_translation(self):
        text = tasnif.plain_letters("Kashtī-e-Nūḥ")
        protected = google.protect(f"{text} is a book.", sorted(tasnif.glossary_pairs(), key=lambda p: -len(p[0])))
        self.assertIn('<span class="notranslate">Noah’s Ark</span>', protected)

    def test_own_glossary_wins(self):
        sent = {}

        def fake_request(url, payload=None):
            sent.update(payload)
            return {"data": {"translations": [{"translatedText": q} for q in payload["q"]]}}

        with mock.patch.object(google, "_request", fake_request):
            google.translate(["Kashti-e-Nuh"], "ur", "Kashti-e-Nuh = The Ark of Noah")
        self.assertIn("The Ark of Noah", sent["q"][0])


class Voice(unittest.TestCase):
    def test_marks_become_plain_letters(self):
        self.assertEqual(tasnif.plain_letters("Ḥaqīqatul-Waḥī"), "Haqiqatul-Wahi")
        self.assertEqual(tasnif.plain_letters("Barakātud-Du‘ā’"), "Barakatud-Dua")
        self.assertEqual(tasnif.plain_letters("Qur’ān and Qur'an"), "Quran and Quran")

    def test_english_apostrophes_stay(self):
        self.assertEqual(tasnif.plain_letters("Noah’s Ark, don’t, they're, God's"), "Noah’s Ark, don’t, they're, God's")

    def test_other_scripts_untouched(self):
        self.assertEqual(tasnif.plain_letters("کشتی نوح، مسیحؑ"), "کشتی نوح، مسیحؑ")

    def test_voice_text(self):
        self.assertEqual(for_voice("Kashtī-e-Nūḥ by the Promised Messiah (as)."),
                         "Kashti-e-Nuh by the Promised Messiah, peace be upon him.")


if __name__ == "__main__":
    unittest.main()
