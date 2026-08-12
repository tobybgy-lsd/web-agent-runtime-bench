from __future__ import annotations

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
TEXT_ASSETS = (
    ROOT / "README.zh-CN.md",
    ROOT / "failure_doctor" / "console" / "templates" / "index.html",
    ROOT / "failure_doctor" / "console" / "static" / "console.js",
    ROOT / "failure_doctor" / "console" / "static" / "console.css",
)


class ConsoleTextEncodingTests(unittest.TestCase):
    def test_public_console_assets_are_valid_utf8_without_mojibake_markers(self) -> None:
        for path in TEXT_ASSETS:
            with self.subTest(path=path.name):
                text = path.read_text(encoding="utf-8")
                self.assertNotIn("\ufffd", text)
                self.assertNotIn("锛", text)
                self.assertFalse(any("\ue000" <= character <= "\uf8ff" for character in text))
