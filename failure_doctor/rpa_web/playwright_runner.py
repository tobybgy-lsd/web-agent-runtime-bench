from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from .evidence import create_evidence_dir, write_evidence
from .models import Task
from .optimizer import RuntimeRisk, WebRunOptimizer, classify_runtime_risk
from .runner import normalize_console_step
from .safety import guard_steps
from .templates import get_web_template
from .validation import validate_row
from .variables import mask_sensitive, resolve_variables


def _sanitize_row(row: dict[str, Any]) -> dict[str, Any]:
    return {str(key): mask_sensitive(str(key), value) for key, value in row.items()}


def _normalize_url(value: str, *, base_url: str = "") -> str:
    text = str(value or "").strip()
    if not text:
        return text
    if text.startswith(("http://", "https://", "file://")):
        return text
    if text.startswith("/") and base_url:
        return base_url.rstrip("/") + text
    candidate = Path(text)
    if candidate.exists():
        return candidate.resolve().as_uri()
    return text


def _timeout_ms(step: dict[str, Any], default: int = 15000) -> int:
    wait = step.get("wait_before") if isinstance(step.get("wait_before"), dict) else {}
    try:
        return int(wait.get("timeout_ms") or default)
    except Exception:
        return default


def storage_state_context_options(storage_state_path: str | Path | None) -> dict[str, str]:
    """Only attach a local storage-state file when it already exists."""
    if not storage_state_path:
        return {}
    path = Path(storage_state_path).expanduser()
    if not path.is_file():
        return {}
    return {"storage_state": str(path.resolve())}


_SAFE_POPUP_DISMISS_LABELS = {
    "skip", "close", "dismiss", "not now", "later", "got it",
    "cancel", "取消",
    "跳过", "关闭", "稍后", "我知道了", "下次再说", "暂不",
}

_SAFE_POPUP_CLOSE_ICON_LABELS = {
    "×", "x", "✕", "✖", "❌",
}


def is_safe_popup_dismiss_label(label: str) -> bool:
    normalized = " ".join(str(label or "").strip().lower().split())
    return normalized in _SAFE_POPUP_DISMISS_LABELS


def is_safe_popup_close_icon_label(label: str) -> bool:
    normalized = " ".join(str(label or "").strip().lower().split())
    return normalized in _SAFE_POPUP_CLOSE_ICON_LABELS


_POPUP_CONTAINER_SELECTOR = (
    "[role='dialog'], .modal, .dialog, [class*='modal'], "
    "[class*='dialog'], [class*='overlay']"
)

_POPUP_ACTION_SELECTOR = (
    "[role='dialog'] button, [role='dialog'] [role='button'], "
    ".modal button, .modal [role='button'], "
    ".dialog button, .dialog [role='button'], "
    "[class*='modal'] button, [class*='modal'] [role='button'], "
    "[class*='dialog'] button, [class*='dialog'] [role='button'], "
    "[class*='overlay'] button, [class*='overlay'] [role='button']"
)


def _visible_popup_count(page: Any) -> int:
    overlay = page.locator(_POPUP_CONTAINER_SELECTOR)
    count = min(int(overlay.count()), 20)
    visible = 0
    for index in range(count):
        try:
            if overlay.nth(index).is_visible():
                visible += 1
        except Exception:
            continue
    return visible


def _popup_action_label(action: Any) -> str:
    for attr in ("aria-label", "title"):
        try:
            value = action.get_attribute(attr, timeout=500)
        except Exception:
            value = ""
        if value:
            return str(value).strip()
    try:
        text = action.inner_text(timeout=500)
    except Exception:
        text = ""
    if text:
        return str(text).strip()
    return ""


def _click_safe_popup_action(page: Any) -> dict[str, Any]:
    actions = page.locator(_POPUP_ACTION_SELECTOR)
    count = min(int(actions.count()), 40)
    for index in range(count):
        action = actions.nth(index)
        if not action.is_visible():
            continue
        label = _popup_action_label(action)
        if not (is_safe_popup_dismiss_label(label) or is_safe_popup_close_icon_label(label)):
            continue
        action.click(timeout=1500)
        page.wait_for_timeout(150)
        return {
            "attempt": "safe_button",
            "dismissed": _visible_popup_count(page) == 0,
            "label": label,
        }
    return {"attempt": "safe_button", "dismissed": False, "label": ""}


def dismiss_safe_popup(page: Any) -> dict[str, Any]:
    """Dismiss only explicitly non-destructive popup actions; otherwise leave it for review."""
    attempts: list[dict[str, Any]] = []
    try:
        before_count = _visible_popup_count(page)
        if not before_count:
            return {"detected": False, "dismissed": False, "label": "", "attempts": attempts}

        try:
            page.keyboard.press("Escape")
            page.wait_for_timeout(150)
            esc_dismissed = _visible_popup_count(page) == 0
            attempts.append({"attempt": "escape", "dismissed": esc_dismissed})
            if esc_dismissed:
                return {"detected": True, "dismissed": True, "label": "Escape", "attempts": attempts}
        except Exception as exc:
            attempts.append({"attempt": "escape", "dismissed": False, "error": str(exc)})

        button_result = _click_safe_popup_action(page)
        attempts.append(button_result)
        if button_result.get("dismissed"):
            return {
                "detected": True,
                "dismissed": True,
                "label": button_result.get("label", ""),
                "attempts": attempts,
            }

        return {"detected": True, "dismissed": False, "label": button_result.get("label", ""), "attempts": attempts}
    except Exception as exc:  # noqa: BLE001 - popup handling must never hide the original run failure
        return {"detected": False, "dismissed": False, "label": "", "attempts": attempts, "error": str(exc)}


def _locator(page: Any, target: str, strategy: str = "css") -> Any:
    if strategy == "xpath":
        return page.locator(f"xpath={target}")
    if strategy in {"text", "text_exact"}:
        return page.get_by_text(target, exact=strategy == "text_exact")
    return page.locator(target)


def _wait_before(page: Any, step: dict[str, Any], resolved_target: str, timeout: int) -> dict[str, Any]:
    wait = step.get("wait_before") if isinstance(step.get("wait_before"), dict) else {}
    condition = wait.get("type") or "element_visible"
    strategy = step.get("target", {}).get("locator_strategy", "css")
    if condition == "network_idle":
        page.wait_for_load_state("networkidle", timeout=timeout)
    elif condition in {"dom_ready", "load_state"}:
        page.wait_for_load_state("domcontentloaded", timeout=timeout)
    elif resolved_target:
        state = "attached" if condition in {"element_attached", "attached"} else "visible"
        _locator(page, resolved_target, strategy).wait_for(state=state, timeout=timeout)
    return {"condition": wait or {"type": condition, "timeout_ms": timeout}, "status": "pass"}


def _run_verify(page: Any, verify: dict[str, Any], row: dict[str, Any], task: dict[str, Any], timeout: int) -> dict[str, Any]:
    if not verify:
        return {}
    target = resolve_variables(verify.get("target") or verify.get("locator") or "", row=row, task=task)
    expected = resolve_variables(verify.get("value") or verify.get("contains") or "", row=row, task=task)
    strategy = verify.get("locator_strategy") or "css"
    verify_type = verify.get("type") or ("contains_text" if expected else "visible")
    element = _locator(page, target, strategy).first
    element.wait_for(state="visible", timeout=timeout)
    actual = ""
    if verify_type in {"field_value_equals", "input_value_equals"}:
        actual = element.input_value(timeout=timeout)
        if str(actual) != str(expected):
            raise AssertionError(f"verify_after failed: expected {expected!r}, actual {actual!r}")
    elif expected:
        try:
            actual = element.input_value(timeout=1000)
        except Exception:
            actual = element.inner_text(timeout=timeout)
        if str(expected) not in str(actual):
            raise AssertionError(f"verify_after failed: expected {expected!r}, actual {actual!r}")
    return {"target": target, "type": verify_type, "expected": expected, "actual": mask_sensitive("verify_after", actual), "status": "pass"}


class PlaywrightRealRunner:
    """Executes a Web RPA template against a browser while keeping mutation guards on by default."""

    runner_type = "playwright_real_template"

    def run_row(
        self,
        template_id: str,
        row: dict[str, Any],
        *,
        steps_override: list[dict[str, Any]] | None = None,
        key_field: str = "",
        evidence_root: str | Path | None = None,
        base_url: str = "",
        headless: bool = True,
        allow_business_mutation: bool = False,
        allow_final_submit: bool = False,
        storage_state_path: str | Path | None = None,
    ) -> dict[str, Any]:
        template = get_web_template(template_id)
        steps = [normalize_console_step(step) for step in (steps_override or template.get("steps", []))]
        steps = WebRunOptimizer().optimize_steps(steps)
        task = Task.from_row(row, source=f"template:{template_id}", key_field=key_field)
        task.start()
        evidence_dir = create_evidence_dir(evidence_root or Path.cwd() / "reports" / "web_rpa", task.task_id)
        timeline: list[dict[str, Any]] = []
        console_errors: list[dict[str, Any]] = []
        network_summary: list[dict[str, Any]] = []
        wait_reports: list[dict[str, Any]] = []
        locator_resolution: list[dict[str, Any]] = []
        runtime_risk = RuntimeRisk()
        errors = validate_row(row, template=template)

        if errors:
            task.finish("manual_review", "; ".join(errors))
            files = write_evidence(
                evidence_dir,
                manifest={**task.to_dict(), "row": _sanitize_row(row), "reason": task.last_error},
                timeline=timeline,
                diagnosis={
                    "type": "web_data_source_row_invalid",
                    "errors": errors,
                    "retryability": "retry_after_data_fix",
                    "repair_advice": ["修正字段数据后重试。"],
                },
            )
            return {
                "ok": False,
                "status": "FAIL",
                "task_status": task.status,
                "key": task.task_id,
                "reason": task.last_error,
                "task": task.to_dict(),
                "evidence_dir": str(evidence_dir),
                "evidence_files": files,
                "timeline": timeline,
                "runner": self.runner_type,
                "template_id": template_id,
                "template_name": template.get("name", template_id),
                "production_recommended": True,
            }

        guard = guard_steps(
            steps,
            allow_business_mutation=allow_business_mutation,
            allow_final_submit=allow_final_submit,
        )
        if guard["blocked"]:
            errors = [f"Step {item['step_index'] + 1}: mutation/final submit blocked" for item in guard["blocked"]]
            task.finish("manual_review", "; ".join(errors))
            files = write_evidence(
                evidence_dir,
                manifest={**task.to_dict(), "row": _sanitize_row(row), "reason": task.last_error},
                timeline=timeline,
                diagnosis={
                    "type": "web_mutation_guard_blocked",
                    "errors": errors,
                    "retryability": "blocked_by_safety",
                    "repair_advice": ["先保存草稿或显式开启业务变更权限。"],
                },
            )
            return {
                "ok": False,
                "status": "WARN",
                "task_status": task.status,
                "key": task.task_id,
                "reason": task.last_error,
                "task": task.to_dict(),
                "evidence_dir": str(evidence_dir),
                "evidence_files": files,
                "timeline": timeline,
                "runner": self.runner_type,
                "template_id": template_id,
                "template_name": template.get("name", template_id),
                "production_recommended": True,
            }

        diagnosis: dict[str, Any] = {"type": "", "errors": []}
        ok = True
        browser = None
        context = None
        page = None
        try:
            from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
            from playwright.sync_api import sync_playwright

            with sync_playwright() as p:
                browser = p.chromium.launch(headless=headless)
                context = browser.new_context(**storage_state_context_options(storage_state_path))
                context.tracing.start(screenshots=True, snapshots=True, sources=True)
                page = context.new_page()
                page.on("console", lambda msg: console_errors.append({
                    "type": msg.type,
                    "text": msg.text,
                }) if msg.type in {"error", "warning"} else None)
                page.on("response", lambda response: network_summary.append({
                    "url": response.url,
                    "status": response.status,
                }) if response.status >= 400 else None)

                for index, step in enumerate(steps, 1):
                    started = datetime.now().isoformat(timespec="seconds")
                    locator_value = step.get("target", {}).get("locator_value", "")
                    resolved_value = ""
                    status = "ok"
                    reason = ""
                    try:
                        resolved_target = resolve_variables(locator_value, row=row, task=task.to_dict())
                        resolved_value = resolve_variables(step.get("value", ""), row=row, task=task.to_dict())
                        action = step.get("action")
                        timeout = _timeout_ms(step)
                        locator_strategy = step.get("target", {}).get("locator_strategy", "css")
                        action_locator = _locator(page, resolved_target, locator_strategy).first if resolved_target else None
                        popup_result = dismiss_safe_popup(page)
                        if popup_result.get("dismissed"):
                            wait_reports.append({"step_index": index, "popup": popup_result})
                        elif popup_result.get("detected"):
                            runtime_risk = classify_runtime_risk(url=page.url, html=page.content())
                            if runtime_risk.should_stop:
                                raise RuntimeError(runtime_risk.message)
                        if action != "navigate":
                            wait_reports.append({"step_index": index, **_wait_before(page, step, resolved_target, timeout)})
                        if action == "navigate":
                            page.goto(_normalize_url(resolved_target, base_url=base_url), wait_until="domcontentloaded", timeout=timeout)
                        elif action == "fill":
                            action_locator.fill(resolved_value, timeout=timeout)
                        elif action == "click":
                            action_locator.click(timeout=timeout)
                        elif action == "upload_file":
                            action_locator.set_input_files(resolved_value, timeout=timeout)
                        elif action == "select":
                            action_locator.select_option(resolved_value, timeout=timeout)
                        elif action == "wait":
                            condition = step.get("wait_before", {}).get("type", "dom_ready")
                            if condition == "network_idle":
                                page.wait_for_load_state("networkidle", timeout=timeout)
                            elif condition == "dom_ready":
                                page.wait_for_load_state("domcontentloaded", timeout=timeout)
                            else:
                                action_locator.wait_for(state="visible", timeout=timeout)
                        elif action == "verify":
                            locator = action_locator
                            try:
                                actual = locator.input_value(timeout=1000)
                            except Exception:
                                actual = locator.inner_text(timeout=timeout)
                            if resolved_value and resolved_value not in actual:
                                raise AssertionError(f"verify failed: expected {resolved_value!r}, actual {actual!r}")
                        elif action == "screenshot":
                            page.screenshot(path=str(evidence_dir / f"step_{index:02d}.png"), full_page=True)
                        elif action == "extract_text":
                            resolved_value = action_locator.inner_text(timeout=timeout)
                        elif action == "extract_table":
                            resolved_value = action_locator.inner_text(timeout=timeout)
                        elif action == "hotkey":
                            page.keyboard.press(resolved_value or resolved_target)
                        elif action == "scroll":
                            x_value = 0
                            y_value = 0
                            raw_scroll = resolved_value or resolved_target or ""
                            if "," in raw_scroll:
                                parts = raw_scroll.split(",", 1)
                                x_value = int(float(parts[0] or 0))
                                y_value = int(float(parts[1] or 0))
                                page.evaluate("(pos) => window.scrollTo(pos.x, pos.y)", {"x": x_value, "y": y_value})
                            else:
                                y_value = int(float(raw_scroll or 600))
                                page.mouse.wheel(0, y_value)
                        else:
                            raise ValueError(f"unsupported action: {action}")
                        locator_resolution.append({
                            "step_index": index,
                            "locator": resolved_target,
                            "status": "resolved",
                        })
                        verify_result = _run_verify(page, step.get("verify_after") or {}, row, task.to_dict(), timeout)
                        if verify_result:
                            wait_reports.append({"step_index": index, "verify_after": verify_result})
                        runtime_risk = classify_runtime_risk(
                            url=page.url if page else "",
                            html=page.content() if page else "",
                            network_summary=network_summary,
                            console_errors=console_errors,
                        )
                        if runtime_risk.should_stop:
                            raise RuntimeError(runtime_risk.message)
                        pace_after_ms = max(0, int(step.get("pace_after_ms") or 0))
                        if pace_after_ms and page:
                            page.wait_for_timeout(pace_after_ms)
                    except (PlaywrightTimeoutError, Exception) as exc:  # noqa: BLE001 - captured into evidence
                        ok = False
                        status = "failed"
                        reason = str(exc)
                        diagnosis = {
                            "type": "web_timeout_waiting_condition" if isinstance(exc, PlaywrightTimeoutError) else "web_step_execution_failed",
                            "errors": [reason],
                            "retryability": "retry_after_locator_update",
                            "repair_advice": ["检查 selector、等待条件、字段映射或页面登录状态。"],
                        }
                        if runtime_risk.should_stop:
                            diagnosis = {
                                "type": "web_runtime_risk_manual_review",
                                "errors": [runtime_risk.message],
                                "runtime_risk": runtime_risk.to_dict(),
                                "retryability": "manual_review_required",
                                "repair_advice": ["Stop batch, keep evidence, refresh login/session or use approved workflow."],
                            }
                    finally:
                        timeline.append({
                            "step_index": index,
                            "step_id": step.get("step_id") or f"step_{index}",
                            "action": step.get("action"),
                            "locator": step.get("target"),
                            "resolved_value": mask_sensitive(step.get("data_field") or step.get("name") or "", resolved_value),
                            "status": status,
                            "reason": reason,
                            "started_at": started,
                            "finished_at": datetime.now().isoformat(timespec="seconds"),
                        })
                    if not ok:
                        break

                if page:
                    page.screenshot(path=str(evidence_dir / "screenshot.png"), full_page=True)
                    (evidence_dir / "dom_snapshot.html").write_text(page.content(), encoding="utf-8")
                if context:
                    context.tracing.stop(path=str(evidence_dir / "trace.zip"))
        except Exception as exc:  # noqa: BLE001
            ok = False
            diagnosis = {
                "type": "web_runner_failed",
                "errors": [str(exc)],
                "retryability": "manual_review_required",
                "repair_advice": ["检查 Playwright 浏览器、目标 URL、账号登录状态或本地环境。"],
            }
        finally:
            try:
                if browser:
                    browser.close()
            except Exception:
                pass

        (evidence_dir / "console_errors.json").write_text(json.dumps(console_errors, ensure_ascii=False, indent=2), encoding="utf-8")
        (evidence_dir / "network_summary.json").write_text(json.dumps(network_summary, ensure_ascii=False, indent=2), encoding="utf-8")
        (evidence_dir / "wait_report.json").write_text(json.dumps(wait_reports, ensure_ascii=False, indent=2), encoding="utf-8")
        (evidence_dir / "locator_resolution.json").write_text(json.dumps(locator_resolution, ensure_ascii=False, indent=2), encoding="utf-8")
        (evidence_dir / "runtime_risk.json").write_text(json.dumps(runtime_risk.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

        task.finish("success" if ok else "manual_review", "" if ok else "; ".join(diagnosis.get("errors", [])))
        files = write_evidence(
            evidence_dir,
            manifest={**task.to_dict(), "row": _sanitize_row(row), "reason": task.last_error},
            timeline=timeline,
            diagnosis=diagnosis,
        )
        status = "PASS" if ok else "FAIL"
        return {
            "ok": ok,
            "status": status,
            "task_status": task.status,
            "key": task.task_id,
            "reason": task.last_error,
            "task": task.to_dict(),
            "evidence_dir": str(evidence_dir),
            "evidence_files": {
                **files,
                "screenshot": str(evidence_dir / "screenshot.png"),
                "dom": str(evidence_dir / "dom_snapshot.html"),
                "trace": str(evidence_dir / "trace.zip"),
                "console_errors": str(evidence_dir / "console_errors.json"),
                "network_summary": str(evidence_dir / "network_summary.json"),
                "wait_report": str(evidence_dir / "wait_report.json"),
                "locator_resolution": str(evidence_dir / "locator_resolution.json"),
                "runtime_risk": str(evidence_dir / "runtime_risk.json"),
            },
            "runtime_risk": runtime_risk.to_dict(),
            "timeline": timeline,
            "runner": self.runner_type,
            "template_id": template_id,
            "template_name": template.get("name", template_id),
            "production_recommended": True,
        }
