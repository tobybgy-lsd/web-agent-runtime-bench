from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from failure_doctor.rpa_web.business_runner import PlaywrightTemplateRunner
from failure_doctor.rpa_web.playwright_runner import storage_state_context_options
from failure_doctor.rpa_web.templates import get_web_template


ROOT = Path(__file__).resolve().parents[1]
MOCK_PAGE = ROOT / "failure_doctor" / "console" / "static" / "mock_product_edit.html"
COVER = ROOT / "examples" / "covers" / "P001.png"
SAMPLE_CSV = ROOT / "examples" / "web_rpa_products.csv"


def playwright_available() -> bool:
    try:
        from playwright.sync_api import sync_playwright  # noqa: F401
    except Exception:
        return False
    return MOCK_PAGE.exists()


class WebRpaStorageStateTests(unittest.TestCase):
    def test_storage_state_context_options_only_uses_existing_local_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "storage_state.json"
            self.assertEqual(storage_state_context_options(state), {})
            state.write_text('{"cookies": [], "origins": []}', encoding="utf-8")
            self.assertEqual(storage_state_context_options(state), {"storage_state": str(state.resolve())})


@unittest.skipUnless(playwright_available(), "Playwright browser runtime or mock page is unavailable")
class WebRpaRealRunnerTests(unittest.TestCase):
    def row(self, **overrides: str) -> dict[str, str]:
        data = {
            "商品ID": "P001",
            "标题": "夏季新款T恤",
            "SKU": "SKU001",
            "价格": "19.90",
            "库存": "120",
            "图片路径": str(COVER),
            "正文": "清凉透气，适合批量发布测试。",
            "状态": "待发布",
            "编辑页URL": MOCK_PAGE.as_uri(),
            "重试次数": "0",
        }
        data.update(overrides)
        return data

    def test_real_template_runner_executes_mock_product_price_update(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = PlaywrightTemplateRunner().run_real_row(
                "web_product_price_update",
                self.row(),
                key_field="商品ID",
                evidence_root=tmp,
                headless=True,
            )
            evidence_dir = Path(result["evidence_dir"])
            self.assertTrue(result["ok"], result.get("reason"))
            self.assertEqual(result["runner"], "playwright_real_template")
            self.assertTrue((evidence_dir / "screenshot.png").exists())
            self.assertTrue((evidence_dir / "dom_snapshot.html").exists())
            self.assertTrue((evidence_dir / "trace.zip").exists())
            self.assertTrue((evidence_dir / "network_summary.json").exists())
            self.assertTrue((evidence_dir / "wait_report.json").exists())

    def test_real_template_runner_blocks_bad_row_before_browser_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = PlaywrightTemplateRunner().run_real_row(
                "web_product_price_update",
                self.row(价格="abc"),
                key_field="商品ID",
                evidence_root=tmp,
                headless=True,
            )
            self.assertFalse(result["ok"])
            self.assertEqual(result["task_status"], "manual_review")
            self.assertIn("价格", result["reason"])
            self.assertTrue((Path(result["evidence_dir"]) / "diagnosis.json").exists())

    def test_real_batch_writes_result_table_without_modifying_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = PlaywrightTemplateRunner().run_real_batch(
                "web_product_price_update",
                [self.row(), self.row(商品ID="P002", 价格="59.00"), self.row(商品ID="P003", 价格="abc")],
                key_field="商品ID",
                evidence_root=Path(tmp) / "evidence",
                headless=True,
                result_source_path=SAMPLE_CSV,
                result_output_dir=Path(tmp) / "results",
            )
            self.assertEqual(result["runner"], "playwright_real_template")
            self.assertEqual(result["total"], 3)
            self.assertEqual(result["success"], 2)
            self.assertEqual(result["manual_review"], 1)
            self.assertTrue(Path(result["result_table"]).exists())

    def test_templates_keep_production_safety_defaults(self) -> None:
        for template_id in [
            "web_product_price_update",
            "web_sku_update",
            "web_inventory_update",
            "web_image_upload",
            "web_save_draft",
            "web_form_fill",
            "web_table_export",
        ]:
            template = get_web_template(template_id)
            self.assertTrue(template["dry_run_default"])
            self.assertEqual(template["business_mutation_default"], "blocked")
            self.assertEqual(template["final_submit_default"], "blocked")
            self.assertEqual(template["preferred_result"], "save_draft")
            self.assertIn("success", template["writeback"])
            self.assertTrue(template["failure_evidence"]["trace"])


if __name__ == "__main__":
    unittest.main()
