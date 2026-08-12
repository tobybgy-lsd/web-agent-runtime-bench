from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "failure_doctor" / "console" / "templates" / "index.html").read_text(encoding="utf-8")
JS = (ROOT / "failure_doctor" / "console" / "static" / "console.js").read_text(encoding="utf-8")
CSS = (ROOT / "failure_doctor" / "console" / "static" / "console.css").read_text(encoding="utf-8")


class ConsolePublicUiTests(unittest.TestCase):
    def test_main_console_copy_avoids_unverified_production_claims(self) -> None:
        combined = HTML + JS
        for forbidden in (
            "Root Cause Diagnosis",
            "production ready",
            "ready for production",
            "automatic self-healing",
            "fully autonomous",
            "unattended captcha",
            "captcha bypass",
            "slider bypass",
            "fingerprint bypass",
            "Frida",
            "Xposed",
        ):
            self.assertNotIn(forbidden, combined)
        self.assertIn("本地诊断 Playwright 失败", HTML)

    def test_public_console_only_exposes_verified_local_actions(self) -> None:
        self.assertIn('id="run-benchmark"', HTML)
        self.assertIn('id="refresh-status"', HTML)
        self.assertIn('id="refresh-reports"', HTML)
        self.assertIn("/api/lite/benchmark/run", JS)
        self.assertIn("/api/status", JS)
        self.assertIn("/api/reports", JS)
        self.assertNotIn("/api/android/", JS)
        self.assertNotIn("/api/web-rpa/", JS)

    def test_cookie_csrf_tokens_are_used_without_exposing_console_token(self) -> None:
        self.assertIn("TOKEN_INJECTION_PLACEHOLDER", HTML)
        self.assertIn('"X-CSRF-Token"', JS)
        self.assertIn('credentials: "same-origin"', JS)


if __name__ == "__main__":
    unittest.main()
