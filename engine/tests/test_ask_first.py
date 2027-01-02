"""Tauri replaces confirm() with one that answers later, so a plain `if (!confirm(...))` never stops anything."""
import re
import unittest
from pathlib import Path

UI = Path(__file__).resolve().parents[2] / "ui"


class AskFirst(unittest.TestCase):
    def test_questions_wait_for_the_answer(self):
        asked = 0
        for name in ("app.js", "setup.js"):
            code = (UI / name).read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"\b(confirm|alert)\(", code), f"{name}: use `await ask(...)` from ask.js")
            asked += len(re.findall(r"await ask\(", code))
            self.assertEqual(len(re.findall(r"\bask\(", code)), len(re.findall(r"await ask\(", code)), name)
        self.assertGreaterEqual(asked, 14)
