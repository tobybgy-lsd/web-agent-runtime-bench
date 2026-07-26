from __future__ import annotations

import argparse
import json
import platform
from pathlib import Path
from typing import Any

from .client import LanWorkerClient, WorkerClientError, load_executor
from .config import (
    configured_executors,
    doctor_configuration,
    load_worker_configuration,
)


def add_worker_parser(subparsers: argparse._SubParsersAction) -> None:
    worker = subparsers.add_parser("worker", help="Run a paired LAN execution worker")
    commands = worker.add_subparsers(dest="worker_command")

    register = commands.add_parser("register", help="Pair this computer with a controller")
    register.add_argument("--server", required=True, help="Controller base URL")
    register.add_argument(
        "--pairing-code",
        required=True,
        help="Short-lived code created by the controller",
    )
    register.add_argument("--name", default=platform.node(), help="Worker display name")
    register.add_argument(
        "--state",
        default=".failure-doctor-worker.json",
        help="Private worker credential file",
    )
    register.add_argument(
        "--capability",
        action="append",
        default=[],
        help="Capability name or name=value",
    )
    register.add_argument(
        "--allow-insecure",
        action="store_true",
        help="Allow plain HTTP to a non-local controller",
    )

    doctor = commands.add_parser(
        "doctor",
        help=(
            "Validate adapter imports, local dependencies, directories, credentials, "
            "and connectivity"
        ),
    )
    doctor.add_argument(
        "--state",
        help="Worker credential file (defaults to configured state_file)",
    )
    doctor.add_argument("--config", help="Worker adapter configuration JSON")
    doctor.add_argument(
        "--offline",
        action="store_true",
        help="Validate only local adapter readiness without contacting the controller",
    )

    once = commands.add_parser("once", help="Acquire and execute at most one task")
    _add_run_arguments(once)

    run = commands.add_parser("run", help="Continuously acquire allowlisted tasks")
    _add_run_arguments(run)
    run.add_argument(
        "--poll-interval",
        type=float,
        help="Poll interval (defaults to configuration or 3)",
    )


def _add_run_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--state",
        help="Worker credential file (defaults to configured state_file)",
    )
    parser.add_argument("--config", help="Worker adapter configuration JSON")
    parser.add_argument(
        "--executor",
        action="append",
        default=[],
        help="Local allowlist entry: task_type=module:function",
    )
    parser.add_argument("--lease-ttl", type=int, help="Lease TTL (defaults to configuration or 30)")


def _parse_capabilities(values: list[str]) -> dict[str, Any]:
    capabilities: dict[str, Any] = {}
    for value in values:
        name, separator, raw = value.partition("=")
        name = name.strip()
        if not name:
            raise WorkerClientError("Capability name cannot be empty")
        if not separator:
            capabilities[name] = True
        elif raw.lower() in {"true", "false"}:
            capabilities[name] = raw.lower() == "true"
        else:
            capabilities[name] = raw
    return capabilities


def _executors(values: list[str]) -> dict[str, Any]:
    loaded = [load_executor(value) for value in values]
    if len({name for name, _function in loaded}) != len(loaded):
        raise WorkerClientError("Each task type may have only one executor")
    return dict(loaded)


def _runtime(args: argparse.Namespace) -> tuple[Path, dict[str, Any], int, float]:
    config = load_worker_configuration(args.config) if args.config else None
    executors = configured_executors(config) if config else {}
    direct = _executors(args.executor)
    duplicate = set(executors) & set(direct)
    if duplicate:
        raise WorkerClientError(
            "Task types are configured more than once: " + ", ".join(sorted(duplicate))
        )
    executors.update(direct)
    if not executors:
        raise WorkerClientError("Provide --config or at least one --executor allowlist entry")
    state = Path(args.state) if args.state else (
        config.state_file if config else Path(".failure-doctor-worker.json")
    )
    lease_ttl = args.lease_ttl or (config.lease_ttl_seconds if config else 30)
    poll_interval = getattr(args, "poll_interval", None)
    if poll_interval is None:
        poll_interval = config.poll_interval_seconds if config else 3.0
    return state, executors, lease_ttl, poll_interval


def _doctor(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    checks: list[dict[str, Any]] = []
    config = load_worker_configuration(args.config) if args.config else None
    if config:
        checks.extend(check.as_dict() for check in doctor_configuration(config))
    state = Path(args.state) if args.state else (
        config.state_file if config else Path(".failure-doctor-worker.json")
    )
    if not args.offline:
        try:
            heartbeat = LanWorkerClient(state).doctor()
            checks.append({
                "name": "controller_heartbeat",
                "passed": True,
                "message": str(heartbeat.get("status") or "ok"),
            })
        except WorkerClientError as exc:
            checks.append({"name": "controller_heartbeat", "passed": False, "message": str(exc)})
    if not checks:
        raise WorkerClientError(
            "Doctor requires --config, or controller checking without --offline"
        )
    ready = all(check["passed"] for check in checks)
    return {"status": "ready" if ready else "blocked", "checks": checks}, 0 if ready else 2


def handle_worker(args: argparse.Namespace) -> int:
    try:
        command = args.worker_command
        if command == "register":
            client = LanWorkerClient.register(
                server=args.server,
                pairing_code=args.pairing_code,
                name=args.name,
                state_path=Path(args.state),
                capabilities=_parse_capabilities(args.capability),
                allow_insecure=args.allow_insecure,
            )
            print(json.dumps(
                {"status": "registered", "worker_id": client.worker_id},
                ensure_ascii=False,
            ))
            return 0
        if command == "doctor":
            report, exit_code = _doctor(args)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return exit_code
        if command == "once":
            state, executors, lease_ttl, _poll_interval = _runtime(args)
            client = LanWorkerClient(state)
            worked = client.run_once(executors, lease_ttl_seconds=lease_ttl)
            print(json.dumps({"status": "completed" if worked else "idle"}, ensure_ascii=False))
            return 0
        if command == "run":
            state, executors, lease_ttl, poll_interval = _runtime(args)
            client = LanWorkerClient(state)
            client.run_forever(
                executors,
                poll_interval_seconds=poll_interval,
                lease_ttl_seconds=lease_ttl,
            )
            return 0
        raise WorkerClientError("Choose register, doctor, once, or run")
    except KeyboardInterrupt:
        print("Worker stopped.")
        return 130
    except WorkerClientError as exc:
        print(f"Worker error: {exc}")
        return 2
