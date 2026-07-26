from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from failure_doctor.rpa_web.browseract_adapter import (
    BrowserActAdapter,
    BrowserActError,
    BrowserActUnavailableError,
)


class BrowserActAdapterTests(unittest.TestCase):
    @patch("failure_doctor.rpa_web.browseract_adapter.resolve_cli_command", return_value="")
    def test_missing_cli_is_not_reported_as_ready(self, _which) -> None:
        with self.assertRaises(BrowserActUnavailableError):
            BrowserActAdapter()

    @patch("failure_doctor.rpa_web.browseract_adapter.resolve_cli_command", return_value="browser-act")
    @patch("failure_doctor.rpa_web.browseract_adapter.subprocess.run")
    def test_state_uses_named_session_and_returns_output(self, run, _which) -> None:
        run.side_effect = [
            subprocess.CompletedProcess([], 0, stdout="core skill", stderr=""),
            subprocess.CompletedProcess([], 0, stdout="[1] button Save", stderr=""),
        ]
        adapter = BrowserActAdapter()

        result = adapter.state("task-1")

        self.assertTrue(result.command_succeeded)
        self.assertIn("button Save", result.stdout)
        self.assertEqual(
            run.call_args_list[0].args[0],
            ["browser-act", "get-skills", "core", "--skill-version", "2.0.2"],
        )
        self.assertEqual(run.call_args_list[1].args[0], ["browser-act", "--session", "task-1", "state"])

    @patch("failure_doctor.rpa_web.browseract_adapter.resolve_cli_command", return_value="browser-act")
    @patch("failure_doctor.rpa_web.browseract_adapter.subprocess.run")
    def test_input_evidence_does_not_store_value_or_raw_output(self, run, _which) -> None:
        secret = "private-value-123"
        run.side_effect = [
            subprocess.CompletedProcess([], 0, stdout="core skill", stderr=""),
            subprocess.CompletedProcess([], 0, stdout=f"typed {secret}", stderr=""),
        ]
        with TemporaryDirectory() as tmp:
            adapter = BrowserActAdapter(evidence_root=tmp)
            result = adapter.input("task-1", 2, secret)
            evidence = json.loads(Path(result.evidence_path).read_text(encoding="utf-8"))

        serialized = json.dumps(evidence)
        self.assertNotIn(secret, serialized)
        self.assertEqual(evidence["metadata"]["value_chars"], len(secret))
        self.assertEqual(evidence["business_success"], "not_evaluated")
        self.assertNotIn("stdout", evidence)

    @patch("failure_doctor.rpa_web.browseract_adapter.resolve_cli_command", return_value="browser-act")
    def test_rejects_unsafe_session_and_url_before_subprocess(self, _which) -> None:
        adapter = BrowserActAdapter()
        with self.assertRaises(BrowserActError):
            adapter.state("bad session")
        with self.assertRaises(BrowserActError):
            adapter.open_session("task-1", "chrome", "file:///private/profile")

    @patch("failure_doctor.rpa_web.browseract_adapter.resolve_cli_command", return_value="browser-act")
    @patch("failure_doctor.rpa_web.browseract_adapter.subprocess.run")
    def test_check_ready_uses_browser_inventory(self, run, _which) -> None:
        run.side_effect = [
            subprocess.CompletedProcess([], 0, stdout="core skill", stderr=""),
            subprocess.CompletedProcess([], 0, stdout="No browsers found.", stderr=""),
        ]
        result = BrowserActAdapter().check_ready()

        self.assertTrue(result.command_succeeded)
        self.assertIn("No browsers found", result.stdout)
        self.assertEqual(run.call_args_list[1].args[0], ["browser-act", "browser", "list"])

    @patch("failure_doctor.rpa_web.browseract_adapter.resolve_cli_command", return_value="browser-act")
    @patch("failure_doctor.rpa_web.browseract_adapter.subprocess.run")
    def test_failed_handshake_blocks_browser_command(self, run, _which) -> None:
        run.return_value = subprocess.CompletedProcess([], 1, stdout="", stderr="stale skill")

        result = BrowserActAdapter().state("task-1")

        self.assertFalse(result.command_succeeded)
        self.assertEqual(result.operation, "skill_handshake")
        self.assertEqual(run.call_count, 1)

    @patch("failure_doctor.rpa_web.browseract_adapter.resolve_cli_command", return_value="browser-act")
    @patch("failure_doctor.rpa_web.browseract_adapter.subprocess.run")
    def test_handshake_runs_once_per_adapter(self, run, _which) -> None:
        run.side_effect = [
            subprocess.CompletedProcess([], 0, stdout="core skill", stderr=""),
            subprocess.CompletedProcess([], 0, stdout="No browsers found.", stderr=""),
            subprocess.CompletedProcess([], 0, stdout="No browsers found.", stderr=""),
        ]
        adapter = BrowserActAdapter(skill_version="2.0.2")

        adapter.check_ready()
        adapter.check_ready()

        self.assertEqual(run.call_count, 3)

    @patch("failure_doctor.rpa_web.browseract_adapter.resolve_cli_command", return_value="browser-act")
    @patch("failure_doctor.rpa_web.browseract_adapter.subprocess.run")
    def test_diagnose_distinguishes_ready_from_configured(self, run, _which) -> None:
        run.side_effect = [
            subprocess.CompletedProcess([], 0, stdout="core skill", stderr=""),
            subprocess.CompletedProcess([], 0, stdout="browser-act 1.1.0\n", stderr=""),
            subprocess.CompletedProcess([], 0, stdout='{"ok":true,"browsers":[],"total":0}', stderr=""),
            subprocess.CompletedProcess([], 0, stdout='{"ok":true,"sessions":[]}', stderr=""),
        ]

        report = BrowserActAdapter().diagnose()

        self.assertTrue(report.installed)
        self.assertTrue(report.skill_ready)
        self.assertFalse(report.configured)
        self.assertFalse(report.operational)
        self.assertEqual(report.cli_version, "1.1.0")
        self.assertEqual(report.browser_count, 0)

    @patch("failure_doctor.rpa_web.browseract_adapter.resolve_cli_command", return_value="browser-act")
    @patch("failure_doctor.rpa_web.browseract_adapter.subprocess.run")
    def test_navigation_screenshot_and_close_use_verified_commands(self, run, _which) -> None:
        run.side_effect = [
            subprocess.CompletedProcess([], 0, stdout="core skill", stderr=""),
            subprocess.CompletedProcess([], 0, stdout="navigated", stderr=""),
            subprocess.CompletedProcess([], 0, stdout="saved", stderr=""),
            subprocess.CompletedProcess([], 0, stdout="closed", stderr=""),
        ]
        with TemporaryDirectory() as tmp:
            adapter = BrowserActAdapter()
            adapter.navigate("task-1", "https://example.com/path")
            adapter.screenshot("task-1", Path(tmp) / "page.png", full=True)
            adapter.close_session("task-1")

        self.assertEqual(
            run.call_args_list[1].args[0],
            ["browser-act", "--session", "task-1", "navigate", "https://example.com/path"],
        )
        self.assertEqual(run.call_args_list[2].args[0][-1], "--full")
        self.assertEqual(
            run.call_args_list[3].args[0],
            ["browser-act", "session", "close", "task-1"],
        )


if __name__ == "__main__":
    unittest.main()
