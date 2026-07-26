from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from .base import DataSourceConfig, DataSourceRecord, coerce_status, resolve_source_path
from .status_writer import bump_retry_count


class SqliteDataSourceAdapter:
    def __init__(self, config: DataSourceConfig):
        self.config = config
        self.path = resolve_source_path(config.path)
        self.table = str(config.extra.get("table") or config.extra.get("table_name") or "tasks")

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def test_connection(self) -> dict[str, Any]:
        with closing(self._connect()) as conn:
            count = conn.execute(f'SELECT COUNT(*) AS c FROM "{self.table}"').fetchone()["c"]
        return {"ok": True, "type": "sqlite", "path": str(self.path), "table": self.table, "row_count": count}

    def preview_fields(self) -> list[str]:
        with closing(self._connect()) as conn:
            rows = conn.execute(f'PRAGMA table_info("{self.table}")').fetchall()
        return [str(row["name"]) for row in rows]

    def fetch_pending(self, limit: int | None = None) -> list[DataSourceRecord]:
        fields = self.preview_fields()
        if self.config.status_field in fields:
            query = f'SELECT * FROM "{self.table}" WHERE COALESCE("{self.config.status_field}", "") IN ("", ?) '
            params: list[Any] = [self.config.pending_value]
        else:
            query = f'SELECT * FROM "{self.table}" '
            params = []
        if limit:
            query += " LIMIT ?"
            params.append(limit)
        records: list[DataSourceRecord] = []
        with closing(self._connect()) as conn:
            for row_obj in conn.execute(query, params).fetchall():
                row = dict(row_obj)
                retry_count = int(float(row.get(self.config.retry_count_field) or 0))
                if retry_count > self.config.max_retries:
                    continue
                record_id = str(row.get("record_id") or row.get(self.config.unique_key_field) or row.get("id") or "")
                if not record_id:
                    record_id = f"sqlite_row_{len(records) + 1:03d}"
                status = coerce_status(row.get(self.config.status_field))
                if status and status != self.config.pending_value:
                    continue
                records.append(DataSourceRecord(record_id=record_id, fields=row))
        return records

    def writeback(self, record_id: str, fields: dict[str, Any]) -> None:
        existing_fields = set(self.preview_fields())
        writable = {k: v for k, v in fields.items() if k in existing_fields}
        if not writable:
            return
        if self.config.retry_count_field in existing_fields and fields.get(self.config.status_field) in {self.config.failure_value, self.config.manual_review_value}:
            rows = self.fetch_pending(limit=None)
            current = next((r.fields for r in rows if r.record_id == str(record_id)), {})
            writable[self.config.retry_count_field] = bump_retry_count(current, self.config)
        set_clause = ", ".join(f'"{key}" = ?' for key in writable)
        values = list(writable.values())
        key_field = self.config.unique_key_field if self.config.unique_key_field in existing_fields else "record_id"
        with closing(self._connect()) as conn:
            conn.execute(f'UPDATE "{self.table}" SET {set_clause} WHERE "{key_field}" = ?', [*values, record_id])
            conn.commit()
