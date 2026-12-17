"""Deepgram Flux voices, Urdu years, the say-it-like-this list and Urdu
words read by an Urdu voice inside English narration."""

import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import soundfile as sf

from kitab import deepgram_voice, google, mixed_voice, paths, say_as
from kitab.years import say_years_urdu, urdu_number


def wav_bytes(seconds=0.2):
    buf = io.BytesIO()
    sf.write(buf, np.zeros(int(24000 * seconds), dtype=np.float32), 24000, format="WAV")
    return buf.getvalue()


class Server:
    def __init__(self):
        self.urls = []

    def __call__(self, request, timeout=60):
        self.urls.append(request.full_url)
        data = wav_bytes()

        class R(io.BytesIO):
            def __enter__(s):
                return s

            def __exit__(s, *a):
                return False

        return R(data)


class Isolated(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.patches = [mock.patch.object(paths, "DATA", self.tmp), mock.patch.object(google, "SETTINGS", self.tmp / "settings.json")]
        for p in self.patches:
            p.start()
        say_as._cache = None

    def tearDown(self):
        for p in self.patches:
            p.stop()
        say_as._cache = None
        shutil.rmtree(self.tmp, ignore_errors=True)


class FluxVoices(Isolated):
    def test_karim_uses_flux_at_its_price(self):
        server = Server()
        v = deepgram_voice.DeepgramVoice("deepgram:flux:karim", "key-12345678", opener=server)
        v.speak(["Hello there."], self.tmp / "a.wav")
        self.assertIn("/v2/speak?model=flux-karim-en", server.urls[0])
        self.assertAlmostEqual(deepgram_voice.spent_dollars(), len("Hello there.") / 1000 * 0.045, places=6)

    def test_older_voices_keep_their_price_and_address(self):
        server = Server()
        deepgram_voice.DeepgramVoice("deepgram:orion", "key-12345678", opener=server).speak(["Hi you."], self.tmp / "b.wav")
        self.assertIn("/v1/speak?model=aura-2-orion-en", server.urls[0])
        self.assertAlmostEqual(deepgram_voice.spent_dollars(), len("Hi you.") / 1000 * 0.030, places=6)

    def test_usman_reads_urdu_only_and_years_in_words(self):
        with self.assertRaises(deepgram_voice.DeepgramError):
            deepgram_voice.DeepgramVoice("deepgram:flux:usman", "key-12345678")  # not an English voice
        v = deepgram_voice.DeepgramVoice("deepgram:flux:usman", "key-12345678", opener=Server(), language="ur")
        self.assertEqual(v.model, "flux-usman-ur")
        ids = [x["id"] for x in deepgram_voice.voices("ur")]
        self.assertEqual(ids, ["deepgram:flux:usman"])
        self.assertTrue(all("female" not in x["label"].lower() for x in deepgram_voice.voices("en") if "flux" in x["id"]))

    def test_older_months_still_count(self):
        (self.tmp / "deepgram-usage.json").write_text(json.dumps({deepgram_voice._month(): 1000}), encoding="utf-8")
        self.assertAlmostEqual(deepgram_voice.spent_dollars(), 0.03)
        deepgram_voice._add_usage(1000, 0.045)
        self.assertAlmostEqual(deepgram_voice.spent_dollars(), 0.075)


class UrduYears(unittest.TestCase):
    def test_years(self):
        self.assertEqual(urdu_number(1896), "اٹھارہ سو چھیانوے")
        self.assertEqual(urdu_number(2024), "دو ہزار چوبیس")
        self.assertEqual(urdu_number(1905), "انیس سو پانچ")
        self.assertEqual(say_years_urdu("۱۸۹۶ء میں"), "اٹھارہ سو چھیانوے عیسوی میں")
        self.assertEqual(say_years_urdu("اس کے 1500 صفحات ہیں"), "اس کے 1500 صفحات ہیں")


class SayAs(Isolated):
    def test_list_is_read_and_applied_to_the_voice_only(self):
        from kitab.voice import for_voice

        google.save_settings({"say_as": say_as.parse("Khalifatul Masih = Kha-lee-fa-tul Ma-seeh\nMasih = Ma-seeh\n")})
        self.assertEqual(for_voice("He met Khalifatul Masih the Fifth."), "He met Kha-lee-fa-tul Ma-seeh the Fifth.")
        self.assertEqual(for_voice("masih and masihi."), "Ma-seeh and masihi.")
        with self.assertRaisesRegex(ValueError, "Line 1"):
            say_as.parse("no equals sign here")


class UrduWords(unittest.TestCase):
    def test_runs(self):
        self.assertEqual(mixed_voice.runs("The book کشتی نوح was written in Qadian."),
                         [("en", "The book"), ("ur", "کشتی نوح"), ("en", "was written in Qadian.")])
        self.assertEqual(mixed_voice.runs("No Urdu here."), [("en", "No Urdu here.")])
        # An honorific sign stays with the English voice, which says it in full.
        self.assertEqual([k for k, _ in mixed_voice.runs("The Prophet ﷺ said.")], ["en"])

    def test_each_run_goes_to_its_voice(self):
        said = []

        class Fake:
            CLAUSE_PAUSE, SENTENCE_PAUSE, name = 0.1, 0.25, "fake"

            def __init__(self, tag):
                self.tag = tag

            def _say(self, text):
                said.append((self.tag, text))
                return np.zeros(2400, dtype=np.float32), 24000

        v = mixed_voice.MixedVoice(Fake("en"), Fake("ur"))
        with tempfile.TemporaryDirectory() as d:
            v.speak(["The book کشتی نوح was written in Qadian.", "Plain English."], Path(d) / "x.wav")
        self.assertEqual(said, [("en", "The book"), ("ur", "کشتی نوح"), ("en", "was written in Qadian."), ("en", "Plain English.")])


if __name__ == "__main__":
    unittest.main()


class AuthorInUrdu(unittest.TestCase):
    def test_his_title_in_an_urdu_video(self):
        from kitab import authors

        self.assertEqual(authors.in_language(authors.PROMISED_MESSIAH, "ur"), "حضرت مسیح موعود علیہ السلام")
        self.assertEqual(authors.in_language(authors.PROMISED_MESSIAH, "en"), authors.PROMISED_MESSIAH)
        self.assertEqual(authors.in_language("Hazrat Mirza Tahir Ahmad", "ur"), "Hazrat Mirza Tahir Ahmad")


class Pace(Isolated):
    def test_english_played_faster_urdu_left(self):
        server = Server()
        tone = np.sin(np.linspace(0, 2000, 24000)).astype(np.float32) * 0.3  # one second of sound
        with mock.patch.object(deepgram_voice.DeepgramVoice, "_read", lambda self, s: (tone, 24000)):
            fast = deepgram_voice.DeepgramVoice("deepgram:flux:karim", "key-12345678", opener=server, pace=1.2)
            a, _ = fast._say("Hello.")
            self.assertAlmostEqual(len(a) / 24000, 1 / 1.2, delta=0.03)
            urdu = deepgram_voice.DeepgramVoice("deepgram:flux:usman", "key-12345678", opener=server, language="ur", pace=1.2)
            self.assertEqual(urdu.pace, 1.0)
        self.assertEqual(deepgram_voice.pace_factor({}), 1.1)
        self.assertEqual(deepgram_voice.pace_factor({"deepgram_pace": "natural"}), 1.0)


class FullNameWithDeepgram(unittest.TestCase):
    def test_deepgram_voice_names_him_in_full(self):
        import dataclasses

        from kitab import authors
        from kitab.book import Sourced

        dg = deepgram_voice.DeepgramVoice("deepgram:flux:karim", "key-12345678")

        @dataclasses.dataclass(frozen=True)
        class B:
            author: Sourced

        b = B(Sourced(authors.PROMISED_MESSIAH))
        self.assertEqual(authors.for_voice(b, dg).author.value, "Hazrat Mirza Ghulam Ahmad (as)")
        self.assertEqual(authors.for_voice(b, mixed_voice.MixedVoice(dg)).author.value, "Hazrat Mirza Ghulam Ahmad (as)")
        self.assertEqual(authors.for_voice(b, object()).author.value, authors.PROMISED_MESSIAH)  # built-in voice
        other = B(Sourced("Hazrat Mirza Tahir Ahmad"))
        self.assertEqual(authors.for_voice(other, dg).author.value, "Hazrat Mirza Tahir Ahmad")
