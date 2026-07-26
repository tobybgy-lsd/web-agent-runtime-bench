from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from ..datasource import DataSourceConfig, create_data_source_adapter, result_to_writeback_fields
from ..datasource.base import DataSourceRecord


RunnerFn = Callable[[dict[str, Any]], dict[str, Any]]


class WebRpaTaskQueue:
    """Small production queue: datasource pending rows -> runner -> writeback."""

    def __init__(
        self,
        datasource_config: DataSourceConfig | dict,
        *,
        checkpoint_path: str | Path | None = None,
    ):
        self.config = datasource_config if isinstance(datasource_config, DataSourceConfig) else DataSourceConfig.from_dict(datasource_config)
        self.adapter = create_data_source_adapter(self.config)
        self.checkpoint_path = Path(checkpoint_path).expanduser().resolve() if checkpoint_path else None
        self.events: list[dict[str, Any]] = []

    def _event(self, event: str, **payload: Any) -> None:
        self.events.append({"time": datetime.now().isoformat(timespec="seconds"), "event": event, **payload})
        if self.checkpoint_path:
            self.checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
            self.checkpoint_path.write_text(json.dumps({"events": self.events}, ensure_ascii=False, indent=2), encoding="utf-8")

    def fetch_pending(self, limit: int | None = None) -> list[DataSourceRecord]:
        records = self.adapter.fetch_pending(limit=limit)  # type: ignore[attr-defined]
        self._event("fetch_pending", count=len(records), source=self.config.safe_dict())
        return records

    def run(self, runner: RunnerFn, *, limit: int | None = None) -> dict[str, Any]:
        records = self.fetch_pending(limit=limit)
        results: list[dict[str, Any]] = []
        for record in records:
            row = record.to_row()
            self.adapter.writeback(record.record_id, {self.config.status_field: self.config.running_value})  # type: ignore[attr-defined]
            self._event("task_started", record_id=record.record_id)
            try:
                result = runner(row)
            except Exception as exc:  # noqa: BLE001 - captured into queue result
                result = {
                    "ok": False,
                    "status": "FAIL",
                    "task_status": "failure",
                    "reason": str(exc),
                    "task": {"task_id": record.record_id, "row": row},
                }
            writeback = result_to_writeback_fields(result, self.config)
            self.adapter.writeback(record.record_id, writeback)  # type: ignore[attr-defined]
            self._event("task_finished", record_id=record.record_id, ok=bool(result.get("ok")), writeback=writeback)
            results.append(result)
        result_table = ""
        export_writeback_results = getattr(self.adapter, "export_writeback_results", None)
        if callable(export_writeback_results) and self.checkpoint_path:
            result_table = str(export_writeback_results(self.checkpoint_path.parent))
        return {
            "status": "ok",
            "source_type": self.config.source_type,
            "total": len(results),
            "success": sum(1 for item in results if item.get("ok")),
            "manual_review": sum(1 for item in results if item.get("task_status") == "manual_review"),
            "failure": sum(1 for item in results if not item.get("ok") and item.get("task_status") != "manual_review"),
            "results": results,
            "checkpoint": str(self.checkpoint_path) if self.checkpoint_path else "",
            "result_table": result_table,
        }
