from __future__ import annotations

import copy
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from .variables import mask_sensitive


ALLOWED_REPAIR_OPERATIONS = {
    "update_selector",
    "update_wait",
    "update_verify",
    "update_mapping",
    "adjust_pacing",
    "mark_manual_review",
}

BLOCKED_REPAIR_OPERATIONS = {
    "unsupported_challenge_operation",
    "unsupported_identity_operation",
    "unsupported_rate_operation",
    "unsupported_forced_submit",
}

INLINE_EVIDENCE_LIMIT = 6000


def _mask_mapping(mapping: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(mapping, dict):
        return {}
    return {str(key): mask_sensitive(str(key), value) for key, value in mapping.items()}


def _mask_nested(value: Any, key_hint: str = "") -> Any:
    if isinstance(value, dict):
        return {str(key): _mask_nested(item, str(key)) for key, item in value.items()}
    if isinstance(value, list):
        return [_mask_nested(item, key_hint) for item in value]
    return mask_sensitive(key_hint, value)


def _read_inline_summary(path: str) -> dict[str, Any]:
    file_path = Path(path)
    summary: dict[str, Any] = {
        "path": str(file_path),
        "exists": file_path.exists(),
    }
    if not file_path.exists() or not file_path.is_file():
        return summary
    summary["size_bytes"] = file_path.stat().st_size
    if file_path.suffix.lower() not in {".json", ".jsonl", ".txt", ".md", ".html"}:
        summary["inline_skipped"] = True
        return summary
    text = file_path.read_text(encoding="utf-8", errors="replace")
    if len(text) > INLINE_EVIDENCE_LIMIT:
        text = text[:INLINE_EVIDENCE_LIMIT] + "\n...[truncated]"
    summary["preview"] = text
    return summary


def build_failure_package(
    result: dict[str, Any],
    *,
    row: dict[str, Any] | None = None,
    template: dict[str, Any] | None = None,
    steps: list[dict[str, Any]] | None = None,
    datasource_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a bounded handoff payload for the existing self-healing center."""

    evidence_files = result.get("evidence_files") if isinstance(result.get("evidence_files"), dict) else {}
    inline_summary = {
        name: _read_inline_summary(path)
        for name, path in evidence_files.items()
        if name in {"console_errors", "network_summary", "wait_report", "locator_resolution", "diagnosis", "timeline", "runtime_risk"}
    }
    return {
        "schema_version": "web_rpa_failure_handoff_v1",
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "handoff_target": "self_healing_center",
        "runner": result.get("runner") or "playwright_template",
        "template": _mask_nested({
            "template_id": result.get("template_id") or (template or {}).get("template_id"),
            "template_name": result.get("template_name") or (template or {}).get("name"),
            "required_fields": (template or {}).get("required_fields", []),
        }),
        "failure": {
            "status": result.get("status"),
            "task_status": result.get("task_status"),
            "reason": mask_sensitive("reason", result.get("reason") or ""),
            "runtime_risk": _mask_nested(result.get("runtime_risk") or {}),
        },
        "task": _mask_nested(result.get("task") or {}),
        "row_preview": _mask_mapping(row),
        "datasource": _mask_mapping(datasource_config),
        "steps": _mask_nested(steps or []),
        "timeline": _mask_nested(result.get("timeline") or []),
        "evidence": {
            "dir": result.get("evidence_dir") or "",
            "files": {str(key): str(value) for key, value in evidence_files.items()},
            "inline_summary": inline_summary,
        },
        "repair_contract": {
            "allowed_operations": sorted(ALLOWED_REPAIR_OPERATIONS),
            "blocked_operations": sorted(BLOCKED_REPAIR_OPERATIONS),
            "apply_scope": "web_playwright_template_or_recorded_draft_steps",
            "retry_policy": "single_row_first_then_batch",
        },
    }


def _step_matches(step: dict[str, Any], patch: dict[str, Any], index: int) -> bool:
    step_id = patch.get("step_id") or patch.get("id")
    if step_id and str(step.get("id") or step.get("step_id") or "") == str(step_id):
        return True
    if "step_index" in patch:
        try:
            return index == int(patch["step_index"])
        except Exception:
            return False
    return False


def apply_repair_proposal(steps: list[dict[str, Any]], proposal: dict[str, Any]) -> list[dict[str, Any]]:
    """Apply a self-healing proposal to draft/template steps without mutating the input."""

    patched_steps = copy.deepcopy(steps)
    patches = proposal.get("patches") if isinstance(proposal.get("patches"), list) else []
    for patch in patches:
        operation = str(patch.get("operation") or "").strip()
        if operation in BLOCKED_REPAIR_OPERATIONS or operation not in ALLOWED_REPAIR_OPERATIONS:
            raise ValueError(f"unsupported repair operation: {operation}")
        for index, step in enumerate(patched_steps):
            if not _step_matches(step, patch, index):
                continue
            if operation == "update_selector":
                target = patch.get("target") or patch.get("selector") or patch.get("locator")
                if target is not None:
                    step["target"] = target
                    if isinstance(step.get("target"), dict):
                        step["target"]["locator_value"] = target
            elif operation == "update_wait":
                step["wait_before"] = dict(patch.get("wait_before") or patch.get("wait") or {})
            elif operation == "update_verify":
                step["verify_after"] = dict(patch.get("verify_after") or patch.get("verify") or {})
            elif operation == "update_mapping":
                if patch.get("value") is not None:
                    step["value"] = patch["value"]
                if patch.get("data_field") is not None:
                    step["dataField"] = patch["data_field"]
            elif operation == "adjust_pacing":
                step["pace_after_ms"] = max(0, int(patch.get("pace_after_ms") or patch.get("delay_ms") or 0))
            elif operation == "mark_manual_review":
                step["manual_review_required"] = True
            step.setdefault("repair_applied", []).append(operation)
            break
    return patched_steps
