from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .client import Executor, WorkerClientError, WorkerContext


TERMINAL_STATUSES = {"succeeded", "failed", "manual_review"}


@dataclass(frozen=True)
class DoctorCheck:
    name: str
    passed: bool
    message: str

    def as_dict(self) -> dict[str, Any]:
        return {"name": self.name, "passed": self.passed, "message": self.message}


@dataclass(frozen=True)
class AdapterValidationContext:
    task_type: str
    work_directory: Path
    evidence_root: Path
    settings: dict[str, Any]
    required_files: tuple[Path, ...] = ()
    required_env: tuple[str, ...] = ()


@dataclass
class AdapterRunContext:
    worker: WorkerContext
    task_type: str
    payload: dict[str, Any]
    checkpoint: dict[str, Any]
    work_directory: Path
    evidence_directory: Path
    settings: dict[str, Any]
    secrets: dict[str, str] = field(repr=False)

    def log(self, message: str, *, level: str = "info", step_id: str = "") -> None:
        self.worker.log(message, level=level, step_id=step_id)

    def save_checkpoint(
        self,
        cursor: int,
        *,
        step_id: str = "",
        completed_steps: list[str] | None = None,
        resume_data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return self.worker.checkpoint(
            cursor,
            step_id=step_id,
            completed_steps=completed_steps,
            resume_data=resume_data,
        )


@dataclass(frozen=True)
class AdapterObservation:
    status: str
    healthy: bool = True
    cursor: int | None = None
    step_id: str = ""
    message: str = ""
    completed_steps: tuple[str, ...] = ()
    resume_data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class AdapterResult:
    outcome: str
    checks: dict[str, bool]
    retryable: bool = False
    result: dict[str, Any] = field(default_factory=dict)
    evidence_paths: tuple[str, ...] = ()
    error: str = ""


class RpaAdapter(ABC):
    """Lifecycle contract implemented by a local adapter around an existing RPA master."""

    def doctor(self, context: AdapterValidationContext) -> list[DoctorCheck]:
        return []

    @abstractmethod
    def start(self, context: AdapterRunContext) -> None:
        """Start the locally configured master process or in-process runner."""

    @abstractmethod
    def poll(self) -> AdapterObservation:
        """Return health and progress without claiming success prematurely."""

    @abstractmethod
    def stop(self, reason: str) -> None:
        """Request a graceful stop. Implementations may escalate after their own timeout."""

    @abstractmethod
    def result(self) -> AdapterResult:
        """Return the terminal outcome and explicit business success checks."""


AdapterFactory = Callable[[dict[str, Any]], RpaAdapter]


def build_adapter_executor(
    *,
    task_type: str,
    factory: AdapterFactory,
    work_directory: Path,
    evidence_root: Path,
    settings: dict[str, Any],
    secret_env: dict[str, str],
    poll_interval_seconds: float = 1.0,
) -> Executor:
    work_directory = work_directory.resolve()
    evidence_root = evidence_root.resolve()

    def execute(
        worker_context: WorkerContext,
        payload: dict[str, Any],
        checkpoint: dict[str, Any],
    ) -> dict[str, Any]:
        adapter = factory(dict(settings))
        if not isinstance(adapter, RpaAdapter):
            raise WorkerClientError(f"Adapter factory for {task_type} did not return RpaAdapter")
        run_name = f"{worker_context.task_id}-attempt-{worker_context.attempt}"
        evidence_directory = (evidence_root / run_name).resolve()
        if evidence_root not in evidence_directory.parents:
            raise WorkerClientError("Evidence directory escaped the configured root")
        evidence_directory.mkdir(parents=True, exist_ok=True)

        import os

        secrets: dict[str, str] = {}
        for alias, environment_name in secret_env.items():
            value = os.environ.get(environment_name)
            if value is None:
                raise WorkerClientError(
                    f"Required environment variable is missing: {environment_name}"
                )
            secrets[alias] = value
        context = AdapterRunContext(
            worker=worker_context,
            task_type=task_type,
            payload=payload,
            checkpoint=checkpoint,
            work_directory=work_directory,
            evidence_directory=evidence_directory,
            settings=dict(settings),
            secrets=secrets,
        )
        last_cursor = int(checkpoint.get("cursor") or 0)
        last_message: tuple[str, str] | None = None
        terminal_status = ""
        started = False
        try:
            adapter.start(context)
            started = True
            while True:
                if worker_context.stop_requested:
                    adapter.stop(worker_context.stop_reason or "worker_stop_requested")
                    started = False
                    raise WorkerClientError(
                        "Adapter stopped because "
                        f"{worker_context.stop_reason or 'worker requested stop'}"
                    )
                observation = adapter.poll()
                if observation.status not in TERMINAL_STATUSES | {"running"}:
                    raise WorkerClientError(
                        f"Adapter {task_type} returned unknown status: {observation.status}"
                    )
                if not observation.healthy and observation.status == "running":
                    raise WorkerClientError(f"Adapter {task_type} reported unhealthy while running")
                message_key = (observation.step_id, observation.message)
                if observation.message and message_key != last_message:
                    context.log(observation.message, step_id=observation.step_id)
                    last_message = message_key
                if observation.cursor is not None:
                    if observation.cursor < last_cursor:
                        raise WorkerClientError("Adapter checkpoint cursor moved backwards")
                    if observation.cursor > last_cursor:
                        context.save_checkpoint(
                            observation.cursor,
                            step_id=observation.step_id,
                            completed_steps=list(observation.completed_steps),
                            resume_data=observation.resume_data,
                        )
                        last_cursor = observation.cursor
                if observation.status in TERMINAL_STATUSES:
                    terminal_status = observation.status
                    break
                time.sleep(max(0.05, poll_interval_seconds))

            result = adapter.result()
            if result.outcome not in {"success", "failure", "manual_review"}:
                raise WorkerClientError(
                    f"Adapter {task_type} returned invalid outcome: {result.outcome}"
                )
            expected_status = {
                "success": "succeeded",
                "failure": "failed",
                "manual_review": "manual_review",
            }[result.outcome]
            if terminal_status != expected_status:
                raise WorkerClientError(
                    f"Adapter terminal status {terminal_status} conflicts with "
                    f"outcome {result.outcome}"
                )
            if not isinstance(result.checks, dict) or not all(
                isinstance(name, str) and name and isinstance(value, bool)
                for name, value in result.checks.items()
            ):
                raise WorkerClientError("Adapter success checks must map names to booleans")
            if not isinstance(result.result, dict):
                raise WorkerClientError("Adapter result payload must be an object")
            checks = dict(result.checks)
            passed = bool(checks) and all(checks.values()) and result.outcome == "success"
            if result.outcome == "success" and not passed:
                raise WorkerClientError("Adapter claimed success without non-empty passing checks")

            evidence_paths = _resolve_evidence_paths(evidence_directory, result.evidence_paths)
            return {
                "outcome": result.outcome,
                "retryable": result.retryable,
                "success_contract": {"passed": passed, "checks": checks},
                "result": result.result,
                "evidence_paths": [str(path) for path in evidence_paths],
                "error": result.error,
            }
        except BaseException:
            if started:
                try:
                    adapter.stop("worker_interrupted")
                except Exception:
                    pass
            raise

    return execute


def _resolve_evidence_paths(root: Path, declared: tuple[str, ...]) -> list[Path]:
    candidates = [Path(item) for item in declared]
    if not candidates:
        candidates = [path for path in root.rglob("*") if path.is_file()]
    resolved: list[Path] = []
    for candidate in candidates:
        path = candidate if candidate.is_absolute() else root / candidate
        path = path.resolve()
        if root != path and root not in path.parents:
            raise WorkerClientError(f"Evidence path is outside the task evidence directory: {path}")
        if not path.is_file():
            raise WorkerClientError(f"Evidence file does not exist: {path}")
        resolved.append(path)
    return sorted(set(resolved))
