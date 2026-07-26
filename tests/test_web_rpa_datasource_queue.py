from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from failure_doctor.rpa_web.business_runner import PlaywrightTemplateRunner
from failure_doctor.rpa_web.datasource import (
    DataSourceConfig,
    FeishuBitableAdapter,
    JsonlDataSourceAdapter,
    SqliteDataSourceAdapter,
    create_data_source_adapter,
    load_table_file,
    suggest_field_mapping,
)
from failure_doctor.rpa_web.tasks import WebRpaTaskQueue


class WebRpaDatasourceQueueTests(unittest.TestCase):
    def test_field_mapping_recommends_common_product_fields(self) -> None:
        mapping = suggest_field_mapping(["商品ID", "标题", "价格", "库存", "图片路径", "编辑页URL", "状态"])
        self.assertEqual(mapping["product_id"], "商品ID")
        self.assertEqual(mapping["title"], "标题")
        self.assertEqual(mapping["price"], "价格")
        self.assertEqual(mapping["inventory"], "库存")
        self.assertEqual(mapping["image_path"], "图片路径")
        self.assertEqual(mapping["edit_url"], "编辑页URL")

    def test_jsonl_adapter_fetches_pending_rows(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "tasks.jsonl"
            path.write_text(
                "\n".join([
                    json.dumps({"record_id": "r1", "商品ID": "P001", "状态": "待发布"}, ensure_ascii=False),
                    json.dumps({"record_id": "r2", "商品ID": "P002", "状态": "成功"}, ensure_ascii=False),
                ]),
                encoding="utf-8",
            )
            adapter = JsonlDataSourceAdapter(DataSourceConfig(source_type="jsonl", path=str(path)))
            pending = adapter.fetch_pending()
            self.assertEqual([item.record_id for item in pending], ["r1"])

    def test_feishu_mock_adapter_writes_back_without_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "feishu.json"
            path.write_text(
                json.dumps({"items": [{"record_id": "rec1", "fields": {"商品ID": "P001", "状态": "待发布"}}]}, ensure_ascii=False),
                encoding="utf-8",
            )
            config = DataSourceConfig(source_type="feishu", path=str(path), app_token="baseabcdefghijklmnop", table_id="tbl_mock")
            adapter = FeishuBitableAdapter(config)
            self.assertEqual(adapter.fetch_pending()[0].record_id, "rec1")
            self.assertEqual(adapter.test_connection()["app_token"], "baseab***nop")
            adapter.writeback("rec1", {"状态": "成功", "失败原因": ""})
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["items"][0]["fields"]["状态"], "成功")

    def test_feishu_real_adapter_lists_tables_and_fetches_pending_rows(self) -> None:
        test_case = self

        class FakeFeishuClient:
            def __init__(self) -> None:
                self.calls: list[tuple[str, str, object]] = []

            def post_json(self, url: str, payload: dict[str, object], headers: dict[str, str] | None = None) -> dict[str, object]:
                self.calls.append(("POST", url, payload))
                test_case.assertNotIn("app-secret", json.dumps(headers or {}))
                return {"code": 0, "tenant_access_token": "tenant-token"}

            def get_json(self, url: str, headers: dict[str, str] | None = None) -> dict[str, object]:
                self.calls.append(("GET", url, {}))
                test_case.assertNotIn("app-secret", json.dumps(headers or {}))
                if url.endswith("/tables"):
                    return {"code": 0, "data": {"items": [{"table_id": "tbl_auto", "name": "RPA queue"}]}}
                return {
                    "code": 0,
                    "data": {
                        "items": [
                            {"record_id": "rec1", "fields": {"status": "pending", "title": "A"}},
                            {"record_id": "rec2", "fields": {"status": "done", "title": "B"}},
                        ],
                        "has_more": False,
                    },
                }

            def put_json(self, url: str, payload: dict[str, object], headers: dict[str, str] | None = None) -> dict[str, object]:
                raise AssertionError("put_json should not be called")

        config = DataSourceConfig.from_dict(
            {
                "source_type": "feishu",
                "app_token": "base_real_token",
                "app_id": "cli_real",
                "app_secret": "app-secret",
                "status_field": "status",
                "pending_value": "pending",
            }
        )
        adapter = FeishuBitableAdapter(config, http_client=FakeFeishuClient())
        connection = adapter.test_connection()
        self.assertTrue(connection["ok"])
        self.assertEqual(connection["type"], "feishu_bitable_api")
        self.assertEqual(connection["table_id"], "tbl_auto")
        self.assertNotIn("app-secret", json.dumps(connection, ensure_ascii=False))
        rows = adapter.fetch_pending()
        self.assertEqual([row.record_id for row in rows], ["rec1"])
        self.assertEqual(rows[0].fields["title"], "A")

    def test_feishu_real_adapter_writeback_updates_record(self) -> None:
        class FakeFeishuClient:
            def __init__(self) -> None:
                self.updated: dict[str, object] | None = None

            def post_json(self, url: str, payload: dict[str, object], headers: dict[str, str] | None = None) -> dict[str, object]:
                return {"code": 0, "tenant_access_token": "tenant-token"}

            def get_json(self, url: str, headers: dict[str, str] | None = None) -> dict[str, object]:
                raise AssertionError("get_json should not be called")

            def put_json(self, url: str, payload: dict[str, object], headers: dict[str, str] | None = None) -> dict[str, object]:
                self.updated = {"url": url, "payload": payload, "headers": headers}
                return {"code": 0, "data": {"record": {"record_id": "rec1"}}}

        fake = FakeFeishuClient()
        config = DataSourceConfig.from_dict(
            {
                "source_type": "feishu",
                "app_token": "base_real_token",
                "table_id": "tbl_real",
                "app_id": "cli_real",
                "app_secret": "app-secret",
            }
        )
        adapter = FeishuBitableAdapter(config, http_client=fake)
        adapter.writeback("rec1", {"status": "success", "failure_reason": ""})
        self.assertIsNotNone(fake.updated)
        assert fake.updated is not None
        self.assertIn("/records/rec1", str(fake.updated["url"]))
        self.assertEqual(fake.updated["payload"], {"fields": {"status": "success", "failure_reason": ""}})
        self.assertNotIn("app-secret", json.dumps(fake.updated, ensure_ascii=False))

    def test_datasource_safe_dict_masks_secret_like_extra_fields(self) -> None:
        config = DataSourceConfig.from_dict(
            {
                "source_type": "feishu",
                "app_token": "baseabcdefghijklmnop",
                "app_secret": "secret_should_not_leak",
                "webhook_secret": "hook_should_not_leak",
            }
        )
        safe = config.safe_dict()
        self.assertEqual(safe["app_token"], "baseab***nop")
        self.assertEqual(safe["extra"]["app_secret"], "***")
        self.assertEqual(safe["extra"]["webhook_secret"], "***")

    def test_factory_creates_expected_adapters(self) -> None:
        self.assertIsInstance(create_data_source_adapter({"source_type": "feishu"}), FeishuBitableAdapter)
        self.assertIsInstance(create_data_source_adapter({"source_type": "jsonl", "path": "x.jsonl"}), JsonlDataSourceAdapter)
        self.assertIsInstance(create_data_source_adapter({"source_type": "sqlite", "path": "x.db"}), SqliteDataSourceAdapter)

    def test_sqlite_adapter_fetches_and_writes_pending_rows(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "tasks.db"
            with closing(sqlite3.connect(db_path)) as conn:
                conn.execute(
                    "CREATE TABLE tasks (record_id TEXT, 商品ID TEXT, 状态 TEXT, 失败原因 TEXT, 执行时间 TEXT, 重试次数 INTEGER)"
                )
                conn.execute(
                    "INSERT INTO tasks(record_id, 商品ID, 状态, 重试次数) VALUES (?, ?, ?, ?)",
                    ("r1", "P001", "待发布", 0),
                )
                conn.commit()
            adapter = SqliteDataSourceAdapter(DataSourceConfig(source_type="sqlite", path=str(db_path)))
            pending = adapter.fetch_pending()
            self.assertEqual(len(pending), 1)
            adapter.writeback("P001", {"状态": "成功", "失败原因": ""})
            with closing(sqlite3.connect(db_path)) as conn:
                status = conn.execute("SELECT 状态 FROM tasks WHERE 商品ID = ?", ("P001",)).fetchone()[0]
            self.assertEqual(status, "成功")

    def test_task_queue_updates_status_after_runner(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "tasks.jsonl"
            path.write_text(
                json.dumps({"record_id": "r1", "商品ID": "P001", "状态": "待发布", "重试次数": 0}, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            queue = WebRpaTaskQueue(DataSourceConfig(source_type="jsonl", path=str(path)))
            result = queue.run(lambda row: {"ok": True, "status": "PASS", "task_status": "success", "task": {"row": row}})
            self.assertEqual(result["success"], 1)
            updated = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(updated["状态"], "成功")
            self.assertIn("执行时间", updated)

    def test_table_file_queue_exports_writeback_result_table(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "tasks.csv"
            path.write_text("商品ID,状态,重试次数\nP001,待发布,0\n", encoding="utf-8-sig")
            queue = WebRpaTaskQueue(DataSourceConfig(source_type="table_file", path=str(path)), checkpoint_path=Path(temp_dir) / "queue.json")
            result = queue.run(lambda row: {"ok": True, "status": "PASS", "task_status": "success", "task": {"row": row}})
            self.assertEqual(result["success"], 1)
            self.assertTrue(result.get("result_table"))
            exported = load_table_file(result["result_table"])
            self.assertEqual(exported["rows"][0]["状态"], "成功")

    def test_business_runner_exposes_datasource_queue(self) -> None:
        self.assertTrue(hasattr(PlaywrightTemplateRunner(), "run_data_source_queue"))

    def test_datasource_queue_runs_with_feishu_mock(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "feishu.json"
            path.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "record_id": "rec1",
                                "fields": {
                                    "商品ID": "P001",
                                    "状态": "待发布",
                                    "重试次数": 0,
                                },
                            }
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            queue = WebRpaTaskQueue(DataSourceConfig(source_type="feishu", path=str(path)))
            result = queue.run(lambda row: {"ok": True, "status": "PASS", "task_status": "success", "task": {"row": row}})
            self.assertEqual(result["success"], 1)
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["items"][0]["fields"]["状态"], "成功")


if __name__ == "__main__":
    unittest.main()
