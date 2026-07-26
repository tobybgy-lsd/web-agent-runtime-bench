from __future__ import annotations

import importlib.util
import os
import shutil
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class BrowserBackendStatus:
    backend_id: str
    display_name: str
    available: bool
    reason: str
    command: str = ""
    capabilities: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["capabilities"] = list(self.capabilities)
        return payload


def _python_module_available(module_name: str) -> bool:
    try:
        return importlib.util.find_spec(module_name) is not None
    except (ImportError, ModuleNotFoundError, ValueError):
        return False


def resolve_cli_command(command: str) -> str:
    resolved = shutil.which(command)
    if resolved:
        return resolved
    roots = [os.environ.get("UV_TOOL_BIN_DIR", ""), str(Path.home() / ".local" / "bin")]
    suffixes = (".exe", ".cmd", ".bat", "") if os.name == "nt" else ("",)
    for root in roots:
        if not root:
            continue
        for suffix in suffixes:
            candidate = Path(root).expanduser() / f"{command}{suffix}"
            if candidate.is_file():
                return str(candidate.resolve())
    return ""


def _cli_backend(
    backend_id: str,
    display_name: str,
    command: str,
    capabilities: tuple[str, ...],
) -> BrowserBackendStatus:
    resolved = resolve_cli_command(command)
    return BrowserBackendStatus(
        backend_id=backend_id,
        display_name=display_name,
        available=bool(resolved),
        reason="CLI detected" if resolved else f"{command} CLI not found",
        command=resolved or command,
        capabilities=capabilities,
    )


def detect_browser_backends() -> list[BrowserBackendStatus]:
    """Report locally usable browser runtimes without starting a browser or network call."""
    playwright_available = _python_module_available("playwright.sync_api")
    return [
        BrowserBackendStatus(
            backend_id="playwright",
            display_name="Playwright",
            available=playwright_available,
            reason="Python package detected" if playwright_available else "playwright package not found",
            capabilities=(
                "deterministic_replay",
                "trace_evidence",
                "storage_state",
                "headless",
            ),
        ),
        _cli_backend(
            "browseract",
            "BrowserAct",
            "browser-act",
            (
                "local_chrome_session",
                "semantic_snapshot",
                "isolated_sessions",
                "human_handoff",
            ),
        ),
        _cli_backend(
            "ego_browser",
            "Ego Browser",
            "ego-browser",
            (
                "logged_in_browser_session",
                "semantic_snapshot",
                "isolated_spaces",
                "batched_page_actions",
            ),
        ),
    ]


def browser_backend_status_payload() -> dict[str, Any]:
    backends = [item.to_dict() for item in detect_browser_backends()]
    available = [item["backend_id"] for item in backends if item["available"]]
    operational = ["playwright"] if "playwright" in available else []
    for item in backends:
        if item["backend_id"] != "browseract" or not item["available"]:
            continue
        try:
            from .browseract_adapter import BrowserActAdapter

            runtime = BrowserActAdapter(timeout_seconds=30).diagnose().to_dict()
        except Exception as exc:
            runtime = {
                "installed": True,
                "skill_ready": False,
                "configured": False,
                "operational": False,
                "browser_count": 0,
                "active_session_count": 0,
                "reason": f"Probe failed: {type(exc).__name__}",
            }
        item["runtime"] = runtime
        item["reason"] = runtime["reason"]
        if runtime.get("operational"):
            operational.append("browseract")
    return {
        "status": "ok",
        "default_backend": "playwright" if "playwright" in available else "",
        "available_backends": available,
        "operational_backends": operational,
        "backends": backends,
    }
