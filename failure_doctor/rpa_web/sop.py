from __future__ import annotations

import base64
import json
import os
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ACCOUNT_DIR = "web_rpa_accounts"
ACCOUNT_FILE = "accounts.json"
RUN_DIR = "web_rpa_sop_runs"


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _safe_id(value: str, prefix: str = "item") -> str:
    cleaned = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "-" for ch in str(value or "").strip())
    return cleaned[:80] or f"{prefix}-{uuid.uuid4().hex[:8]}"


def _read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def mask_username(username: str) -> str:
    text = str(username or "")
    if "@" in text:
        name, domain = text.split("@", 1)
        if not name:
            return f"***@{domain}"
        return f"{name[0]}***@{domain}"
    if len(text) <= 2:
        return "***" if text else ""
    return f"{text[:1]}***{text[-1:]}"


class LocalSecretBox:
    """Local-only password envelope.

    On Windows this uses DPAPI so the saved secret is bound to the current user.
    The non-Windows fallback is intentionally only obfuscation for tests/dev and
    is marked in the stored envelope.
    """

    def protect(self, value: str) -> str:
        raw = str(value or "").encode("utf-8")
        if os.name == "nt":
            try:
                return "dpapi:" + base64.b64encode(_dpapi_protect(raw)).decode("ascii")
            except Exception:
                pass
        return "local-obfuscated:" + base64.b64encode(raw[::-1]).decode("ascii")

    def unprotect(self, envelope: str) -> str:
        text = str(envelope or "")
        if text.startswith("dpapi:"):
            return _dpapi_unprotect(base64.b64decode(text.removeprefix("dpapi:"))).decode("utf-8")
        if text.startswith("local-obfuscated:"):
            return base64.b64decode(text.removeprefix("local-obfuscated:"))[::-1].decode("utf-8")
        return ""


if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    class _DataBlob(ctypes.Structure):
        _fields_ = [
            ("cbData", wintypes.DWORD),
            ("pbData", ctypes.POINTER(ctypes.c_char)),
        ]

    def _blob_from_bytes(data: bytes) -> _DataBlob:
        buffer = ctypes.create_string_buffer(data)
        return _DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))

    def _bytes_from_blob(blob: _DataBlob) -> bytes:
        return ctypes.string_at(blob.pbData, blob.cbData)

    def _dpapi_protect(data: bytes) -> bytes:
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        in_blob = _blob_from_bytes(data)
        out_blob = _DataBlob()
        ok = crypt32.CryptProtectData(
            ctypes.byref(in_blob),
            None,
            None,
            None,
            None,
            0,
            ctypes.byref(out_blob),
        )
        if not ok:
            raise OSError("CryptProtectData failed")
        try:
            return _bytes_from_blob(out_blob)
        finally:
            kernel32.LocalFree(out_blob.pbData)

    def _dpapi_unprotect(data: bytes) -> bytes:
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        in_blob = _blob_from_bytes(data)
        out_blob = _DataBlob()
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(in_blob),
            None,
            None,
            None,
            None,
            0,
            ctypes.byref(out_blob),
        )
        if not ok:
            raise OSError("CryptUnprotectData failed")
        try:
            return _bytes_from_blob(out_blob)
        finally:
            kernel32.LocalFree(out_blob.pbData)
else:
    def _dpapi_protect(data: bytes) -> bytes:
        return data

    def _dpapi_unprotect(data: bytes) -> bytes:
        return data


class AccountManager:
    def __init__(self, workspace: str | Path, *, secret_box: LocalSecretBox | None = None) -> None:
        self.workspace = Path(workspace).expanduser().resolve()
        self.root = self.workspace / ACCOUNT_DIR
        self.path = self.root / ACCOUNT_FILE
        self.secret_box = secret_box or LocalSecretBox()

    def _load_all(self) -> list[dict[str, Any]]:
        rows = _read_json(self.path, [])
        return rows if isinstance(rows, list) else []

    def _save_all(self, rows: list[dict[str, Any]]) -> None:
        _write_json(self.path, rows)

    def session_paths(self, account_id: str) -> dict[str, Path]:
        """Return the local-only browser/session locations for one account."""
        safe_account_id = _safe_id(account_id, "account")
        return {
            "profile_dir": (self.root / "profiles" / safe_account_id).resolve(),
            "storage_state_path": (self.root / "sessions" / safe_account_id / "storage_state.json").resolve(),
        }

    def save_account(
        self,
        account_id: str,
        label: str,
        username: str,
        password: str = "",
        *,
        login_url: str = "",
        session_status: str = "unknown",
        profile_dir: str = "",
        notes: str = "",
    ) -> dict[str, Any]:
        safe_account_id = _safe_id(account_id or username or label, "account")
        rows = [row for row in self._load_all() if row.get("account_id") != safe_account_id]
        previous = next((row for row in self._load_all() if row.get("account_id") == safe_account_id), {})
        now = _utc_now()
        password_blob = previous.get("password_blob", "")
        if password:
            password_blob = self.secret_box.protect(password)
        row = {
            "account_id": safe_account_id,
            "label": label or safe_account_id,
            "username": username,
            "password_blob": password_blob,
            "login_url": login_url,
            "session_status": session_status or previous.get("session_status") or "unknown",
            "profile_dir": profile_dir or previous.get("profile_dir") or f"profiles/{safe_account_id}",
            "storage_state_path": previous.get("storage_state_path") or f"sessions/{safe_account_id}/storage_state.json",
            "last_login_at": previous.get("last_login_at") or "",
            "last_used_at": previous.get("last_used_at") or "",
            "notes": notes,
            "updated_at": now,
            "created_at": previous.get("created_at") or now,
        }
        rows.append(row)
        rows.sort(key=lambda item: str(item.get("account_id", "")))
        self._save_all(rows)
        return self._public_account(row)

    def update_session(self, account_id: str, *, session_status: str, storage_state_path: str = "") -> dict[str, Any]:
        rows = self._load_all()
        target = None
        for row in rows:
            if row.get("account_id") == account_id:
                target = row
                break
        if target is None:
            raise KeyError(f"unknown account: {account_id}")
        target["session_status"] = session_status
        if storage_state_path:
            target["storage_state_path"] = storage_state_path
        if session_status == "ready":
            target["last_login_at"] = _utc_now()
        target["updated_at"] = _utc_now()
        self._save_all(rows)
        return self._public_account(target)

    def mark_session_expired(self, account_id: str, *, reason: str = "login_required") -> dict[str, Any]:
        rows = self._load_all()
        target = next((row for row in rows if row.get("account_id") == account_id), None)
        if target is None:
            raise KeyError(f"unknown account: {account_id}")
        target["session_status"] = "expired"
        target["last_session_reason"] = reason
        target["updated_at"] = _utc_now()
        self._save_all(rows)
        return self._public_account(target)

    def list_accounts(self) -> list[dict[str, Any]]:
        return [self._public_account(row) for row in self._load_all()]

    def select_account(self, preferred_id: str = "") -> dict[str, Any]:
        accounts = self.list_accounts()
        if preferred_id:
            selected = next((item for item in accounts if item.get("account_id") == preferred_id), None)
            if selected:
                return selected
        ready = [item for item in accounts if item.get("session_status") == "ready"]
        if ready:
            return sorted(ready, key=lambda item: str(item.get("last_used_at") or item.get("updated_at") or ""), reverse=True)[0]
        if accounts:
            return accounts[0]
        return {
            "account_id": "",
            "label": "未配置账号",
            "username_masked": "",
            "session_status": "missing",
            "password_status": "missing",
            "needs_login": True,
        }

    def load_secret(self, account_id: str) -> dict[str, str]:
        row = next((item for item in self._load_all() if item.get("account_id") == account_id), None)
        if not row:
            raise KeyError(f"unknown account: {account_id}")
        return {
            "username": str(row.get("username") or ""),
            "password": self.secret_box.unprotect(str(row.get("password_blob") or "")),
        }

    def _public_account(self, row: dict[str, Any]) -> dict[str, Any]:
        session_status = str(row.get("session_status") or "unknown")
        return {
            "account_id": row.get("account_id", ""),
            "label": row.get("label", ""),
            "username_masked": mask_username(str(row.get("username") or "")),
            "login_url": row.get("login_url", ""),
            "session_status": session_status,
            "password_status": "saved" if row.get("password_blob") else "missing",
            "profile_dir": row.get("profile_dir", ""),
            "storage_state_path": row.get("storage_state_path", ""),
            "last_login_at": row.get("last_login_at", ""),
            "last_used_at": row.get("last_used_at", ""),
            "updated_at": row.get("updated_at", ""),
            "notes": row.get("notes", ""),
            "needs_login": session_status in {"missing", "expired", "unknown"},
        }


def _contains_any(text: str, markers: tuple[str, ...]) -> bool:
    return any(marker in text for marker in markers)


def classify_interruption(
    *,
    url: str = "",
    html: str = "",
    recent_events: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    text = "\n".join([str(url or ""), str(html or ""), json.dumps(recent_events or [], ensure_ascii=False)]).lower()
    types: list[str] = []
    evidence: list[str] = []
    if _contains_any(text, ("login", "signin", "sign in", "登录", "请先登录")):
        types.append("login_required")
        evidence.append("login marker")
    if _contains_any(text, ("captcha", "验证码", "滑块", "slider", "human verification", "拖动")):
        types.append("challenge_or_captcha")
        evidence.append("captcha/slider marker")
    if _contains_any(text, ("modal", "dialog", "popup", "浮层", "弹窗", "遮罩")):
        types.append("popup_overlay")
        evidence.append("popup marker")
    if _contains_any(text, ("loading", "加载中", "请稍候", "spinner")):
        types.append("slow_loading")
        evidence.append("loading marker")
    if _contains_any(text, ("空白处", "body", "blank")) and _contains_any(text, ("click", "点击")):
        types.append("benign_empty_click")
        evidence.append("blank click can be tolerated")
    should_pause = any(item in types for item in ("login_required", "challenge_or_captcha", "popup_overlay"))
    return {
        "level": "manual" if should_pause else ("watch" if types else "pass"),
        "types": types,
        "should_pause": should_pause,
        "recommended_state": "waiting_manual_intervention" if should_pause else "running",
        "recommended_action": "pause_prompt_user_then_resume" if should_pause else "continue_with_contract_waits",
        "evidence": evidence,
    }


def _success_standard(step: dict[str, Any]) -> dict[str, Any]:
    action = str(step.get("action") or step.get("type") or "click")
    verify_after = step.get("verify_after") if isinstance(step.get("verify_after"), dict) else {}
    wait_before = step.get("wait_before") if isinstance(step.get("wait_before"), dict) else {}
    target = step.get("target") if isinstance(step.get("target"), dict) else {"locator_value": step.get("target", "")}
    if verify_after:
        return {
            "type": verify_after.get("type") or "visible",
            "target": verify_after.get("target") or target.get("locator_value", ""),
            "expected": verify_after.get("value") or verify_after.get("contains") or "",
        }
    if action == "navigate":
        return {"type": "dom_ready", "target": target.get("locator_value", ""), "expected": "page_loaded"}
    if action in {"fill", "select"}:
        return {"type": "field_value_equals", "target": target.get("locator_value", ""), "expected": step.get("value", "")}
    if action == "upload_file":
        return {"type": "upload_control_accepted", "target": target.get("locator_value", ""), "expected": "file_attached"}
    if action == "wait":
        return {"type": wait_before.get("type") or "dom_ready", "target": target.get("locator_value", ""), "expected": "condition_met"}
    return {"type": "ui_stable_after_action", "target": target.get("locator_value", ""), "expected": "no_blocking_risk"}


class SopPlanner:
    def build_plan(
        self,
        *,
        flow_id: str,
        target_url: str,
        steps: list[dict[str, Any]],
        account_id: str = "",
        resume_mode: str = "resume_from_last_safe_checkpoint",
    ) -> dict[str, Any]:
        now = _utc_now()
        contract_steps = []
        for index, step in enumerate(steps):
            step_id = str(step.get("step_id") or step.get("id") or f"step_{index + 1}")
            contract_steps.append({
                "index": index,
                "step_id": step_id,
                "name": step.get("name") or step.get("note") or step.get("action") or step.get("type") or step_id,
                "action": step.get("action") or step.get("type") or "click",
                "target": step.get("target") or {},
                "wait_before": step.get("wait_before") or {"type": "element_visible", "timeout_ms": 15000, "poll_interval_ms": 500},
                "success_standard": _success_standard(step),
                "artifacts": ["screenshot", "dom_snapshot", "trace", "step_timeline"],
                "retry": step.get("retry") or {"max_attempts": 2, "interval_ms": 800, "backoff": "linear"},
                "checkpoint": {
                    "safe_to_resume_after": True,
                    "resume_requires_reverify": True,
                    "artifact_dir_key": f"step_{index + 1:02d}",
                },
                "on_interrupt": {
                    "login_required": "switch_account_or_prompt_login",
                    "challenge_or_captcha": "pause_for_manual_then_resume",
                    "popup_overlay": "try_close_or_pause",
                    "slow_loading": "extend_condition_wait_then_recheck",
                    "benign_empty_click": "ignore_if_next_contract_passes",
                },
            })
        return {
            "plan_id": f"sop-{uuid.uuid4().hex[:10]}",
            "flow_id": _safe_id(flow_id, "flow"),
            "target_url": target_url,
            "account_id": account_id,
            "state": "planned",
            "created_at": now,
            "updated_at": now,
            "resume_policy": {
                "mode": resume_mode,
                "persist_checkpoint_after_each_step": True,
                "manual_intervention_can_resume": True,
                "completed_steps_are_skipped": True,
            },
            "risk_policy": {
                "captcha_or_slider": "do_not_bypass_pause_for_human",
                "login_expired": "switch_ready_account_or_prompt_login",
                "popup_overlay": "detect_close_recheck_then_pause",
                "random_wait": "condition_first_jitter_second",
                "wrong_click": "tolerate_if_next_success_standard_passes",
            },
            "outputs": {
                "checkpoint": f"{RUN_DIR}/<run_id>/checkpoint.json",
                "evidence": "reports/web_rpa/<task_id>",
                "writeback": "web_rpa_results/<source>_result.csv",
            },
            "steps": contract_steps,
        }


@dataclass
class SopRunState:
    run_id: str
    flow_id: str
    total_steps: int
    state: str = "pending"
    current_step_index: int = 0
    completed_steps: list[int] = field(default_factory=list)
    artifacts: dict[str, str] = field(default_factory=dict)
    interruptions: list[dict[str, Any]] = field(default_factory=list)
    created_at: str = field(default_factory=_utc_now)
    updated_at: str = field(default_factory=_utc_now)

    @classmethod
    def new(cls, run_id: str, flow_id: str, *, total_steps: int) -> "SopRunState":
        return cls(run_id=run_id, flow_id=flow_id, total_steps=total_steps)

    def mark_running(self, step_index: int | None = None) -> None:
        self.state = "running"
        if step_index is not None:
            self.current_step_index = step_index
        self.updated_at = _utc_now()

    def mark_step_done(self, step_index: int, *, artifact_dir: str = "") -> None:
        if step_index not in self.completed_steps:
            self.completed_steps.append(step_index)
            self.completed_steps.sort()
        if artifact_dir:
            self.artifacts[str(step_index)] = artifact_dir
        self.current_step_index = self.next_step_index()
        self.state = "completed" if len(self.completed_steps) >= self.total_steps else "running"
        self.updated_at = _utc_now()

    def pause(self, risk_type: str, message: str) -> None:
        self.state = "waiting_manual_intervention"
        self.interruptions.append({
            "time": _utc_now(),
            "type": risk_type,
            "message": message,
            "resume_from_step_index": self.next_step_index(),
        })
        self.updated_at = _utc_now()

    def resume(self) -> None:
        if self.state in {"waiting_manual_intervention", "paused", "manual_review"}:
            self.state = "running"
            self.current_step_index = self.next_step_index()
            self.updated_at = _utc_now()

    def next_step_index(self) -> int:
        completed = set(self.completed_steps)
        for index in range(self.total_steps):
            if index not in completed:
                return index
        return self.total_steps

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "flow_id": self.flow_id,
            "total_steps": self.total_steps,
            "state": self.state,
            "current_step_index": self.current_step_index,
            "next_step_index": self.next_step_index(),
            "completed_steps": self.completed_steps,
            "artifacts": self.artifacts,
            "interruptions": self.interruptions,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "can_resume": self.state in {"waiting_manual_intervention", "paused", "manual_review", "running"},
        }


def save_run_state(workspace: str | Path, state: SopRunState) -> Path:
    path = Path(workspace).expanduser().resolve() / RUN_DIR / _safe_id(state.run_id, "run") / "checkpoint.json"
    _write_json(path, state.to_dict())
    return path


def load_run_state(workspace: str | Path, run_id: str) -> dict[str, Any]:
    path = Path(workspace).expanduser().resolve() / RUN_DIR / _safe_id(run_id, "run") / "checkpoint.json"
    return _read_json(path, {})
