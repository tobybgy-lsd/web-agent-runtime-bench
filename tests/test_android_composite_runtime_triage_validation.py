import json
import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class AndroidCompositeRuntimeTriageValidationTests(unittest.TestCase):
    def test_validation_runner_declares_primary_secondary_downstream_metrics(self):
        result = subprocess.run(
            [sys.executable, "-m", "tools.validation.run_android_composite_runtime_triage_validation"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        payload = json.loads((ROOT / "validation" / "android_composite_runtime_triage_validation.json").read_text(encoding="utf-8"))
        self.assertEqual(payload["status"], "pass")
        self.assertGreaterEqual(payload["total_cases"], 40)
        self.assertGreaterEqual(payload["primary_root_cause_correct"], 38)
        self.assertGreaterEqual(payload["secondary_cause_order_correct"], 38)
        self.assertGreaterEqual(payload["downstream_suppression_correct"], 38)
        self.assertEqual(payload["repair_order_valid"], payload["total_cases"])
        self.assertEqual(payload["forbidden_output_count"], 0)

    def test_p98_master_gate_exposes_android_composite_runtime_triage_pillar(self):
        result = subprocess.run(
            [sys.executable, "-m", "tools.validation.run_p98_master_gate"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=120,
        )

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        payload = json.loads((ROOT / "validation" / "p98_master_gate.json").read_text(encoding="utf-8"))
        pillar = payload["pillars"].get("android_composite_runtime_triage")
        self.assertIsNotNone(pillar)
        self.assertEqual(pillar["status"], "pass")


if __name__ == "__main__":
    unittest.main()
