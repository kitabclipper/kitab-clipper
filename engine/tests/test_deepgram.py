"""Deepgram voice, against a stand-in server: no key or credit is used."""

import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import numpy as np
import soundfile as sf

from kitab import deepgram_voice, paths


def wav_bytes(seconds: float) -> bytes:
    buf = io.BytesIO()
    sf.write(buf, (0.1 * np.ones(int(24000 * seconds))).astype(np.float32), 24000, format="WAV")
    return buf.getvalue()


class FakeServer:
    """Records each request and answers with audio or an error."""

    def __init__(self, fail=None):
        self.requests = []
        self.fail = fail

    def __call__(self, request, timeout=None):
        self.requests.append(request)
        if isinstance(self.fail, int):
            raise urllib.error.HTTPError(request.full_url, self.fail, "err", {}, io.BytesIO(b'{"err_msg": "nope"}'))
        if self.fail == "offline":
            raise urllib.error.URLError("no route")
        words = len(json.loads(request.data)["text"].split())
        return io.BytesIO(wav_bytes(0.3 * words))


class Deepgram(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        p = mock.patch.object(paths, "DATA", tmp)
        p.start()
        self.addCleanup(p.stop)
        self.tmp = tmp

    def test_reads_and_reuses_sentences(self):
        server = FakeServer()
        voice = deepgram_voice.DeepgramVoice("deepgram:orion", "secret-key-1234", opener=server)
        result = voice.speak(["One two three.", "Four five."], self.tmp / "a.wav")
        self.assertEqual(len(server.requests), 2)
        req = server.requests[0]
        self.assertIn("model=aura-2-orion-en", req.full_url)
        self.assertIn("container=wav", req.full_url)
        self.assertNotIn("secret", req.full_url)  # the key travels only in the header
        self.assertEqual(req.get_header("Authorization"), "Token secret-key-1234")
        self.assertAlmostEqual(result.duration, 0.9 + 0.35 + 0.6, delta=0.05)
        self.assertEqual([w.text for w in result.words], ["One", "two", "three.", "Four", "five."])
        self.assertEqual(voice.characters, len("One two three.") + len("Four five."))

        again = deepgram_voice.DeepgramVoice("deepgram:orion", "secret-key-1234", opener=server)
        again.speak(["One two three."], self.tmp / "b.wav")
        self.assertEqual(len(server.requests), 2)  # read before: nothing sent, nothing charged
        self.assertEqual(again.characters, 0)

    def test_plain_errors(self):
        cases = {401: "refused the API key", 402: "out of credit", 429: "limiting", 500: "could not read", "offline": "could not be reached"}
        for fail, words in cases.items():
            voice = deepgram_voice.DeepgramVoice("deepgram:arcas", "k" * 10, opener=FakeServer(fail))
            with self.assertRaisesRegex(deepgram_voice.DeepgramError, words):
                voice.speak([f"Sentence for {fail}."], self.tmp / "x.wav")

    def test_one_video_cannot_overspend(self):
        server = FakeServer()
        voice = deepgram_voice.DeepgramVoice("deepgram:orion", "key-12345678", opener=server)
        long_sentence = "word " * 290 + "end."  # about 1,450 characters
        four = [long_sentence.replace("end", w) for w in ("end", "stop", "done", "last")]
        voice.speak(four, self.tmp / "a.wav")  # about 5,820: allowed
        with self.assertRaisesRegex(deepgram_voice.DeepgramError, "Stopped before paying"):
            voice.speak(["One more sentence that would go over. " * 6], self.tmp / "b.wav")  # 222 more: over 6,000
        self.assertEqual(len(server.requests), 4)  # the fifth was never sent

    def test_monthly_limit_stops_before_sending(self):
        server = FakeServer()
        # $0.001 allows about 33 characters this month.
        voice = deepgram_voice.DeepgramVoice("deepgram:orion", "key-12345678", opener=server, limit=0.001)
        voice.speak(["Short one."], self.tmp / "a.wav")
        with self.assertRaisesRegex(deepgram_voice.DeepgramError, "month.s Deepgram limit"):
            voice.speak(["This sentence is long enough to pass the small limit."], self.tmp / "b.wav")
        self.assertEqual(len(server.requests), 1)
        self.assertEqual(deepgram_voice.spent_this_month(), len("Short one."))
        # A new run (another video) still respects the month's total.
        again = deepgram_voice.DeepgramVoice("deepgram:arcas", "key-12345678", opener=server, limit=0.001)
        with self.assertRaisesRegex(deepgram_voice.DeepgramError, "month.s Deepgram limit"):
            again.speak(["Another fresh sentence for a new video here."], self.tmp / "c.wav")
        zero = deepgram_voice.DeepgramVoice("deepgram:orion", "key-12345678", opener=server, limit=0)
        with self.assertRaises(deepgram_voice.DeepgramError):
            zero.speak(["Anything."], self.tmp / "d.wav")
        self.assertEqual(len(server.requests), 1)

    def test_refused_requests_are_not_counted(self):
        for fail in (401, 402, "offline"):
            voice = deepgram_voice.DeepgramVoice("deepgram:orion", "key-12345678", opener=FakeServer(fail))
            with self.assertRaises(deepgram_voice.DeepgramError):
                voice.speak([f"Refused sentence {fail}."], self.tmp / "x.wav")
        self.assertEqual(deepgram_voice.spent_this_month(), 0)

    def test_needs_key_and_known_voice(self):
        with self.assertRaisesRegex(deepgram_voice.DeepgramError, "Settings"):
            deepgram_voice.DeepgramVoice("deepgram:orion", "  ")
        with self.assertRaises(deepgram_voice.DeepgramError):
            deepgram_voice.DeepgramVoice("deepgram:nobody", "key")

    def test_listed_only_with_a_key(self):
        from kitab import api, google

        with mock.patch.object(google, "load_settings", return_value={}):
            self.assertFalse(any(v["id"].startswith("deepgram:") for v in api.cmd_voices()))
        with mock.patch.object(google, "load_settings", return_value={"deepgram_api_key": "abc"}):
            ids = [v["id"] for v in api.cmd_voices()]
            self.assertIn("deepgram:orion", ids)


if __name__ == "__main__":
    unittest.main()
