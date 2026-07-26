from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from failure_doctor.rpa_web.business_runner import PlaywrightTemplateRunner
from failure_doctor.rpa_web.runner import dry_run_task, normalize_console_step
from failure_doctor.rpa_web.validation import validate_row


def playwright_available() -> bool:
    try:
        from playwright.sync_api import sync_playwright  # noqa: F401
    except Exception:
        return False
    return True


class WebRpaP0ConvergenceTests(unittest.TestCase):
    def test_validation_uses_template_required_fields_not_global_title_sku(self) -> None:
        runner = PlaywrightTemplateRunner()
        export_template = runner.compile_template("web_table_export")
        export_row = {field: "http://127.0.0.1/mock-table" for field in export_template["required_fields"]}
        self.assertEqual(validate_row(export_row, template=export_template), [])

        recorded_template = {"name": "recorded flow", "required_fields": []}
        self.assertEqual(validate_row({}, template=recorded_template), [])

        price_template = runner.compile_template("web_product_price_update")
        price_row = {price_template["required_fields"][0]: "P001"}
        errors = validate_row(price_row, template=price_template)
        self.assertTrue(errors)
        self.assertTrue(any(price_template["required_fields"][1] in error for error in errors))

    def test_dry_run_template_does_not_require_unrelated_fields(self) -> None:
        runner = PlaywrightTemplateRunner()
        template = runner.compile_template("web_table_export")
        field = template["required_fields"][0]
        row = {field: "http://127.0.0.1/mock-table"}
        steps = [{"id": "open_table", "type": "open", "target": "{{row.%s}}" % field}]
        with tempfile.TemporaryDirectory() as tmp:
            result = dry_run_task(row, steps, source="template:web_table_export", evidence_root=tmp, template=template)
            self.assertEqual(result["status"], "PASS", result.get("reason"))

    def test_normalize_preserves_structured_locator_strategy(self) -> None:
        step = {
            "id": "save",
            "type": "click",
            "target": {"locator_strategy": "text_exact", "locator_value": "Save Draft"},
        }
        normalized = normalize_console_step(step)
        self.assertEqual(normalized["target"]["locator_strategy"], "text_exact")
        self.assertEqual(normalized["target"]["locator_value"], "Save Draft")


@unittest.skipUnless(playwright_available(), "Playwright browser runtime is unavailable")
class WebRpaP0RealRunnerTests(unittest.TestCase):
    def test_real_runner_click_respects_text_exact_locator_strategy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            page_path = Path(tmp) / "text_strategy.html"
            page_path.write_text(
                """
<!doctype html>
<html>
<body>
  <button id="save" onclick="document.querySelector('.save-result').textContent='Draft saved'">Save Draft</button>
  <div class="save-result"></div>
</body>
</html>
""",
                encoding="utf-8",
            )
            template = PlaywrightTemplateRunner().compile_template("web_form_fill")
            row = {field: "Demo" for field in template["required_fields"]}
            row.update({"id": "P001", "title": "Demo", "url": page_path.resolve().as_uri()})
            steps = [
                {"id": "open", "type": "open", "target": "{{row.url}}"},
                {
                    "id": "save",
                    "type": "click",
                    "target": {"locator_strategy": "text_exact", "locator_value": "Save Draft"},
                    "verify_after": {"locator_strategy": "css", "target": ".save-result", "value": "Draft saved"},
                },
            ]
            result = PlaywrightTemplateRunner().run_real_row(
                "web_form_fill",
                row,
                steps_override=steps,
                key_field="id",
                evidence_root=Path(tmp) / "evidence",
                headless=True,
                allow_business_mutation=True,
            )
            self.assertTrue(result["ok"], result.get("reason"))


if __name__ == "__main__":
    unittest.main()
