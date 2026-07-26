from __future__ import annotations

from dataclasses import dataclass, field
from copy import deepcopy
from typing import Any


DEFAULT_STEP_PACE_MS = 800
DEFAULT_RETRY = {"max_attempts": 2, "interval_ms": 800, "backoff": "linear"}
DEFAULT_ON_FAIL = {
    "screenshot": True,
    "save_dom": True,
    "save_trace": True,
    "write_back_status": "manual_review",
    "stop_flow": True,
}


@dataclass
class RuntimeRisk:
    level: str = "pass"
    types: list[str] = field(default_factory=list)
    should_stop: bool = False
    message: str = ""
    evidence: list[str] = field(default_factory=list)
    recommended_action: str = "continue"

    def to_dict(self) -> dict[str, Any]:
        return {
            "level": self.level,
            "types": self.types,
            "should_stop": self.should_stop,
            "message": self.message,
            "evidence": self.evidence,
            "recommended_action": self.recommended_action,
        }


def _lower_text(*parts: Any) -> str:
    return "\n".join(str(part or "") for part in parts).lower()


def classify_runtime_risk(
    *,
    url: str = "",
    html: str = "",
    network_summary: list[dict[str, Any]] | None = None,
    console_errors: list[dict[str, Any]] | None = None,
) -> RuntimeRisk:
    text = _lower_text(url, html, network_summary or [], console_errors or [])
    types: list[str] = []
    evidence: list[str] = []

    if any(marker in text for marker in ("captcha", "verify you are human", "human verification", "slider", "人机", "验证码", "滑块")):
        types.append("challenge_or_captcha")
        evidence.append("challenge/captcha marker found")
    if any(marker in text for marker in ("login", "signin", "sign in", "登录", "请先登录")):
        types.append("login_required")
        evidence.append("login marker found")
    if any(marker in text for marker in ("429", "too many requests", "rate limit", "频繁", "限流")):
        types.append("rate_limited")
        evidence.append("rate limit marker found")
    if any(marker in text for marker in ("403", "access denied", "forbidden", "访问受限", "无权限")):
        types.append("access_blocked")
        evidence.append("access block marker found")

    if any(marker in text for marker in ("modal", "dialog", "popup", "overlay", "浮层", "弹窗", "遮罩")):
        types.append("popup_overlay")
        evidence.append("popup/overlay marker found")

    if not types:
        return RuntimeRisk()

    return RuntimeRisk(
        level="manual_review",
        types=types,
        should_stop=True,
        message="Runtime risk detected: " + ", ".join(types),
        evidence=evidence,
        recommended_action="stop_and_writeback_manual_review",
    )


class WebRunOptimizer:
    """Single production optimization pass for datasource -> Playwright -> writeback runs."""

    def __init__(self, *, step_pace_ms: int = DEFAULT_STEP_PACE_MS) -> None:
        self.step_pace_ms = max(0, int(step_pace_ms))

    def optimize_steps(self, steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [self.optimize_step(step) for step in steps]

    def optimize_step(self, step: dict[str, Any]) -> dict[str, Any]:
        optimized = deepcopy(step)
        action = str(optimized.get("action") or optimized.get("type") or "")
        target = optimized.get("target", {})
        locator_value = ""
        if isinstance(target, dict):
            locator_value = str(target.get("locator_value") or "")
        else:
            locator_value = str(target or "")

        if not optimized.get("wait_before"):
            optimized["wait_before"] = {
                "type": "dom_ready" if action in {"open", "navigate"} else "element_visible",
                "timeout_ms": 15000,
                "poll_interval_ms": 500,
            }

        if action in {"fill", "input", "select", "upload", "upload_file"} and not optimized.get("verify_after"):
            optimized["verify_after"] = {
                "target": locator_value,
                "value": optimized.get("value", ""),
                "type": "field_value_equals" if action in {"fill", "input", "select"} else "visible",
            }

        retry = optimized.get("retry") if isinstance(optimized.get("retry"), dict) else {}
        merged_retry = dict(DEFAULT_RETRY)
        merged_retry.update(retry)
        optimized["retry"] = merged_retry

        on_fail = optimized.get("on_fail") if isinstance(optimized.get("on_fail"), dict) else {}
        merged_on_fail = dict(DEFAULT_ON_FAIL)
        merged_on_fail.update(on_fail)
        optimized["on_fail"] = merged_on_fail

        optimized.setdefault("pace_after_ms", self.step_pace_ms)
        optimized.setdefault("runtime_risk_policy", "stop_and_writeback_manual_review")
        return optimized
