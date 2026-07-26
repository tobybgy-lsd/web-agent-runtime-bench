from __future__ import annotations

import unittest

from failure_doctor.rpa_web.optimizer import (
    RuntimeRisk,
    WebRunOptimizer,
    classify_runtime_risk,
)
from failure_doctor.rpa_web.datasource import DataSourceConfig, result_to_writeback_fields


class WebRpaOptimizerTests(unittest.TestCase):
    def test_optimizer_enriches_steps_without_mutating_input(self) -> None:
        original_steps = [
            {"id": "open", "type": "open", "target": "{{row.edit_url}}"},
            {"id": "price", "type": "input", "target": "input[name='price']", "value": "{{row.price}}"},
            {"id": "save", "type": "click", "target": "[data-testid='save-draft']", "note": "save draft"},
        ]

        optimized = WebRunOptimizer().optimize_steps(original_steps)

        self.assertNotIn("wait_before", original_steps[0])
        self.assertEqual(optimized[0]["wait_before"]["type"], "dom_ready")
        self.assertEqual(optimized[1]["verify_after"]["target"], "input[name='price']")
        self.assertEqual(optimized[1]["verify_after"]["value"], "{{row.price}}")
        self.assertGreaterEqual(optimized[1]["retry"]["max_attempts"], 2)
        self.assertTrue(optimized[1]["on_fail"]["screenshot"])
        self.assertIn("pace_after_ms", optimized[2])

    def test_runtime_risk_classifier_routes_challenge_to_manual_review(self) -> None:
        risk = classify_runtime_risk(
            url="https://shop.example.test/verify",
            html="<html><body><div class='modal'>Please complete captcha verification</div></body></html>",
            network_summary=[{"url": "/api/products", "status": 429}],
            console_errors=[],
        )

        self.assertEqual(risk.level, "manual_review")
        self.assertIn("challenge_or_captcha", risk.types)
        self.assertIn("popup_overlay", risk.types)
        self.assertIn("rate_limited", risk.types)
        self.assertTrue(risk.should_stop)

    def test_writeback_includes_runtime_risk_summary(self) -> None:
        config = DataSourceConfig(
            status_field="status",
            failure_reason_field="reason",
            evidence_dir_field="evidence",
            screenshot_path_field="screenshot",
            log_path_field="log",
            executed_at_field="executed_at",
            manual_review_value="review",
        )
        result = {
            "ok": False,
            "task_status": "manual_review",
            "reason": "runtime risk",
            "runtime_risk": RuntimeRisk(
                level="manual_review",
                types=["login_required"],
                should_stop=True,
                message="Login required",
            ).to_dict(),
        }

        fields = result_to_writeback_fields(result, config)

        self.assertEqual(fields["status"], "review")
        self.assertIn("Login required", fields["reason"])


if __name__ == "__main__":
    unittest.main()
