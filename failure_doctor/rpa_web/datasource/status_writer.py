from __future__ import annotations

from datetime import datetime
from typing import Any

from .base import DataSourceConfig


def result_to_writeback_fields(result: dict[str, Any], config: DataSourceConfig) -> dict[str, Any]:
    ok = bool(result.get("ok"))
    task_status = str(result.get("task_status") or "")
    if ok:
        status = config.success_value
    elif task_status == "manual_review":
        status = config.manual_review_value
    else:
        status = config.failure_value
    evidence_files = result.get("evidence_files") if isinstance(result.get("evidence_files"), dict) else {}
    runtime_risk = result.get("runtime_risk") if isinstance(result.get("runtime_risk"), dict) else {}
    failure_reason = "" if ok else str(result.get("reason") or result.get("status") or "")
    if not ok and runtime_risk:
        risk_message = str(runtime_risk.get("message") or "")
        risk_types = ", ".join(str(item) for item in runtime_risk.get("types") or [])
        risk_suffix = " | ".join(item for item in (risk_message, risk_types) if item)
        if risk_suffix:
            failure_reason = (failure_reason + " | " + risk_suffix).strip(" |")
    return {
        config.status_field: status,
        config.failure_reason_field: failure_reason,
        config.evidence_dir_field: str(result.get("evidence_dir") or ""),
        config.screenshot_path_field: str(evidence_files.get("screenshot") or ""),
        config.log_path_field: str(evidence_files.get("timeline") or evidence_files.get("open_this_first") or ""),
        config.executed_at_field: datetime.now().isoformat(timespec="seconds"),
    }


def bump_retry_count(row: dict[str, Any], config: DataSourceConfig) -> int:
    try:
        current = int(float(row.get(config.retry_count_field) or 0))
    except Exception:
        current = 0
    return current + 1
