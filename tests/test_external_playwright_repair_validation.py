from __future__ import annotations

import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class ExternalPlaywrightRepairValidationTests(unittest.TestCase):
    def test_three_pinned_external_repositories_pass_full_contract(self) -> None:
        payload = json.loads(
            (ROOT / "validation" / "external_playwright_repair_validation.json").read_text(
                encoding="utf-8"
            )
        )

        self.assertEqual(payload["status"], "pass")
        self.assertEqual(payload["repository_count"], 3)
        self.assertEqual(payload["method"], "controlled_locator_drift_injection")
        self.assertFalse(payload["claims"]["organic_production_incidents"])
        self.assertFalse(payload["claims"]["external_user_adoption"])
        self.assertTrue(all(payload["acceptance_contract"].values()))

        repositories = payload["repositories"]
        self.assertEqual(len({item["repository"] for item in repositories}), 3)
        for item in repositories:
            self.assertRegex(item["commit"], r"^[0-9a-f]{40}$")
            self.assertEqual(item["diagnosis"], "website_change/selector_drift")
            self.assertGreaterEqual(item["diagnosis_confidence"], 0.9)
            self.assertEqual(item["heal_status"], "verified")
            self.assertEqual(item["rerun_exit_code"], 0)
            self.assertTrue(item["source_matches_upstream"])

    def test_public_wording_preserves_validation_scope(self) -> None:
        report = (ROOT / "docs" / "EXTERNAL_PLAYWRIGHT_REPAIR_VALIDATION.md").read_text(
            encoding="utf-8"
        )
        dashboard = (ROOT / "validation" / "dashboard.md").read_text(encoding="utf-8")

        for text in (report, dashboard):
            self.assertIn("not an organic production incident", text)
            self.assertIn("external user adoption", text)


if __name__ == "__main__":
    unittest.main()
