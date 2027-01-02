"""The Advanced settings switch: off until chosen, and saved as a plain yes or no."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kitab import api, google


class Advanced(unittest.TestCase):
    def test_off_until_switched_on(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(google, "SETTINGS", Path(d) / "settings.json"):
            self.assertFalse(google.public_settings()["advanced"])
            self.assertTrue(api.cmd_settings_set({"advanced": True})["advanced"])
            self.assertTrue(api.cmd_settings_set({"glossary": "g"})["advanced"])
            self.assertFalse(api.cmd_settings_set({"advanced": False})["advanced"])
