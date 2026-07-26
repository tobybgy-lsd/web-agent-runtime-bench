from __future__ import annotations

import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

from failure_doctor.rpa_web.datasource import load_table_file
from failure_doctor.rpa_web.business_runner import PlaywrightTemplateRunner, RecordedDraftRunner
from failure_doctor.rpa_web.runner import batch_dry_run, dry_run_task
from failure_doctor.rpa_web.templates import list_web_templates
from failure_doctor.rpa_web.variables import resolve_variables, suggest_variable_bindings


ROOT = Path(__file__).resolve().parents[1]


def _sample_table() -> tuple[list[str], list[list[str]]]:
    headers = ["商品ID", "标题", "SKU", "价格", "库存", "图片路径", "正文", "状态", "编辑页URL"]
    rows = [
        ["P001", "夏季新款T恤", "SKU001", "19.90", "120", "P001.png", "清凉透气", "待发布", "/products/P001"],
        ["P002", "通勤帆布包", "SKU002", "59.00", "80", "P002.png", "轻便耐用", "待发布", "/products/P002"],
        ["P003", "错误价格样例", "SKU003", "abc", "20", "P003.png", "价格校验", "待发布", "/products/P003"],
    ]
    return headers, rows


def _write_csv_sample(root: Path) -> Path:
    headers, rows = _sample_table()
    csv_path = root / "products.csv"
    csv_path.write_text(
        "\n".join(",".join(row) for row in [headers, *rows]),
        encoding="utf-8-sig",
    )
    return csv_path


def _write_xlsx_sample(root: Path) -> Path:
    import openpyxl

    headers, rows = _sample_table()
    xlsx_path = root / "products.xlsx"
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.append(headers)
    for row in rows:
        sheet.append(row)
    workbook.save(xlsx_path)
    workbook.close()
    return xlsx_path


class WebRpaCoreTests(unittest.TestCase):
    def test_required_playwright_business_templates_exist(self) -> None:
        ids = {item["template_id"] for item in list_web_templates()}
        self.assertTrue({
            "web_product_price_update",
            "web_sku_update",
            "web_inventory_update",
            "web_image_upload",
            "web_save_draft",
            "web_form_fill",
            "web_table_export",
        }.issubset(ids))

    def test_business_templates_declare_wait_and_verify_contracts(self) -> None:
        runner = PlaywrightTemplateRunner()
        for item in runner.list_templates():
            template = runner.compile_template(item["template_id"])
            steps = template["steps"]
            if item["template_id"] == "recorded_flow":
                self.assertEqual(steps, [])
                continue
            self.assertTrue(steps, item["template_id"])
            self.assertTrue(
                any(step.get("wait_before") for step in steps),
                f"{item['template_id']} should declare explicit wait_before",
            )
            self.assertTrue(
                any(step.get("verify_after") or step.get("type") == "verify" for step in steps),
                f"{item['template_id']} should declare verify_after or verify step",
            )

    def test_upload_template_does_not_verify_browser_fakepath_against_local_path(self) -> None:
        template = PlaywrightTemplateRunner().compile_template("web_image_upload")
        upload_step = next(step for step in template["steps"] if step["id"] == "upload_image")

        self.assertEqual(upload_step["verify_after"]["type"], "visible")
        self.assertNotIn("value", upload_step["verify_after"])

    def test_templates_use_readable_data_source_fields(self) -> None:
        template = PlaywrightTemplateRunner().compile_template("web_product_price_update")
        serialized = str(template)
        self.assertIn("商品ID", template["required_fields"])
        self.assertIn("价格", template["required_fields"])
        self.assertIn("{{row.编辑页URL}}", serialized)
        self.assertIn("{{row.标题}}", serialized)
        self.assertIn("{{row.价格}}", serialized)
        for broken in ["鍟", "缂", "礥", "浠锋牸", "鏍囬"]:
            self.assertNotIn(broken, serialized)

    def test_resolve_row_variables(self) -> None:
        row = {"标题": "夏季新款T恤", "价格": "19.90"}
        value = resolve_variables("{{row.标题}} - {{row.价格}}", row=row)
        self.assertEqual(value, "夏季新款T恤 - 19.90")

    def test_suggest_variable_bindings_from_sample_row(self) -> None:
        steps = [
            {"id": "s1", "type": "input", "target": "input.title", "value": "夏季新款T恤"},
            {"id": "s2", "type": "upload", "target": "button.upload", "value": "D:\\covers\\P001.jpg"},
        ]
        row = {"标题": "夏季新款T恤", "图片路径": "D:\\covers\\P001.jpg"}
        suggestions = suggest_variable_bindings(steps, row)
        self.assertEqual([item["to"] for item in suggestions], ["{{row.标题}}", "{{row.图片路径}}"])

    @unittest.skipUnless(find_spec("openpyxl"), "openpyxl is an optional web-rpa dependency")
    def test_load_csv_and_xlsx_sample(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = _write_csv_sample(Path(tmp))
            xlsx_path = _write_xlsx_sample(Path(tmp))
            csv_data = load_table_file(csv_path)
            xlsx_data = load_table_file(xlsx_path)
            self.assertIn("商品ID", csv_data["fields"])
            self.assertIn("标题", xlsx_data["fields"])
            self.assertEqual(csv_data["row_count"], 3)
            self.assertEqual(xlsx_data["row_count"], 3)

    def test_dry_run_creates_evidence_and_blocks_final_submit(self) -> None:
        row = {
            "商品ID": "P001",
            "标题": "夏季新款T恤",
            "SKU": "SKU001",
            "价格": "19.90",
            "库存": "120",
            "图片路径": "D:\\covers\\P001.jpg",
        }
        steps = [
            {"id": "s1", "type": "input", "target": "input[name='title']", "value": "{{row.标题}}"},
            {"id": "s2", "type": "click", "target": "button.final-submit", "note": "发布商品"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            result = dry_run_task(row, steps, source="excel", key_field="商品ID", evidence_root=tmp)
            self.assertEqual(result["status"], "WARN")
            self.assertIn("business mutation blocked", result["reason"])
            self.assertTrue((Path(result["evidence_dir"]) / "task_manifest.json").exists())
            self.assertTrue((Path(result["evidence_dir"]) / "step_timeline.jsonl").exists())

    def test_batch_dry_run_flags_invalid_price(self) -> None:
        steps = [{"id": "s1", "type": "input", "target": "input[name='price']", "value": "{{row.价格}}"}]
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = _write_csv_sample(Path(tmp))
            data = load_table_file(csv_path)
            result = batch_dry_run(data["rows"], steps, source="excel", key_field="商品ID", evidence_root=tmp)
            statuses = [item["status"] for item in result["results"]]
            self.assertEqual(statuses[:2], ["PASS", "PASS"])
            self.assertEqual(statuses[2], "FAIL")

    def test_playwright_template_runner_is_production_path(self) -> None:
        runner = PlaywrightTemplateRunner()
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = _write_csv_sample(Path(tmp))
            data = load_table_file(csv_path)
            result = runner.dry_run_row(
                "web_product_price_update",
                data["rows"][0],
                key_field="商品ID",
                evidence_root=tmp,
            )
            self.assertEqual(result["runner"], "playwright_template")
            self.assertTrue(result["production_recommended"])
            self.assertIn(result["status"], {"PASS", "WARN"})

    def test_recorded_draft_runner_is_not_production_path(self) -> None:
        runner = RecordedDraftRunner()
        steps = [{"id": "s1", "type": "click", "target": "button.submit", "note": "草稿点击"}]
        with tempfile.TemporaryDirectory() as tmp:
            result = runner.dry_run(
                {"商品ID": "P001", "标题": "夏季新款T恤", "SKU": "SKU001", "价格": "19.90"},
                steps,
                key_field="商品ID",
                evidence_root=tmp,
            )
            self.assertEqual(result["runner"], "recorded_draft")
            self.assertFalse(result["production_recommended"])


if __name__ == "__main__":
    unittest.main()
