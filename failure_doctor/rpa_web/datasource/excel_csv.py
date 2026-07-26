from __future__ import annotations

import csv
import io
from datetime import datetime
from pathlib import Path
from typing import Any

from .base import DataSourceConfig, DataSourceRecord, coerce_status
from .status_writer import bump_retry_count, result_to_writeback_fields


def _normalize_header(header: list[Any]) -> list[str]:
    result: list[str] = []
    for idx, value in enumerate(header):
        name = str(value or "").strip() or f"field_{idx + 1}"
        result.append(name)
    return result


def _rows_from_matrix(matrix: list[list[Any]]) -> list[dict[str, Any]]:
    if not matrix:
        return []
    header = _normalize_header(matrix[0])
    rows: list[dict[str, Any]] = []
    for row_index, values in enumerate(matrix[1:], 1):
        if not any(str(v or "").strip() for v in values):
            continue
        item = {"record_id": f"file_row_{row_index:03d}"}
        for idx, field in enumerate(header):
            item[field] = values[idx] if idx < len(values) else ""
        rows.append(item)
    return rows


def load_table_file(path: str | Path) -> dict[str, Any]:
    file_path = Path(path).expanduser().resolve()
    if not file_path.exists() or not file_path.is_file():
        raise FileNotFoundError(str(file_path))
    suffix = file_path.suffix.lower()
    if suffix in {".csv", ".tsv"}:
        text = file_path.read_text(encoding="utf-8-sig")
        dialect = csv.excel_tab if suffix == ".tsv" else csv.excel
        matrix = [row for row in csv.reader(io.StringIO(text), dialect=dialect)]
        rows = _rows_from_matrix(matrix)
    elif suffix in {".xlsx", ".xlsm"}:
        import openpyxl

        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
        try:
            ws = wb[wb.sheetnames[0]]
            matrix = [[cell for cell in row] for row in ws.iter_rows(values_only=True)]
        finally:
            wb.close()
        rows = _rows_from_matrix(matrix)
    else:
        raise ValueError(f"unsupported table file: {suffix}")
    fields = [key for key in rows[0].keys() if key != "record_id"] if rows else []
    return {"path": str(file_path), "fields": fields, "rows": rows, "row_count": len(rows)}


def rows_to_csv(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return ""
    fields: list[str] = []
    for row in rows:
        for key in row:
            if key not in fields:
                fields.append(key)
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def _result_key(result: dict[str, Any], config: DataSourceConfig | None = None) -> str:
    task = result.get("task") if isinstance(result.get("task"), dict) else {}
    row = task.get("row") if isinstance(task.get("row"), dict) else {}
    key_field = config.unique_key_field if config else "商品ID"
    return str(
        result.get("key")
        or task.get("task_id")
        or row.get(key_field)
        or row.get("商品ID")
        or row.get("product_id")
        or row.get("record_id")
        or ""
    )


def write_result_table(
    source_path: str | Path,
    results: list[dict[str, Any]],
    output_dir: str | Path,
    config: DataSourceConfig | None = None,
) -> str:
    config = config or DataSourceConfig(path=str(source_path))
    source = Path(source_path).expanduser().resolve()
    output_root = Path(output_dir).expanduser().resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    data = load_table_file(source)
    rows = [dict(row) for row in data["rows"]]
    result_by_key: dict[str, dict[str, Any]] = {}
    for result in results:
        key = _result_key(result, config)
        if key:
            result_by_key[key] = result
    for row in rows:
        key = str(row.get(config.unique_key_field) or row.get("商品ID") or row.get("product_id") or row.get("record_id") or "")
        result = result_by_key.get(key)
        if not result:
            continue
        row.update(result_to_writeback_fields(result, config))
        row["执行结果"] = result.get("status") or ""
        if row.get(config.status_field) in {config.failure_value, config.manual_review_value}:
            row[config.retry_count_field] = bump_retry_count(row, config)
        else:
            row.setdefault(config.retry_count_field, 0)
    out_path = output_root / f"{source.stem}_web_rpa_results_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    out_path.write_text(rows_to_csv(rows), encoding="utf-8-sig")
    return str(out_path)


class TableFileDataSourceAdapter:
    def __init__(self, config: DataSourceConfig):
        self.config = config
        self.path = Path(config.path).expanduser().resolve()
        self._last_writeback: dict[str, dict[str, Any]] = {}

    def test_connection(self) -> dict[str, Any]:
        data = load_table_file(self.path)
        return {"ok": True, "type": "table_file", "path": data["path"], "row_count": data["row_count"]}

    def preview_fields(self) -> list[str]:
        return list(load_table_file(self.path)["fields"])

    def fetch_pending(self, limit: int | None = None) -> list[DataSourceRecord]:
        data = load_table_file(self.path)
        records: list[DataSourceRecord] = []
        for row in data["rows"]:
            status = coerce_status(row.get(self.config.status_field))
            try:
                retry_count = int(float(row.get(self.config.retry_count_field) or 0))
            except Exception:
                retry_count = 0
            if status and status != self.config.pending_value:
                continue
            if retry_count > self.config.max_retries:
                continue
            record_id = str(row.get("record_id") or row.get(self.config.unique_key_field) or "")
            records.append(DataSourceRecord(record_id=record_id, fields=dict(row)))
            if limit and len(records) >= limit:
                break
        return records

    def writeback(self, record_id: str, fields: dict[str, Any]) -> None:
        self._last_writeback[str(record_id)] = dict(fields)

    def export_writeback_results(self, output_dir: str | Path) -> str:
        data = load_table_file(self.path)
        rows = [dict(row) for row in data["rows"]]
        for row in rows:
            record_id = str(row.get("record_id") or row.get(self.config.unique_key_field) or "")
            if record_id in self._last_writeback:
                row.update(self._last_writeback[record_id])
        output_root = Path(output_dir).expanduser().resolve()
        output_root.mkdir(parents=True, exist_ok=True)
        out_path = output_root / f"{self.path.stem}_web_rpa_writeback_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        out_path.write_text(rows_to_csv(rows), encoding="utf-8-sig")
        return str(out_path)
