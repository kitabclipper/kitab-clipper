"""Voice plug-ins: a folder with voice.json and any program that writes a WAV."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import soundfile as sf

from kitab import paths, plugin_voice

# A stand-in text-to-speech program: half a second of tone per word, at 16 kHz,
# so the app's resampling to 24 kHz is exercised too.
FAKE_TTS = """
import sys, numpy as np, soundfile as sf
text = open(sys.argv[1], encoding="utf-8").read()
if "FAIL" in text:
    print("model crashed", file=sys.stderr); sys.exit(3)
n = len(text.split())
sf.write(sys.argv[2], (0.2 * np.sin(np.arange(8000 * n) / 16000 * 2 * np.pi * 200)).astype("float32"), 16000)
"""


class PluginVoices(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        p = mock.patch.object(paths, "DATA", self.tmp)
        p.start()
        self.addCleanup(p.stop)
        good = self.tmp / "voices" / "plugins" / "fake"
        good.mkdir(parents=True)
        (good / "tts.py").write_text(FAKE_TTS, encoding="utf-8")
        (good / "voice.json").write_text(json.dumps({
            "label": "Fake voice",
            "command": [sys.executable, "tts.py", "{text_file}", "{out}"],
        }), encoding="utf-8")
        broken = self.tmp / "voices" / "plugins" / "broken"
        broken.mkdir()
        (broken / "voice.json").write_text('{"command": ["x.exe"]}', encoding="utf-8")  # no {out}

    def test_only_valid_plugins_are_listed(self):
        self.assertEqual(plugin_voice.available(), [{"id": "plugin:fake", "label": "Fake voice", "group": "plugin"}])

    def test_speaks_resamples_and_times_words(self):
        voice = plugin_voice.PluginVoice("plugin:fake")
        result = voice.speak(["One two three.", "Four five."], self.tmp / "out.wav")
        audio, rate = sf.read(result.wav)
        self.assertEqual(rate, 24000)
        self.assertAlmostEqual(result.duration, 1.5 + 0.35 + 1.0, delta=0.05)
        self.assertEqual([w.text for w in result.words], ["One", "two", "three.", "Four", "five."])
        self.assertGreater(result.words[3].start, 1.5)

    def test_failure_is_reported_plainly(self):
        voice = plugin_voice.PluginVoice("plugin:fake")
        with self.assertRaisesRegex(ValueError, "model crashed"):
            voice.speak(["This will FAIL."], self.tmp / "out.wav")

    def test_unknown_or_escaping_names_are_refused(self):
        for name in ("plugin:missing", "plugin:../fake", "plugin:broken"):
            with self.assertRaises(ValueError):
                plugin_voice.PluginVoice(name)


if __name__ == "__main__":
    unittest.main()
