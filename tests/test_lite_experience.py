from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from failure_doctor.benchmark.loader import load_suite
from failure_doctor.benchmark.scoring import score_case
from failure_doctor.console.server import create_console_app
from failure_doctor.lite import capability_report


ROOT = Path(__file__).resolve().parents[1]


class LiteCliTests(unittest.TestCase):
    def test_default_help_only_promotes_quick_commands(self) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "failure_doctor", "--help"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("{diagnose,heal,bench,console,doctor,advanced}", result.stdout)
        self.assertNotIn("android-real-pilot", result.stdout)

    def test_advanced_help_keeps_legacy_commands(self) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "failure_doctor", "advanced"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("android-real-pilot", result.stdout)
        self.assertIn("worker", result.stdout)

    def test_doctor_core_profile_uses_real_writable_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            report = capability_report(Path(tmp) / "doctor-work")

        self.assertEqual(report["status"], "ready")
        self.assertTrue(report["profiles"]["core"]["ready"])
        self.assertFalse(report["profiles"]["enterprise"]["ready"])
        self.assertIn("integration configuration", report["profiles"]["enterprise"]["missing"])
        self.assertEqual(report["external_requests"], 0)


class LiteBenchmarkTests(unittest.TestCase):
    def test_lite_suite_runs_classifier_against_independent_expectations(self) -> None:
        cases = load_suite("lite-core")
        results = [score_case(case) for case in cases]

        self.assertEqual(len(results), 8)
        self.assertTrue(all(item["evaluation_mode"] == "classifier" for item in results))
        self.assertTrue(all(item["diagnosis_correct"] for item in results))
        self.assertTrue(all(item["evidence_contract_valid"] for item in results))

    def test_wrong_expected_classification_fails_instead_of_self_scoring(self) -> None:
        case = load_suite("lite-core")[0]
        case["expected_failure_type"] = "deliberately_wrong"

        result = score_case(case)

        self.assertFalse(result["diagnosis_correct"])
        self.assertEqual(result["benchmark_score"], 0.0)


class LiteConsoleTests(unittest.TestCase):
    def test_lite_overview_and_benchmark_routes_write_real_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = create_console_app(workspace=tmp, mode="bench")
            read_headers = {"X-Console-Token": app.token}
            status, _, body = app.handle("GET", "/api/lite/overview", read_headers, b"")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body)["benchmark_count"], 0)

            write_headers = {**read_headers, "Content-Type": "application/json"}
            status, _, body = app.handle(
                "POST",
                "/api/lite/benchmark/run",
                write_headers,
                b'{"suite":"lite-core"}',
            )
            payload = json.loads(body)

            self.assertEqual(status, 200)
            self.assertEqual(payload["manifest"]["status"], "pass")
            self.assertTrue((Path(payload["report_dir"]) / "benchmark_manifest.json").exists())
            self.assertTrue((Path(tmp) / "audit.jsonl").exists())

    def test_readonly_console_cannot_run_benchmark(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = create_console_app(workspace=tmp, readonly=True)
            headers = {"X-Console-Token": app.token, "Content-Type": "application/json"}
            status, _, body = app.handle(
                "POST",
                "/api/lite/benchmark/run",
                headers,
                b'{"suite":"lite-core"}',
            )

        self.assertEqual(status, 409)
        self.assertIn("read-only", json.loads(body)["error"])

    def test_console_mode_is_server_owned_and_injected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = create_console_app(workspace=tmp, mode="diagnose")
            status, _, body = app.handle("GET", "/", {}, b"")

        self.assertEqual(status, 200)
        self.assertIn("window.CONSOLE_MODE = 'diagnose'", body.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
