from __future__ import annotations

import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

from failure_doctor.console.server import create_console_app
from failure_doctor.rpa_web.browser_backends import browser_backend_status_payload, detect_browser_backends


class BrowserBackendTests(unittest.TestCase):
    @patch("failure_doctor.rpa_web.browser_backends.resolve_cli_command")
    @patch("failure_doctor.rpa_web.browser_backends.importlib.util.find_spec")
    def test_detection_reports_only_locally_available_backends(self, find_spec, which) -> None:
        find_spec.return_value = object()
        which.side_effect = lambda command: {
            "browser-act": r"C:\tools\browser-act.exe",
            "ego-browser": None,
        }.get(command)

        statuses = {item.backend_id: item for item in detect_browser_backends()}

        self.assertTrue(statuses["playwright"].available)
        self.assertTrue(statuses["browseract"].available)
        self.assertFalse(statuses["ego_browser"].available)
        self.assertIn("not found", statuses["ego_browser"].reason)

    @patch("failure_doctor.rpa_web.browser_backends.resolve_cli_command", return_value="")
    @patch("failure_doctor.rpa_web.browser_backends.importlib.util.find_spec", return_value=None)
    def test_payload_has_no_fake_default_when_nothing_is_installed(self, _find_spec, _which) -> None:
        payload = browser_backend_status_payload()

        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["default_backend"], "")
        self.assertEqual(payload["available_backends"], [])
        self.assertEqual(payload["operational_backends"], [])
        self.assertEqual(len(payload["backends"]), 3)

    @patch("failure_doctor.rpa_web.browseract_adapter.BrowserActAdapter.diagnose")
    @patch("failure_doctor.rpa_web.browser_backends.resolve_cli_command")
    @patch("failure_doctor.rpa_web.browser_backends.importlib.util.find_spec", return_value=None)
    def test_browseract_install_is_not_operational_without_browser(
        self, _find_spec, resolve_command, diagnose
    ) -> None:
        from failure_doctor.rpa_web.browseract_adapter import BrowserActCapabilityReport

        resolve_command.side_effect = lambda command: "browser-act" if command == "browser-act" else ""
        diagnose.return_value = BrowserActCapabilityReport(
            installed=True,
            skill_ready=True,
            configured=False,
            operational=False,
            cli_version="1.1.0",
            skill_version="2.0.2",
            browser_count=0,
            active_session_count=0,
            reason="CLI ready; no browser configured",
        )

        payload = browser_backend_status_payload()

        self.assertIn("browseract", payload["available_backends"])
        self.assertNotIn("browseract", payload["operational_backends"])
        browseract = next(item for item in payload["backends"] if item["backend_id"] == "browseract")
        self.assertFalse(browseract["runtime"]["operational"])

    def test_console_backend_endpoint_requires_authentication(self) -> None:
        with TemporaryDirectory() as tmp:
            app = create_console_app(workspace=Path(tmp) / "console", host="127.0.0.1", port=8765)

            status, _headers, _body = app.handle("GET", "/api/web-rpa/browser-backends", {}, b"")
            self.assertEqual(status, 403)

            status, _headers, body = app.handle(
                "GET",
                "/api/web-rpa/browser-backends",
                {"X-Console-Token": app.token},
                b"",
            )
            self.assertEqual(status, 200)
            self.assertIn(b'"backends"', body)
