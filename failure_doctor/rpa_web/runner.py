from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from .evidence import create_evidence_dir, write_evidence
from .models import Task
from .safety import guard_steps
from .validation import validate_row
from .variables import resolve_variables


def normalize_console_step(step: dict[str, Any]) -> dict[str, Any]:
    action = str(step.get("action") or step.get("type") or "click")
    if action == "open":
        action = "navigate"
    elif action == "input":
        action = "fill"
    elif action == "upload":
        action = "upload_file"
    raw_target = step.get("target")
    if isinstance(raw_target, dict):
        target_value = str(
            raw_target.get("locator_value")
            or raw_target.get("value")
            or raw_target.get("selector")
            or raw_target.get("target")
            or ""
        )
        locator_strategy = str(raw_target.get("locator_strategy") or step.get("locator_strategy") or "css")
        locator_quality = str(raw_target.get("locator_quality") or "")
        fallback_locators = raw_target.get("fallback_locators") if isinstance(raw_target.get("fallback_locators"), list) else []
    else:
        target_value = str(raw_target or "")
        locator_strategy = str(step.get("locator_strategy") or "css")
        locator_quality = ""
        fallback_locators = []
    if target_value.startswith("//"):
        locator_strategy = "xpath"
    if not locator_quality:
        locator_quality = "fragile" if locator_strategy == "xpath" else "medium"
    return {
        "step_id": str(step.get("step_id") or step.get("id") or ""),
        "name": str(step.get("name") or step.get("note") or action),
        "action": action,
        "target": {
            "locator_strategy": locator_strategy,
            "locator_value": target_value,
            "locator_quality": locator_quality,
            "fallback_locators": fallback_locators,
        },
        "value": str(step.get("value") if step.get("value") is not None else step.get("val") or ""),
        "wait_before": step.get("wait_before") or {"type": "element_visible", "timeout_ms": 15000, "poll_interval_ms": 500},
        "verify_after": step.get("verify_after") or {},
        "retry": step.get("retry") or {"max_attempts": 1, "interval_ms": 500},
        "on_fail": step.get("on_fail") or {"screenshot": True, "save_dom": True, "save_trace": True, "write_back_status": "manual_review", "stop_flow": False},
        "risk": step.get("risk") or {},
        "data_field": step.get("dataField") or step.get("data_field") or "",
    }


def dry_run_task(
    row: dict[str, Any],
    steps: list[dict[str, Any]],
    *,
    source: str = "excel",
    key_field: str = "",
    evidence_root: str | Path | None = None,
    allow_business_mutation: bool = False,
    template: dict[str, Any] | None = None,
) -> dict[str, Any]:
    normalized_steps = [normalize_console_step(step) for step in steps]
    task = Task.from_row(row, source=source, key_field=key_field)
    task.start()
    timeline: list[dict[str, Any]] = []
    errors = validate_row(row, template=template)
    if errors:
        task.finish("manual_review", "; ".join(errors))
        evidence_dir = create_evidence_dir(evidence_root or Path.cwd() / "reports" / "web_rpa", task.task_id)
        write_evidence(evidence_dir, manifest={**task.to_dict(), "reason": task.last_error}, timeline=timeline, diagnosis={"type": "web_data_source_row_invalid", "errors": errors})
        return {"ok": False, "status": "FAIL", "task_status": task.status, "key": task.task_id, "reason": task.last_error, "task": task.to_dict(), "evidence_dir": str(evidence_dir), "timeline": timeline}
    guard = guard_steps(normalized_steps, allow_business_mutation=allow_business_mutation, allow_final_submit=False)
    blocked_indices = {item["step_index"] for item in guard["blocked"]}
    for idx, step in enumerate(normalized_steps):
        started = datetime.now().isoformat(timespec="seconds")
        try:
            resolved_value = resolve_variables(step.get("value", ""), row=row, task=task.to_dict())
            status = "blocked" if idx in blocked_indices else "dry_run_ok"
            reason = "business mutation blocked by default" if idx in blocked_indices else ""
            if status == "blocked":
                errors.append(f"Step {idx + 1}: {reason}")
            timeline.append({
                "step_index": idx + 1,
                "step_id": step.get("step_id") or f"step_{idx + 1}",
                "action": step["action"],
                "locator": step["target"],
                "resolved_value": resolved_value,
                "status": status,
                "reason": reason,
                "started_at": started,
                "finished_at": datetime.now().isoformat(timespec="seconds"),
            })
        except Exception as exc:  # noqa: BLE001 - captured into evidence
            errors.append(f"Step {idx + 1}: {exc}")
            timeline.append({
                "step_index": idx + 1,
                "step_id": step.get("step_id") or f"step_{idx + 1}",
                "action": step["action"],
                "status": "failed",
                "reason": str(exc),
                "started_at": started,
                "finished_at": datetime.now().isoformat(timespec="seconds"),
            })
            break
    ok = not errors
    task.finish("success" if ok else "manual_review", "" if ok else "; ".join(errors))
    evidence_dir = create_evidence_dir(evidence_root or Path.cwd() / "reports" / "web_rpa", task.task_id)
    diagnosis_type = "" if ok else ("web_mutation_guard_blocked" if blocked_indices else "web_variable_resolution_failed")
    write_evidence(evidence_dir, manifest={**task.to_dict(), "reason": task.last_error}, timeline=timeline, diagnosis={"type": diagnosis_type, "errors": errors})
    result_status = "PASS" if ok else ("WARN" if blocked_indices else "FAIL")
    return {"ok": ok, "status": result_status, "task_status": task.status, "key": task.task_id, "reason": task.last_error, "task": task.to_dict(), "evidence_dir": str(evidence_dir), "timeline": timeline}


def batch_dry_run(
    rows: list[dict[str, Any]],
    steps: list[dict[str, Any]],
    *,
    source: str = "excel",
    key_field: str = "",
    evidence_root: str | Path | None = None,
    template: dict[str, Any] | None = None,
) -> dict[str, Any]:
    results = [
        dry_run_task(row, steps, source=source, key_field=key_field, evidence_root=evidence_root, template=template)
        for row in rows
    ]
    return {
        "status": "ok",
        "total": len(results),
        "success": sum(1 for item in results if item["ok"]),
        "manual_review": sum(1 for item in results if item.get("task_status") == "manual_review"),
        "results": results,
    }
