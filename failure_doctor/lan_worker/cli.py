from __future__ import annotations

import argparse
import json
import platform
from pathlib import Path
from typing import Any

from .client import LanWorkerClient, WorkerClientError, load_executor


def add_worker_parser(subparsers: argparse._SubParsersAction) -> None:
    worker = subparsers.add_parser("worker", help="Run a paired LAN execution worker")
    commands = worker.add_subparsers(dest="worker_command")

    register = commands.add_parser("register", help="Pair this computer with a controller")
    register.add_argument("--server", required=True, help="Controller base URL")
    register.add_argument("--pairing-code", required=True, help="Short-lived code created by the controller")
    register.add_argument("--name", default=platform.node(), help="Worker display name")
    register.add_argument("--state", default=".failure-doctor-worker.json", help="Private worker credential file")
    register.add_argument("--capability", action="append", default=[], help="Capability name or name=value")
    register.add_argument("--allow-insecure", action="store_true", help="Allow plain HTTP to a non-local controller")

    doctor = commands.add_parser("doctor", help="Verify credentials and heartbeat connectivity")
    doctor.add_argument("--state", default=".failure-doctor-worker.json")

    once = commands.add_parser("once", help="Acquire and execute at most one task")
    _add_run_arguments(once)

    run = commands.add_parser("run", help="Continuously acquire allowlisted tasks")
    _add_run_arguments(run)
    run.add_argument("--poll-interval", type=float, default=3.0)


def _add_run_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--state", default=".failure-doctor-worker.json")
    parser.add_argument(
        "--executor",
        action="append",
        default=[],
        required=True,
        help="Local allowlist entry: task_type=module:function",
    )
    parser.add_argument("--lease-ttl", type=int, default=30)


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
            print(json.dumps({"status": "registered", "worker_id": client.worker_id}, ensure_ascii=False))
            return 0
        client = LanWorkerClient(Path(args.state))
        if command == "doctor":
            print(json.dumps(client.doctor(), ensure_ascii=False, indent=2))
            return 0
        if command == "once":
            worked = client.run_once(_executors(args.executor), lease_ttl_seconds=args.lease_ttl)
            print(json.dumps({"status": "completed" if worked else "idle"}, ensure_ascii=False))
            return 0
        if command == "run":
            client.run_forever(
                _executors(args.executor),
                poll_interval_seconds=args.poll_interval,
                lease_ttl_seconds=args.lease_ttl,
            )
            return 0
        raise WorkerClientError("Choose register, doctor, once, or run")
    except KeyboardInterrupt:
        print("Worker stopped.")
        return 130
    except WorkerClientError as exc:
        print(f"Worker error: {exc}")
        return 2
