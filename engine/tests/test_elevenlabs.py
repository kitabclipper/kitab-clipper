"""ElevenLabs voice, against a stand-in server: no key or credit is used."""

import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import numpy as np

from kitab import api, authors, deepgram_voice, elevenlabs_voice, google, mixed_voice, paths

BRIAN = "elevenlabs:brian"


class Answer(io.BytesIO):
    def __init__(self, data, request_id):
        super().__init__(data)
        self.headers = {"request-id": request_id}


class FakeServer:
    """Records each request and answers with 24 kHz 16-bit sound or an error."""

    def __init__(self, fail=None, body=b"{}", data=None):
        self.requests, self.fail, self.body, self.data = [], fail, body, data

    def __call__(self, request, timeout=None):
        self.requests.append(request)
        if isinstance(self.fail, int):
            raise urllib.error.HTTPError(request.full_url, self.fail, "err", {}, io.BytesIO(self.body))
        if self.fail:
            raise self.fail
        words = len(json.loads(request.data)["text"].split())
        sound = (3000 * np.ones(int(24000 * 0.3 * words))).astype("<i2").tobytes()
        return Answer(sound if self.data is None else self.data, f"r{len(self.requests)}")

    def sent(self, n):
        return json.loads(self.requests[n].data)


class ElevenLabs(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        for target, name, value in ((paths, "DATA", self.tmp), (google, "SETTINGS", self.tmp / "settings.json")):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def voice(self, server, **kw):
        return elevenlabs_voice.ElevenLabsVoice(BRIAN, "secret-key-1234", opener=server, **kw)

    def test_sends_the_chosen_voice_and_keeps_the_key_out_of_the_address(self):
        server = FakeServer()
        self.voice(server).speak(["One two three."], self.tmp / "a.wav")
        req = server.requests[0]
        self.assertTrue(req.full_url.startswith("https://api.elevenlabs.io/v1/text-to-speech/nPczCjzI2devNBz1zQrb?"))
        self.assertNotIn("secret", req.full_url)
        self.assertEqual(req.get_header("Xi-api-key"), "secret-key-1234")
        self.assertEqual(server.sent(0), {"text": "One two three.", "model_id": "eleven_v4",
                                          "voice_settings": {"stability": 0.5, "similarity_boost": 0.75}})

    def test_times_every_word_and_reuses_sentences(self):
        server = FakeServer()
        voice = self.voice(server)
        result = voice.speak(["One two three.", "Four five."], self.tmp / "a.wav")
        self.assertAlmostEqual(result.duration, 0.9 + 0.35 + 0.6, delta=0.05)
        self.assertEqual([w.text for w in result.words], ["One", "two", "three.", "Four", "five."])
        again = self.voice(server)
        again.speak(["One two three.", "Four five."], self.tmp / "b.wav")
        self.assertEqual((len(server.requests), again.characters), (2, 0))

    def test_links_sentences_to_the_three_before(self):
        server = FakeServer()
        self.voice(server).speak(["A one.", "B two.", "C three.", "D four.", "E five."], self.tmp / "a.wav")
        self.assertNotIn("previous_request_ids", server.sent(0))
        self.assertEqual(server.sent(1)["previous_request_ids"], ["r1"])
        self.assertEqual(server.sent(4)["previous_request_ids"], ["r2", "r3", "r4"])

    def test_a_kept_sentence_breaks_the_link(self):
        server = FakeServer()
        self.voice(server).speak(["Kept one."], self.tmp / "a.wav")
        self.voice(server).speak(["New one.", "Kept one.", "New two."], self.tmp / "b.wav")
        self.assertNotIn("previous_request_ids", server.sent(2))

    def test_monthly_limit_stops_before_sending(self):
        server = FakeServer()
        with self.assertRaisesRegex(ValueError, "limit of \\$0.00"):
            self.voice(server, limit=0.0).speak(["One two."], self.tmp / "a.wav")
        self.assertEqual(server.requests, [])
        self.voice(server, limit=0.08).speak(["x" * 1000], self.tmp / "a.wav")
        self.assertAlmostEqual(elevenlabs_voice.spent_dollars(), 0.08)
        with self.assertRaisesRegex(ValueError, "Stopped before paying"):
            self.voice(server, limit=0.08).speak(["Two."], self.tmp / "a.wav")

    def test_one_video_cannot_send_too_much(self):
        server = FakeServer()
        with self.assertRaisesRegex(ValueError, "6,000 characters"):
            self.voice(server, limit=100).speak(["x" * 4000, "y" * 4000], self.tmp / "a.wav")
        self.assertEqual(len(server.requests), 1)

    def test_refused_requests_are_not_counted_and_say_why(self):
        quota = b'{"detail": {"status": "quota_exceeded", "message": "m"}}'
        bad = b'{"detail": {"status": "invalid_api_key", "message": "m"}}'
        for code, body, says in ((401, quota, "out of credits"), (401, bad, "refused the API key"), (402, b"{}", "paid plan"),
                                 (429, b"{}", "Wait a minute"), (500, b"oops", "500"), (422, b'{"detail": [1]}', "422")):
            with self.assertRaisesRegex(ValueError, says):
                self.voice(FakeServer(code, body)).speak(["One."], self.tmp / "a.wav")
        with self.assertRaisesRegex(ValueError, "could not be reached"):
            self.voice(FakeServer(urllib.error.URLError("no route"))).speak(["One."], self.tmp / "a.wav")
        self.assertEqual(elevenlabs_voice.spent_dollars(), 0)

    def test_a_lost_answer_still_counts(self):
        with self.assertRaisesRegex(ValueError, "could not be reached"):
            self.voice(FakeServer(TimeoutError())).speak(["Hello."], self.tmp / "a.wav")
        self.assertGreater(elevenlabs_voice.spent_dollars(), 0)

    def test_bad_sound_is_never_kept(self):
        with self.assertRaisesRegex(ValueError, "not audio"):
            self.voice(FakeServer(data=b"no")).speak(["Hello."], self.tmp / "a.wav")
        self.assertFalse(list(self.tmp.rglob("elevenlabs-cache/**/*.wav")))

    def test_needs_a_key_and_a_known_voice(self):
        with self.assertRaisesRegex(ValueError, "API key"):
            elevenlabs_voice.ElevenLabsVoice(BRIAN, " ")
        with self.assertRaisesRegex(ValueError, "no voice"):
            elevenlabs_voice.ElevenLabsVoice("elevenlabs:nobody", "k")

    def test_listed_only_with_a_key_and_the_key_is_never_shown(self):
        with mock.patch("kitab.voice.voice_names", return_value=[]):
            self.assertNotIn(BRIAN, [v["id"] for v in api.cmd_voices()])
            shown = api.cmd_settings_set({"elevenlabs_api_key": " secret-key-1234 ", "elevenlabs_monthly_limit": "7.5"})
            self.assertIn(BRIAN, [v["id"] for v in api.cmd_voices()])
            self.assertNotIn(BRIAN, [v["id"] for v in api.cmd_voices("ur")])
        self.assertEqual((shown["elevenlabs_key_hint"], shown["elevenlabs_monthly_limit"]), ("…1234", 7.5))
        self.assertNotIn("secret-key", json.dumps(shown))
        made = api.make_voice(BRIAN)
        self.assertEqual((made.name, made.limit), (BRIAN, 7.5))
        with self.assertRaisesRegex(ValueError, "number of US dollars"):
            api.cmd_settings_set({"elevenlabs_monthly_limit": "lots"})

    def test_cost_note_names_each_company(self):
        brian = self.voice(FakeServer())
        brian.characters = 1000
        self.assertEqual(api.online_note(brian), ["Read online by ElevenLabs: 1,000 characters, about $0.08."])
        usman = deepgram_voice.DeepgramVoice("deepgram:flux:usman", "k", language="ur")
        notes = api.online_note(mixed_voice.MixedVoice(brian, usman))
        self.assertEqual(len(notes), 2)
        self.assertIn("reused", notes[1])

    def test_names_the_promised_messiah_in_full(self):
        from types import SimpleNamespace

        with mock.patch("dataclasses.replace", side_effect=lambda o, **kw: SimpleNamespace(**{**vars(o), **kw})):
            book = SimpleNamespace(author=SimpleNamespace(value=authors.PROMISED_MESSIAH))
            self.assertEqual(authors.for_voice(book, self.voice(FakeServer())).author.value, authors.FULL_NAME)


if __name__ == "__main__":
    unittest.main()
