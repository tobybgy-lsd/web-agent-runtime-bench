from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from failure_doctor.rpa_web.business_runner import PlaywrightTemplateRunner
from failure_doctor.rpa_web.failure_handoff import (
    apply_repair_proposal,
    build_failure_package,
)


class WebRpaFailureHandoffTests(unittest.TestCase):
    def test_build_failure_package_masks_secrets_and_summarizes_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            evidence_dir = Path(tmp)
            (evidence_dir / "console_errors.json").write_text(
                json.dumps([{"type": "error", "text": "button not found"}], ensure_ascii=False),
                encoding="utf-8",
            )
            (evidence_dir / "network_summary.json").write_text(
                json.dumps([{"url": "https://erp.local/api/save", "status": 500}], ensure_ascii=False),
                encoding="utf-8",
            )
            (evidence_dir / "trace.zip").write_bytes(b"trace")

            result = {
                "ok": False,
                "status": "FAIL",
                "reason": "selector timeout",
                "runner": "playwright_real_template",
                "template_id": "web_form_fill",
                "template_name": "form fill",
                "evidence_dir": str(evidence_dir),
                "evidence_files": {
                    "console_errors": str(evidence_dir / "console_errors.json"),
                    "network_summary": str(evidence_dir / "network_summary.json"),
                    "trace": str(evidence_dir / "trace.zip"),
                },
                "runtime_risk": {"level": "normal", "types": [], "message": ""},
                "timeline": [{"step_index": 1, "action": "click", "status": "failed"}],
            }
            package = build_failure_package(
                result,
                row={"商品ID": "P001", "app_secret": "should-not-leak"},
                template={"template_id": "web_form_fill", "name": "form fill"},
                steps=[{"id": "save", "type": "click", "target": "button.old"}],
                datasource_config={"app_token": "base_xxx", "status_field": "状态"},
            )

            serialized = json.dumps(package, ensure_ascii=False)
            self.assertEqual(package["handoff_target"], "self_healing_center")
            self.assertEqual(package["failure"]["reason"], "selector timeout")
            self.assertIn("console_errors", package["evidence"]["inline_summary"])
            self.assertIn("network_summary", package["evidence"]["inline_summary"])
            self.assertIn("trace", package["evidence"]["files"])
            self.assertNotIn("should-not-leak", serialized)
            self.assertNotIn("base_xxx", serialized)
            self.assertIn("update_selector", package["repair_contract"]["allowed_operations"])

    def test_apply_repair_proposal_updates_selectors_waits_and_verify_rules(self) -> None:
        steps = [
            {
                "id": "save",
                "type": "click",
                "target": "button.old",
                "wait_before": {"type": "element_visible", "timeout_ms": 5000},
            },
            {"id": "price", "type": "input", "target": "input.price", "value": "{{row.价格}}"},
        ]
        proposal = {
            "patches": [
                {"step_id": "save", "operation": "update_selector", "target": "[data-testid='save']"},
                {"step_id": "save", "operation": "update_wait", "wait_before": {"type": "element_clickable", "timeout_ms": 20000}},
                {"step_id": "price", "operation": "update_verify", "verify_after": {"type": "field_value_equals", "target": "input.price", "value": "{{row.价格}}"}},
            ]
        }

        patched = apply_repair_proposal(steps, proposal)

        self.assertEqual(patched[0]["target"], "[data-testid='save']")
        self.assertEqual(patched[0]["wait_before"]["timeout_ms"], 20000)
        self.assertEqual(patched[1]["verify_after"]["target"], "input.price")
        self.assertEqual(steps[0]["target"], "button.old")

    def test_apply_repair_proposal_rejects_unsupported_operations(self) -> None:
        steps = [{"id": "save", "type": "click", "target": "button.old"}]
        proposal = {"patches": [{"step_id": "save", "operation": "unsupported_challenge_operation", "target": "x"}]}

        with self.assertRaises(ValueError):
            apply_repair_proposal(steps, proposal)

    def test_real_runner_validation_failure_includes_self_healing_handoff_package(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = PlaywrightTemplateRunner().run_real_row(
                "web_form_fill",
                {"商品ID": "P001"},
                key_field="商品ID",
                evidence_root=tmp,
            )

        self.assertFalse(result["ok"])
        self.assertIn("failure_package", result)
        self.assertEqual(result["failure_package"]["handoff_target"], "self_healing_center")
        self.assertEqual(result["failure_package"]["template"]["template_id"], "web_form_fill")

    def test_playwright_template_runner_applies_repair_proposal_to_steps(self) -> None:
        runner = PlaywrightTemplateRunner()
        steps = [{"id": "save", "type": "click", "target": "button.old"}]
        patched = runner.apply_repair_proposal(
            steps,
            {"patches": [{"step_id": "save", "operation": "update_selector", "target": "button.new"}]},
        )

        self.assertEqual(patched[0]["target"], "button.new")
        self.assertEqual(steps[0]["target"], "button.old")


if __name__ == "__main__":
    unittest.main()
