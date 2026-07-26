from __future__ import annotations

import importlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .adapter_sdk import (
    AdapterFactory,
    AdapterValidationContext,
    DoctorCheck,
    RpaAdapter,
    build_adapter_executor,
)
from .client import Executor, WorkerClientError


@dataclass(frozen=True)
class AdapterDefinition:
    task_type: str
    factory_spec: str
    work_directory: Path
    evidence_root: Path
    settings: dict[str, Any]
    secret_env: dict[str, str]
    required_files: tuple[Path, ...]
    required_env: tuple[str, ...]
    poll_interval_seconds: float


@dataclass(frozen=True)
class WorkerConfiguration:
    path: Path
    state_file: Path
    poll_interval_seconds: float
    lease_ttl_seconds: int
    adapters: tuple[AdapterDefinition, ...]


def load_worker_configuration(path: str | Path) -> WorkerConfiguration:
    config_path = Path(path).expanduser().resolve()
    try:
        payload = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise WorkerClientError(f"Cannot read worker configuration: {config_path}") from exc
    if not isinstance(payload, dict):
        raise WorkerClientError("Worker configuration root must be an object")
    if payload.get("schema_version") != 1:
        raise WorkerClientError("Worker configuration schema_version must be 1")
    worker = payload.get("worker")
    adapters = payload.get("adapters")
    if not isinstance(worker, dict) or not isinstance(adapters, list) or not adapters:
        raise WorkerClientError("Worker configuration requires worker and non-empty adapters")
    base = config_path.parent
    state_file = _resolve_path(base, worker.get("state_file") or ".failure-doctor-worker.json")
    default_evidence = _resolve_path(base, worker.get("evidence_root") or "evidence")
    definitions: list[AdapterDefinition] = []
    seen: set[str] = set()
    for index, raw in enumerate(adapters):
        if not isinstance(raw, dict):
            raise WorkerClientError(f"Adapter {index} must be an object")
        if "enabled" in raw and not isinstance(raw["enabled"], bool):
            raise WorkerClientError(f"Adapter {index} enabled must be boolean")
        if raw.get("enabled", True) is False:
            continue
        task_type = str(raw.get("task_type") or "").strip()
        factory_spec = str(raw.get("factory") or "").strip()
        if not task_type or not factory_spec:
            raise WorkerClientError(f"Adapter {index} requires task_type and factory")
        if task_type in seen:
            raise WorkerClientError(f"Duplicate adapter task_type: {task_type}")
        seen.add(task_type)
        work_directory = _resolve_path(base, raw.get("work_directory") or ".")
        evidence_root = _resolve_path(
            base,
            raw.get("evidence_root") or default_evidence / task_type,
        )
        required_files = tuple(
            _resolve_path(work_directory, item) for item in _string_list(raw.get("required_files"))
        )
        required_env = tuple(_string_list(raw.get("required_env")))
        secret_env = raw.get("secret_env") or {}
        settings = raw.get("settings") or {}
        if not isinstance(secret_env, dict) or not all(
            isinstance(key, str) and isinstance(value, str) for key, value in secret_env.items()
        ):
            raise WorkerClientError(f"Adapter {task_type} secret_env must map aliases to env names")
        if not isinstance(settings, dict):
            raise WorkerClientError(f"Adapter {task_type} settings must be an object")
        sensitive_keys = _sensitive_setting_keys(settings)
        if sensitive_keys:
            raise WorkerClientError(
                f"Adapter {task_type} settings contains secret-like keys; use secret_env: "
                + ", ".join(sensitive_keys)
            )
        definitions.append(AdapterDefinition(
            task_type=task_type,
            factory_spec=factory_spec,
            work_directory=work_directory,
            evidence_root=evidence_root,
            settings=settings,
            secret_env=secret_env,
            required_files=required_files,
            required_env=required_env,
            poll_interval_seconds=_positive_float(
                raw.get("poll_interval_seconds", 1.0),
                f"Adapter {task_type} poll_interval_seconds",
                minimum=0.05,
            ),
        ))
    if not definitions:
        raise WorkerClientError("Worker configuration has no enabled adapters")
    return WorkerConfiguration(
        path=config_path,
        state_file=state_file,
        poll_interval_seconds=_positive_float(
            worker.get("poll_interval_seconds", 3.0),
            "worker.poll_interval_seconds",
            minimum=0.2,
        ),
        lease_ttl_seconds=_positive_int(
            worker.get("lease_ttl_seconds", 30),
            "worker.lease_ttl_seconds",
            minimum=6,
        ),
        adapters=tuple(definitions),
    )


def configured_executors(config: WorkerConfiguration) -> dict[str, Executor]:
    executors: dict[str, Executor] = {}
    for definition in config.adapters:
        factory = load_adapter_factory(definition.factory_spec)
        executors[definition.task_type] = build_adapter_executor(
            task_type=definition.task_type,
            factory=factory,
            work_directory=definition.work_directory,
            evidence_root=definition.evidence_root,
            settings=definition.settings,
            secret_env=definition.secret_env,
            poll_interval_seconds=definition.poll_interval_seconds,
        )
    return executors


def doctor_configuration(config: WorkerConfiguration) -> list[DoctorCheck]:
    checks = [
        _directory_check("config_directory", config.path.parent),
        _directory_check("state_directory", config.state_file.parent),
    ]
    for definition in config.adapters:
        prefix = f"adapter:{definition.task_type}"
        checks.append(DoctorCheck(
            f"{prefix}:work_directory",
            definition.work_directory.is_dir(),
            str(definition.work_directory),
        ))
        checks.append(_directory_check(f"{prefix}:evidence_root", definition.evidence_root))
        missing_files = [str(path) for path in definition.required_files if not path.is_file()]
        checks.append(DoctorCheck(
            f"{prefix}:required_files",
            not missing_files,
            "all present" if not missing_files else "missing: " + ", ".join(missing_files),
        ))
        env_names = sorted(set(definition.required_env) | set(definition.secret_env.values()))
        missing_env = [name for name in env_names if not os.environ.get(name)]
        checks.append(DoctorCheck(
            f"{prefix}:required_env",
            not missing_env,
            "all present" if not missing_env else "missing: " + ", ".join(missing_env),
        ))
        try:
            factory = load_adapter_factory(definition.factory_spec)
            adapter = factory(dict(definition.settings))
            if not isinstance(adapter, RpaAdapter):
                raise WorkerClientError("factory did not return RpaAdapter")
            checks.append(DoctorCheck(f"{prefix}:factory", True, definition.factory_spec))
            validation = AdapterValidationContext(
                task_type=definition.task_type,
                work_directory=definition.work_directory,
                evidence_root=definition.evidence_root,
                settings=dict(definition.settings),
                required_files=definition.required_files,
                required_env=definition.required_env,
            )
            adapter_checks = adapter.doctor(validation)
            if not isinstance(adapter_checks, list) or not all(
                isinstance(check, DoctorCheck) for check in adapter_checks
            ):
                raise WorkerClientError("adapter doctor must return list[DoctorCheck]")
            checks.extend(adapter_checks)
        except Exception as exc:
            checks.append(DoctorCheck(f"{prefix}:factory", False, str(exc)))
    return checks


def load_adapter_factory(spec: str) -> AdapterFactory:
    module_name, separator, name = spec.partition(":")
    if not separator or not module_name or not name:
        raise WorkerClientError("Adapter factory must use module:function")
    factory = getattr(importlib.import_module(module_name), name, None)
    if not callable(factory):
        raise WorkerClientError(f"Adapter factory is not callable: {spec}")
    return factory


def _resolve_path(base: Path, value: Any) -> Path:
    path = Path(str(value)).expanduser()
    return (path if path.is_absolute() else base / path).resolve()


def _string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
        raise WorkerClientError("Expected a list of non-empty strings")
    return value


def _directory_check(name: str, path: Path) -> DoctorCheck:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".failure-doctor-write-check"
        probe.write_text("ok", encoding="ascii")
        probe.unlink()
        return DoctorCheck(name, True, str(path))
    except OSError as exc:
        return DoctorCheck(name, False, f"{path}: {exc}")


def _sensitive_setting_keys(value: Any, prefix: str = "settings") -> list[str]:
    sensitive = {"password", "token", "secret", "cookie", "credential", "api_key", "app_secret"}
    found: list[str] = []
    if isinstance(value, dict):
        for key, nested in value.items():
            path = f"{prefix}.{key}"
            if str(key).lower() in sensitive:
                found.append(path)
            found.extend(_sensitive_setting_keys(nested, path))
    elif isinstance(value, list):
        for index, nested in enumerate(value):
            found.extend(_sensitive_setting_keys(nested, f"{prefix}[{index}]"))
    return found


def _positive_float(value: Any, name: str, *, minimum: float) -> float:
    if isinstance(value, bool):
        raise WorkerClientError(f"{name} must be a number")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise WorkerClientError(f"{name} must be a number") from exc
    if number < minimum:
        raise WorkerClientError(f"{name} must be at least {minimum}")
    return number


def _positive_int(value: Any, name: str, *, minimum: int) -> int:
    if isinstance(value, bool):
        raise WorkerClientError(f"{name} must be an integer")
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise WorkerClientError(f"{name} must be an integer") from exc
    if number < minimum:
        raise WorkerClientError(f"{name} must be at least {minimum}")
    return number
