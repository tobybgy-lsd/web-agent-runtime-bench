from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .base import DataSourceConfig, DataSourceRecord, coerce_status, resolve_source_path
from .status_writer import bump_retry_count


class JsonlDataSourceAdapter:
    def __init__(self, config: DataSourceConfig):
        self.config = config
        self.path = resolve_source_path(config.path)

    def _load_rows(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        rows: list[dict[str, Any]] = []
        for line in self.path.read_text(encoding="utf-8-sig").splitlines():
            if line.strip():
                rows.append(json.loads(line))
        return rows

    def _write_rows(self, rows: list[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        text = "\n".join(json.dumps(row, ensure_ascii=False) for row in rows)
        self.path.write_text(text + ("\n" if text else ""), encoding="utf-8")

    def test_connection(self) -> dict[str, Any]:
        rows = self._load_rows()
        return {"ok": True, "type": "jsonl", "path": str(self.path), "row_count": len(rows)}

    def preview_fields(self) -> list[str]:
        rows = self._load_rows()
        fields: list[str] = []
        for row in rows[:20]:
            for key in row:
                if key not in fields:
                    fields.append(key)
        return fields

    def fetch_pending(self, limit: int | None = None) -> list[DataSourceRecord]:
        records: list[DataSourceRecord] = []
        for idx, row in enumerate(self._load_rows(), 1):
            status = coerce_status(row.get(self.config.status_field))
            retry_count = int(float(row.get(self.config.retry_count_field) or 0))
            if status and status != self.config.pending_value:
                continue
            if retry_count > self.config.max_retries:
                continue
            record_id = str(row.get("record_id") or row.get(self.config.unique_key_field) or f"jsonl_row_{idx:03d}")
            records.append(DataSourceRecord(record_id=record_id, fields=dict(row)))
            if limit and len(records) >= limit:
                break
        return records

    def writeback(self, record_id: str, fields: dict[str, Any]) -> None:
        rows = self._load_rows()
        for row in rows:
            current_id = str(row.get("record_id") or row.get(self.config.unique_key_field) or "")
            if current_id == str(record_id):
                row.update(fields)
                if fields.get(self.config.status_field) in {self.config.failure_value, self.config.manual_review_value}:
                    row[self.config.retry_count_field] = bump_retry_count(row, self.config)
                break
        self._write_rows(rows)
