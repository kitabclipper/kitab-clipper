"""Keys that survive updates and new installs. Uses its own entry in Windows
Credential Manager, never the app's."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kitab import google, kept_keys

ENTRY = f"KitabClipper-test-{os.getpid()}"


@unittest.skipUnless(sys.platform == "win32", "Windows Credential Manager")
class KeptKeys(unittest.TestCase):
    def setUp(self):
        self.addCleanup(kept_keys.write, {}, ENTRY)
        read, write = kept_keys.read, kept_keys.write
        for name, fn in (("read", lambda: read(ENTRY)), ("write", lambda s: write(s, ENTRY))):
            p = mock.patch.object(kept_keys, name, fn)
            p.start()
            self.addCleanup(p.stop)
        self.install()

    def install(self) -> Path:
        """A copy of the app in a new, empty folder."""
        f = Path(tempfile.mkdtemp()) / "data" / "settings.json"
        for name in ("SETTINGS", "_APP_SETTINGS"):
            p = mock.patch.object(google, name, f)
            p.start()
            self.addCleanup(p.stop)
        return f

    def test_a_new_install_gets_the_keys_and_limits_back(self):
        google.save_settings({"elevenlabs_api_key": "el-1", "deepgram_api_key": "dg-1", "elevenlabs_monthly_limit": 0.0, "glossary": "g"})
        self.install()
        self.assertEqual(google.load_settings(), {"elevenlabs_api_key": "el-1", "deepgram_api_key": "dg-1", "elevenlabs_monthly_limit": 0.0})

    def test_a_removed_key_stays_removed(self):
        google.save_settings({"elevenlabs_api_key": "el-1", "deepgram_api_key": "dg-1"})
        google.save_settings({"elevenlabs_api_key": ""})
        self.assertEqual(google.load_settings()["elevenlabs_api_key"], "")
        self.install()
        self.assertEqual(google.load_settings(), {"deepgram_api_key": "dg-1"})
        google.save_settings({"deepgram_api_key": ""})
        self.assertEqual(kept_keys.read(), {})

    def test_keys_from_an_older_version_are_kept_when_first_read(self):
        f = google.SETTINGS
        f.parent.mkdir(parents=True)
        f.write_text(json.dumps({"deepgram_api_key": "old"}), encoding="utf-8")
        google.load_settings()
        self.install()
        self.assertEqual(google.load_settings(), {"deepgram_api_key": "old"})

    def test_this_copys_own_key_wins(self):
        google.save_settings({"deepgram_api_key": "first"})
        self.install()
        google.save_settings({"deepgram_api_key": "second"})
        self.assertEqual(google.load_settings()["deepgram_api_key"], "second")

    def test_a_damaged_file_does_not_lose_the_keys(self):
        google.save_settings({"deepgram_api_key": "dg-1"})
        google.SETTINGS.write_text('{"deepgram_api_', encoding="utf-8")
        self.assertEqual(google.load_settings(), {"deepgram_api_key": "dg-1"})
        google.save_settings({"glossary": "g"})
        self.assertEqual(google.load_settings(), {"deepgram_api_key": "dg-1", "glossary": "g"})
        self.assertEqual(sorted(p.name for p in google.SETTINGS.parent.iterdir()), ["settings.damaged.json", "settings.json"])

    def test_works_without_credential_manager(self):
        with mock.patch.object(kept_keys, "_windows", return_value=None):
            google.save_settings({"deepgram_api_key": "dg-1"})
            self.assertEqual(google.load_settings(), {"deepgram_api_key": "dg-1"})

    def test_another_settings_file_never_touches_the_kept_keys(self):
        google.save_settings({"deepgram_api_key": "real"})
        with mock.patch.object(google, "SETTINGS", Path(tempfile.mkdtemp()) / "settings.json"):
            self.assertEqual(google.load_settings(), {})
            google.save_settings({"deepgram_api_key": "made-up"})
        self.assertEqual(kept_keys.read(), {"deepgram_api_key": "real"})


if __name__ == "__main__":
    unittest.main()
