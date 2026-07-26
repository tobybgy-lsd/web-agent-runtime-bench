from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from failure_doctor.console.server import create_console_app
from failure_doctor.rpa_web.task_templates import get_task_template, list_task_templates


class WebRpaTaskTemplateTests(unittest.TestCase):
    def test_business_task_templates_cover_first_platform_use_cases(self) -> None:
        templates = list_task_templates()
        ids = {item["task_template_id"] for item in templates}
        self.assertTrue({"product_price_update", "image_upload", "status_writeback"}.issubset(ids))

        for item in templates:
            self.assertIn("template_id", item)
            self.assertNotIn("mock_url", item)
            self.assertNotIn("demo_plan", item)
            self.assertTrue(item["requires_data_source"])
            self.assertEqual(item["safety"]["allow_business_mutation"], False)
            self.assertEqual(item["safety"]["allow_final_submit"], False)
            self.assertTrue(item["evidence_contract"]["screenshot"])
            self.assertTrue(item["evidence_contract"]["video"])
            self.assertTrue(item["evidence_contract"]["writeback"])

    def test_task_template_requires_a_real_bound_datasource(self) -> None:
        template = get_task_template("product_price_update")

        self.assertEqual(template["template_id"], "web_product_price_update")
        self.assertEqual(template["datasource"]["source_type"], "table_file")
        self.assertEqual(template["datasource"]["path"], "")
        self.assertTrue(template["requires_data_source"])

    def test_console_exposes_task_template_api(self) -> None:
        with TemporaryDirectory() as tmp:
            app = create_console_app(workspace=Path(tmp) / "console", host="127.0.0.1", port=8765)

            headers = {"X-Console-Token": app.token}
            status, _headers, body = app.handle("GET", "/api/web-rpa/task-templates", headers, b"")
            self.assertEqual(status, 200)
            payload = json.loads(body.decode("utf-8"))
            self.assertEqual(payload["status"], "ok")
            self.assertGreaterEqual(len(payload["templates"]), 3)

            status, _headers, body = app.handle("GET", "/api/web-rpa/task-template/product_price_update", headers, b"")
            self.assertEqual(status, 200)
            detail = json.loads(body.decode("utf-8"))
            self.assertEqual(detail["template"]["task_template_id"], "product_price_update")


if __name__ == "__main__":
    unittest.main()
