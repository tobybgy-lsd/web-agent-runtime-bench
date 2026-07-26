from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import uuid4


VALID_ACTIONS = {
    "navigate",
    "click",
    "fill",
    "select",
    "upload_file",
    "scroll",
    "wait",
    "verify",
    "screenshot",
    "extract_text",
    "extract_table",
    "hotkey",
}


@dataclass
class StepTarget:
    locator_strategy: str = "css"
    locator_value: str = ""
    locator_quality: str = "medium"
    fallback_locators: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class Step:
    step_id: str = field(default_factory=lambda: f"step_{uuid4().hex[:8]}")
    name: str = ""
    action: str = "click"
    target: StepTarget = field(default_factory=StepTarget)
    value: str = ""
    wait_before: dict[str, Any] = field(default_factory=lambda: {
        "type": "element_visible",
        "timeout_ms": 15000,
        "poll_interval_ms": 500,
    })
    verify_after: dict[str, Any] = field(default_factory=dict)
    retry: dict[str, Any] = field(default_factory=lambda: {"max_attempts": 1, "interval_ms": 500})
    on_fail: dict[str, Any] = field(default_factory=lambda: {
        "screenshot": True,
        "save_dom": True,
        "save_trace": True,
        "write_back_status": "manual_review",
        "stop_flow": False,
    })
    risk: dict[str, Any] = field(default_factory=lambda: {
        "business_mutation": False,
        "final_submit": False,
        "requires_review": False,
    })
    data_field: str = ""
    original_value: str = ""

    def normalized(self) -> "Step":
        if self.action not in VALID_ACTIONS:
            if self.action == "open":
                self.action = "navigate"
            elif self.action == "input":
                self.action = "fill"
            elif self.action == "upload":
                self.action = "upload_file"
            else:
                self.action = "click"
        if self.target.locator_strategy == "xpath":
            self.target.locator_quality = "fragile"
        if not self.name:
            self.name = self.action
        return self

    def to_dict(self) -> dict[str, Any]:
        self.normalized()
        return {
            "step_id": self.step_id,
            "name": self.name,
            "action": self.action,
            "target": {
                "locator_strategy": self.target.locator_strategy,
                "locator_value": self.target.locator_value,
                "locator_quality": self.target.locator_quality,
                "fallback_locators": self.target.fallback_locators,
            },
            "value": self.value,
            "wait_before": self.wait_before,
            "verify_after": self.verify_after,
            "retry": self.retry,
            "on_fail": self.on_fail,
            "risk": self.risk,
            "data_field": self.data_field,
            "original_value": self.original_value,
        }


@dataclass
class Task:
    task_id: str
    source: str
    row: dict[str, Any]
    status: str = "pending"
    retry_count: int = 0
    max_retries: int = 2
    last_error: str = ""
    screenshot_path: str = ""
    log_path: str = ""
    started_at: str = ""
    finished_at: str = ""

    @classmethod
    def from_row(cls, row: dict[str, Any], source: str, key_field: str = "") -> "Task":
        task_id = str(row.get(key_field) or row.get("task_id") or row.get("record_id") or uuid4().hex[:10])
        return cls(task_id=task_id, source=source, row=row)

    def start(self) -> None:
        self.status = "running"
        self.started_at = datetime.now().isoformat(timespec="seconds")

    def finish(self, status: str, error: str = "") -> None:
        self.status = status
        self.last_error = error
        self.finished_at = datetime.now().isoformat(timespec="seconds")

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "source": self.source,
            "row": self.row,
            "status": self.status,
            "retry_count": self.retry_count,
            "max_retries": self.max_retries,
            "last_error": self.last_error,
            "screenshot_path": self.screenshot_path,
            "log_path": self.log_path,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
        }


@dataclass
class TaskResult:
    task: Task
    ok: bool
    status: str
    reason: str = ""
    evidence_dir: str = ""
    step_timeline: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        payload = self.task.to_dict()
        payload.update({
            "ok": self.ok,
            "status": self.status,
            "reason": self.reason,
            "evidence_dir": self.evidence_dir,
            "step_timeline": self.step_timeline,
        })
        return payload
