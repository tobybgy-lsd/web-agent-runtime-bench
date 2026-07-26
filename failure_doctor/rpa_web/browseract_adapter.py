from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Sequence
from urllib.parse import urlsplit

from .browser_backends import resolve_cli_command


_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_DEFAULT_SKILL_VERSION = "2.0.2"


class BrowserActError(RuntimeError):
    """Base error for the optional BrowserAct command adapter."""


class BrowserActUnavailableError(BrowserActError):
    """Raised when the BrowserAct CLI is not installed locally."""


@dataclass(frozen=True)
class BrowserActCommandResult:
    operation: str
    session: str
    returncode: int
    stdout: str
    stderr: str
    duration_ms: int
    evidence_path: str = ""

    @property
    def command_succeeded(self) -> bool:
        return self.returncode == 0

    def to_dict(self, *, include_output: bool = False) -> dict[str, Any]:
        payload = asdict(self)
        payload["command_succeeded"] = self.command_succeeded
        if not include_output:
            payload.pop("stdout", None)
            payload.pop("stderr", None)
        return payload


@dataclass(frozen=True)
class BrowserActCapabilityReport:
    installed: bool
    skill_ready: bool
    configured: bool
    operational: bool
    cli_version: str
    skill_version: str
    browser_count: int
    active_session_count: int
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class BrowserActAdapter:
    """Safe subprocess boundary for an optional locally installed BrowserAct CLI.

    A zero exit code only means that BrowserAct accepted and completed the command.
    Business success must still be verified by the flow's own success contract.
    """

    def __init__(
        self,
        *,
        command: str = "browser-act",
        timeout_seconds: int = 60,
        evidence_root: Path | str | None = None,
        skill_version: str | None = None,
    ) -> None:
        resolved = resolve_cli_command(command)
        if not resolved:
            raise BrowserActUnavailableError(f"{command} CLI not found")
        self.command = resolved
        self.timeout_seconds = max(1, int(timeout_seconds))
        self.evidence_root = Path(evidence_root).expanduser().resolve() if evidence_root else None
        self.skill_version = str(
            skill_version or os.environ.get("BROWSERACT_SKILL_VERSION") or _DEFAULT_SKILL_VERSION
        ).strip()
        if not re.fullmatch(r"\d+\.\d+\.\d+", self.skill_version):
            raise BrowserActError("BrowserAct skill version must use semantic version format")
        self._skill_ready = False

    @staticmethod
    def _safe_id(value: str, label: str) -> str:
        normalized = str(value or "").strip()
        if not _SAFE_ID.fullmatch(normalized):
            raise BrowserActError(f"Invalid {label}; use 1-64 letters, digits, dot, underscore, or dash")
        return normalized

    @staticmethod
    def _safe_url(value: str) -> str:
        normalized = str(value or "").strip()
        parsed = urlsplit(normalized)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise BrowserActError("BrowserAct URL must be an absolute http(s) URL")
        return normalized

    @staticmethod
    def _output_digest(value: str) -> str:
        return hashlib.sha256(value.encode("utf-8", errors="replace")).hexdigest()

    def _write_evidence(
        self,
        *,
        operation: str,
        session: str,
        returncode: int,
        stdout: str,
        stderr: str,
        duration_ms: int,
        metadata: dict[str, Any] | None,
    ) -> str:
        if self.evidence_root is None:
            return ""
        self.evidence_root.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        suffix = time.time_ns() % 1_000_000
        path = self.evidence_root / f"browseract-{stamp}-{suffix:06d}.json"
        payload = {
            "schema_version": "browseract-command-evidence/v1",
            "backend": "browseract",
            "operation": operation,
            "session": session,
            "command_succeeded": returncode == 0,
            "returncode": returncode,
            "duration_ms": duration_ms,
            "stdout_chars": len(stdout),
            "stdout_sha256": self._output_digest(stdout),
            "stderr_chars": len(stderr),
            "stderr_sha256": self._output_digest(stderr),
            "metadata": metadata or {},
            "business_success": "not_evaluated",
        }
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return str(path)

    def _run(
        self,
        operation: str,
        args: Sequence[str],
        *,
        session: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> BrowserActCommandResult:
        started = time.monotonic()
        try:
            completed = subprocess.run(
                [self.command, *args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise BrowserActError(
                f"BrowserAct {operation} timed out after {self.timeout_seconds}s"
            ) from exc
        duration_ms = int((time.monotonic() - started) * 1000)
        evidence_path = self._write_evidence(
            operation=operation,
            session=session,
            returncode=completed.returncode,
            stdout=completed.stdout or "",
            stderr=completed.stderr or "",
            duration_ms=duration_ms,
            metadata=metadata,
        )
        return BrowserActCommandResult(
            operation=operation,
            session=session,
            returncode=completed.returncode,
            stdout=completed.stdout or "",
            stderr=completed.stderr or "",
            duration_ms=duration_ms,
            evidence_path=evidence_path,
        )

    def _ensure_skill_handshake(self) -> BrowserActCommandResult | None:
        if self._skill_ready:
            return None
        result = self._run(
            "skill_handshake",
            ["get-skills", "core", "--skill-version", self.skill_version],
            metadata={"skill_version": self.skill_version},
        )
        if result.command_succeeded:
            self._skill_ready = True
            return None
        return result

    def _run_ready(
        self,
        operation: str,
        args: Sequence[str],
        *,
        session: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> BrowserActCommandResult:
        handshake_failure = self._ensure_skill_handshake()
        if handshake_failure is not None:
            return handshake_failure
        return self._run(
            operation,
            args,
            session=session,
            metadata=metadata,
        )

    def check_ready(self) -> BrowserActCommandResult:
        return self._run_ready("check_ready", ["browser", "list"])

    @staticmethod
    def _json_object(result: BrowserActCommandResult) -> dict[str, Any]:
        if not result.command_succeeded:
            return {}
        try:
            payload = json.loads(result.stdout)
        except (TypeError, ValueError):
            return {}
        return payload if isinstance(payload, dict) else {}

    def diagnose(self) -> BrowserActCapabilityReport:
        handshake_failure = self._ensure_skill_handshake()
        if handshake_failure is not None:
            reason = (handshake_failure.stderr or handshake_failure.stdout or "skill handshake failed").strip()
            return BrowserActCapabilityReport(
                installed=True,
                skill_ready=False,
                configured=False,
                operational=False,
                cli_version="",
                skill_version=self.skill_version,
                browser_count=0,
                active_session_count=0,
                reason=reason,
            )

        version_result = self._run("cli_version", ["--version"])
        browsers_result = self._run("browser_inventory", ["--format", "json", "browser", "list"])
        sessions_result = self._run("session_inventory", ["--format", "json", "session", "list"])
        browsers_payload = self._json_object(browsers_result)
        sessions_payload = self._json_object(sessions_result)
        inventory_ready = browsers_result.command_succeeded and bool(browsers_payload.get("ok"))
        sessions_ready = sessions_result.command_succeeded and bool(sessions_payload.get("ok"))
        browser_count = max(0, int(browsers_payload.get("total", 0) or 0)) if inventory_ready else 0
        sessions = sessions_payload.get("sessions", []) if sessions_ready else []
        active_session_count = len(sessions) if isinstance(sessions, list) else 0
        configured = browser_count > 0
        ready = inventory_ready and sessions_ready
        if not ready:
            reason = "BrowserAct inventory probe failed"
        elif not configured:
            reason = "CLI ready; no browser configured"
        else:
            reason = "CLI ready; browser configured"
        version_text = version_result.stdout.strip() if version_result.command_succeeded else ""
        return BrowserActCapabilityReport(
            installed=True,
            skill_ready=ready,
            configured=configured,
            operational=ready and configured,
            cli_version=version_text.removeprefix("browser-act "),
            skill_version=self.skill_version,
            browser_count=browser_count,
            active_session_count=active_session_count,
            reason=reason,
        )

    def open_session(self, session: str, browser_id: str, url: str) -> BrowserActCommandResult:
        safe_session = self._safe_id(session, "session")
        safe_browser = self._safe_id(browser_id, "browser ID")
        safe_url = self._safe_url(url)
        parsed = urlsplit(safe_url)
        return self._run_ready(
            "open_session",
            ["--session", safe_session, "browser", "open", safe_browser, safe_url],
            session=safe_session,
            metadata={"browser_id": safe_browser, "url_origin": f"{parsed.scheme}://{parsed.netloc}"},
        )

    def state(self, session: str) -> BrowserActCommandResult:
        safe_session = self._safe_id(session, "session")
        return self._run_ready("state", ["--session", safe_session, "state"], session=safe_session)

    def navigate(self, session: str, url: str) -> BrowserActCommandResult:
        safe_session = self._safe_id(session, "session")
        safe_url = self._safe_url(url)
        parsed = urlsplit(safe_url)
        return self._run_ready(
            "navigate",
            ["--session", safe_session, "navigate", safe_url],
            session=safe_session,
            metadata={"url_origin": f"{parsed.scheme}://{parsed.netloc}"},
        )

    def screenshot(
        self,
        session: str,
        output_path: Path | str,
        *,
        full: bool = False,
    ) -> BrowserActCommandResult:
        safe_session = self._safe_id(session, "session")
        path = Path(output_path).expanduser().resolve()
        if path.suffix.lower() != ".png":
            raise BrowserActError("BrowserAct screenshots must use a .png path")
        path.parent.mkdir(parents=True, exist_ok=True)
        args = ["--session", safe_session, "screenshot", str(path)]
        if full:
            args.append("--full")
        return self._run_ready(
            "screenshot",
            args,
            session=safe_session,
            metadata={"output_name": path.name, "full": bool(full)},
        )

    def click(self, session: str, index: int) -> BrowserActCommandResult:
        safe_session = self._safe_id(session, "session")
        safe_index = int(index)
        if safe_index < 0:
            raise BrowserActError("BrowserAct element index must be non-negative")
        return self._run_ready(
            "click",
            ["--session", safe_session, "click", str(safe_index)],
            session=safe_session,
            metadata={"element_index": safe_index},
        )

    def input(self, session: str, index: int, value: str) -> BrowserActCommandResult:
        safe_session = self._safe_id(session, "session")
        safe_index = int(index)
        if safe_index < 0:
            raise BrowserActError("BrowserAct element index must be non-negative")
        text = str(value)
        return self._run_ready(
            "input",
            ["--session", safe_session, "input", str(safe_index), text],
            session=safe_session,
            metadata={"element_index": safe_index, "value_chars": len(text)},
        )

    def wait_stable(self, session: str) -> BrowserActCommandResult:
        safe_session = self._safe_id(session, "session")
        return self._run_ready(
            "wait_stable",
            ["--session", safe_session, "wait", "stable"],
            session=safe_session,
        )

    def close_session(self, session: str) -> BrowserActCommandResult:
        safe_session = self._safe_id(session, "session")
        return self._run_ready(
            "close_session",
            ["session", "close", safe_session],
            session=safe_session,
        )
