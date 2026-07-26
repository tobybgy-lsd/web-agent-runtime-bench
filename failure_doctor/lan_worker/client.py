from __future__ import annotations

import hashlib
import importlib
import json
import os
import platform
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen


Executor = Callable[["WorkerContext", dict[str, Any], dict[str, Any]], dict[str, Any] | None]


class WorkerClientError(RuntimeError):
    pass


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _write_private_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(temporary, 0o600)
    except OSError:
        pass
    temporary.replace(path)


def load_executor(spec: str) -> tuple[str, Executor]:
    task_type, separator, target = spec.partition("=")
    module_name, colon, function_name = target.partition(":")
    if not separator or not task_type.strip() or not colon or not module_name or not function_name:
        raise WorkerClientError("Executor must use task_type=module:function")
    function = getattr(importlib.import_module(module_name), function_name, None)
    if not callable(function):
        raise WorkerClientError(f"Executor is not callable: {target}")
    return task_type.strip(), function


@dataclass
class WorkerContext:
    client: "LanWorkerClient"
    lease_id: str
    fence_token: int
    _log_seq: int = 0
    task_id: str = "task"
    attempt: int = 1
    _stop_event: threading.Event = field(default_factory=threading.Event, repr=False)
    _stop_reason: str = ""

    @property
    def stop_requested(self) -> bool:
        return self._stop_event.is_set()

    @property
    def stop_reason(self) -> str:
        return self._stop_reason

    def request_stop(self, reason: str) -> None:
        self._stop_reason = reason
        self._stop_event.set()

    def log(self, message: str, *, level: str = "info", step_id: str = "") -> None:
        self._log_seq += 1
        self.client._post(
            f"/api/worker/v1/leases/{self.lease_id}/logs",
            {
                "fence_token": self.fence_token,
                "entries": [{
                    "seq": self._log_seq,
                    "time": _utc_now(),
                    "level": level,
                    "step_id": step_id,
                    "message": message,
                }],
            },
        )

    def checkpoint(
        self,
        cursor: int,
        *,
        step_id: str = "",
        completed_steps: list[str] | None = None,
        resume_data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return self.client._post(
            f"/api/worker/v1/leases/{self.lease_id}/checkpoint",
            {
                "fence_token": self.fence_token,
                "checkpoint": {
                    "cursor": cursor,
                    "step_id": step_id,
                    "completed_steps": completed_steps or [],
                    "resume_data": resume_data or {},
                },
            },
        )


class LanWorkerClient:
    def __init__(self, state_path: str | Path, *, timeout_seconds: int = 30) -> None:
        self.state_path = Path(state_path).expanduser().resolve()
        self.timeout_seconds = max(3, int(timeout_seconds))
        self.state = self._load_state()
        self.server = str(self.state.get("server") or "").rstrip("/")
        self.worker_id = str(self.state.get("worker_id") or "")
        self.worker_token = str(self.state.get("worker_token") or "")
        self.capabilities = self.state.get("capabilities") if isinstance(self.state.get("capabilities"), dict) else {}
        if not self.server or not self.worker_id or not self.worker_token:
            raise WorkerClientError("Worker is not registered; run failure-doctor worker register first")
        self._validate_server(self.server, allow_insecure=bool(self.state.get("allow_insecure")))

    @classmethod
    def register(
        cls,
        *,
        server: str,
        pairing_code: str,
        name: str,
        state_path: str | Path,
        capabilities: dict[str, Any],
        allow_insecure: bool = False,
    ) -> "LanWorkerClient":
        normalized = server.rstrip("/")
        cls._validate_server(normalized, allow_insecure=allow_insecure)
        payload = cls._request(
            normalized,
            "/api/worker/v1/register",
            {
                "pairing_code": pairing_code,
                "name": name,
                "capabilities": capabilities,
                "runtime": cls.runtime_info(),
            },
            token="",
            timeout_seconds=30,
        )
        state = {
            "server": normalized,
            "worker_id": payload["worker_id"],
            "worker_token": payload["worker_token"],
            "capabilities": capabilities,
            "allow_insecure": bool(allow_insecure),
            "registered_at": payload.get("registered_at", _utc_now()),
        }
        _write_private_json(Path(state_path).expanduser().resolve(), state)
        return cls(state_path)

    @staticmethod
    def runtime_info() -> dict[str, Any]:
        return {
            "hostname": platform.node(),
            "platform": platform.platform(),
            "python": platform.python_version(),
            "pid": os.getpid(),
        }

    @staticmethod
    def _validate_server(server: str, *, allow_insecure: bool) -> None:
        parsed = urlparse(server)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise WorkerClientError("Server must be an http(s) URL")
        local = parsed.hostname in {"127.0.0.1", "localhost", "::1"}
        if parsed.scheme != "https" and not local and not allow_insecure:
            raise WorkerClientError("Plain HTTP over LAN requires explicit --allow-insecure")

    def _load_state(self) -> dict[str, Any]:
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise WorkerClientError(f"Cannot read worker state: {self.state_path}") from exc

    @classmethod
    def _request(
        cls,
        server: str,
        route: str,
        payload: dict[str, Any],
        *,
        token: str,
        timeout_seconds: int,
    ) -> dict[str, Any]:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        request = Request(
            f"{server}{route}",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urlopen(request, timeout=timeout_seconds) as response:  # noqa: S310 - URL is operator configured
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            try:
                message = json.loads(detail).get("error", detail)
            except json.JSONDecodeError:
                message = detail
            raise WorkerClientError(f"Controller returned HTTP {exc.code}: {message}") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise WorkerClientError(f"Controller request failed: {exc}") from exc

    def _post(self, route: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request(
            self.server,
            route,
            payload,
            token=self.worker_token,
            timeout_seconds=self.timeout_seconds,
        )

    def doctor(self) -> dict[str, Any]:
        return self._post(
            "/api/worker/v1/heartbeat",
            {"capabilities": self.capabilities, "runtime": self.runtime_info()},
        )

    def _upload_evidence(self, lease: dict[str, Any], paths: list[str]) -> None:
        files: list[tuple[Path, bytes, str, int]] = []
        names: set[str] = set()
        for raw_path in paths:
            path = Path(raw_path).expanduser().resolve()
            if not path.is_file():
                raise WorkerClientError(f"Evidence file does not exist: {path}")
            if path.name in names:
                raise WorkerClientError(f"Evidence basenames must be unique: {path.name}")
            names.add(path.name)
            data = path.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            chunk_count = max(1, (len(data) + (1024 * 1024) - 1) // (1024 * 1024))
            files.append((path, data, digest, chunk_count))
        self._post(
            f"/api/worker/v1/leases/{lease['lease_id']}/evidence/manifest",
            {
                "fence_token": lease["fence_token"],
                "files": [{
                    "name": path.name,
                    "size": len(data),
                    "sha256": digest,
                    "total_chunks": count,
                } for path, data, digest, count in files],
            },
        )
        import base64

        for path, data, _digest, count in files:
            for index in range(count):
                chunk = data[index * 1024 * 1024:(index + 1) * 1024 * 1024]
                self._post(
                    f"/api/worker/v1/leases/{lease['lease_id']}/evidence/chunk",
                    {
                        "fence_token": lease["fence_token"],
                        "name": path.name,
                        "chunk_index": index,
                        "chunk_sha256": hashlib.sha256(chunk).hexdigest(),
                        "data_base64": base64.b64encode(chunk).decode("ascii"),
                    },
                )

    def run_once(self, executors: dict[str, Executor], *, lease_ttl_seconds: int = 30) -> bool:
        self.doctor()
        acquired = self._post("/api/worker/v1/leases/acquire", {"ttl_seconds": lease_ttl_seconds})
        lease = acquired.get("lease")
        task = acquired.get("task")
        if not lease or not task:
            return False
        task_type = str(task.get("task_type") or "")
        executor = executors.get(task_type)
        context = WorkerContext(
            self,
            lease["lease_id"],
            int(lease["fence_token"]),
            int(lease.get("last_log_seq") or 0),
            str(task.get("task_id") or "task"),
            int(task.get("attempt") or lease.get("attempt") or 1),
        )
        if executor is None:
            self._post(
                f"/api/worker/v1/leases/{lease['lease_id']}/complete",
                {
                    "fence_token": lease["fence_token"],
                    "outcome": "failure",
                    "retryable": False,
                    "error": f"No local executor is configured for task type {task_type}",
                },
            )
            return True
        stop_renew = threading.Event()
        renew_error: list[Exception] = []

        def renew_loop() -> None:
            interval = max(1, int(lease_ttl_seconds) // 3)
            while not stop_renew.wait(interval):
                try:
                    self._post(
                        f"/api/worker/v1/leases/{lease['lease_id']}/renew",
                        {"fence_token": lease["fence_token"], "ttl_seconds": lease_ttl_seconds},
                    )
                except Exception as exc:  # stored and surfaced after executor returns
                    renew_error.append(exc)
                    context.request_stop("lease_renewal_failed")
                    stop_renew.set()

        renew_thread = threading.Thread(
            target=renew_loop,
            name="lan-worker-lease-renew",
            daemon=True,
        )
        renew_thread.start()
        try:
            context.log(f"Starting local executor for {task_type}")
            result = executor(
                context,
                dict(task.get("payload") or {}),
                dict(task.get("checkpoint") or {}),
            ) or {}
            if renew_error:
                raise WorkerClientError(f"Lease renewal failed: {renew_error[-1]}")
            evidence_paths = [str(item) for item in result.get("evidence_paths", [])]
            if evidence_paths:
                self._upload_evidence(lease, evidence_paths)
            self._post(
                f"/api/worker/v1/leases/{lease['lease_id']}/complete",
                {
                    "fence_token": lease["fence_token"],
                    "outcome": str(result.get("outcome") or "success"),
                    "retryable": bool(result.get("retryable", False)),
                    "success_contract": result.get("success_contract") or {"passed": False},
                    "result": result.get("result") or {},
                    "error": str(result.get("error") or ""),
                },
            )
        except Exception as exc:
            try:
                self._post(
                    f"/api/worker/v1/leases/{lease['lease_id']}/complete",
                    {
                        "fence_token": lease["fence_token"],
                        "outcome": "failure",
                        "retryable": True,
                        "error": str(exc),
                    },
                )
            except WorkerClientError:
                pass
            if isinstance(exc, WorkerClientError):
                raise
            raise WorkerClientError(f"Executor failed: {exc}") from exc
        finally:
            stop_renew.set()
            renew_thread.join(timeout=2)
        return True

    def run_forever(
        self,
        executors: dict[str, Executor],
        *,
        poll_interval_seconds: float = 3.0,
        lease_ttl_seconds: int = 30,
    ) -> None:
        while True:
            try:
                worked = self.run_once(executors, lease_ttl_seconds=lease_ttl_seconds)
            except WorkerClientError as exc:
                print(f"Worker cycle failed: {exc}", file=sys.stderr)
                worked = False
            if not worked:
                time.sleep(max(0.2, poll_interval_seconds))
