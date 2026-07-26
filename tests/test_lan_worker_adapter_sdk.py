from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from failure_doctor.lan_worker.adapter_sdk import (
    AdapterObservation,
    AdapterResult,
    AdapterRunContext,
    AdapterValidationContext,
    DoctorCheck,
    RpaAdapter,
    build_adapter_executor,
)
from failure_doctor.lan_worker.client import WorkerClientError, WorkerContext
from failure_doctor.lan_worker.config import (
    configured_executors,
    doctor_configuration,
    load_worker_configuration,
)


class RecordingClient:
    def __init__(self):
        self.calls = []

    def _post(self, route, payload):
        self.calls.append((route, payload))
        return {"status": "ok"}


class GoodAdapter(RpaAdapter):
    def __init__(self, settings=None):
        self.settings = settings or {}
        self.context: AdapterRunContext | None = None
        self.poll_count = 0
        self.stopped = False

    def doctor(self, context: AdapterValidationContext):
        return [DoctorCheck("adapter_probe", True, context.task_type)]

    def start(self, context: AdapterRunContext):
        self.context = context
        (context.evidence_directory / "result.txt").write_text("verified", encoding="utf-8")

    def poll(self):
        self.poll_count += 1
        if self.poll_count == 1:
            return AdapterObservation(
                "running", cursor=3, step_id="publish", message="publishing"
            )
        return AdapterObservation("succeeded", cursor=4, step_id="verify", message="verified")

    def stop(self, reason: str):
        self.stopped = True

    def result(self):
        return AdapterResult(
            outcome="success",
            checks={"draft_saved": True, "record_matched": True},
            result={"draft_id": "draft-1"},
        )


class EmptySuccessAdapter(GoodAdapter):
    def result(self):
        return AdapterResult(outcome="success", checks={})


class StringCheckAdapter(GoodAdapter):
    def result(self):
        return AdapterResult(outcome="success", checks={"saved": "false"})


class BackwardsCheckpointAdapter(GoodAdapter):
    def poll(self):
        return AdapterObservation("running", cursor=1, step_id="old")


class ConflictingAdapter(GoodAdapter):
    def poll(self):
        return AdapterObservation("failed", cursor=3, step_id="failed")


def make_good_adapter(settings):
    return GoodAdapter(settings)


class AdapterSdkTests(unittest.TestCase):
    def test_lifecycle_emits_logs_checkpoints_evidence_and_success_contract(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            client = RecordingClient()
            context = WorkerContext(client, "lease-1", 7, task_id="task-1", attempt=2)
            executor = build_adapter_executor(
                task_type="company.master",
                factory=make_good_adapter,
                work_directory=root,
                evidence_root=root / "evidence",
                settings={"mode": "draft"},
                secret_env={},
                poll_interval_seconds=0.01,
            )

            result = executor(context, {"record_id": "rec-1"}, {"cursor": 2})

            self.assertEqual(result["outcome"], "success")
            self.assertIs(result["success_contract"]["passed"], True)
            self.assertEqual(len(result["evidence_paths"]), 1)
            self.assertIn("task-1-attempt-2", result["evidence_paths"][0])
            checkpoints = [
                payload for route, payload in client.calls if route.endswith("checkpoint")
            ]
            self.assertEqual([item["checkpoint"]["cursor"] for item in checkpoints], [3, 4])

    def test_success_without_checks_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            executor = build_adapter_executor(
                task_type="company.master",
                factory=lambda settings: EmptySuccessAdapter(settings),
                work_directory=root,
                evidence_root=root / "evidence",
                settings={},
                secret_env={},
                poll_interval_seconds=0.01,
            )
            context = WorkerContext(RecordingClient(), "lease-1", 1)

            with self.assertRaisesRegex(WorkerClientError, "without non-empty passing checks"):
                executor(context, {}, {})

    def test_string_success_check_is_not_truthy(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            executor = build_adapter_executor(
                task_type="company.master",
                factory=lambda settings: StringCheckAdapter(settings),
                work_directory=root,
                evidence_root=root / "evidence",
                settings={},
                secret_env={},
                poll_interval_seconds=0.01,
            )

            with self.assertRaisesRegex(WorkerClientError, "map names to booleans"):
                executor(WorkerContext(RecordingClient(), "lease-1", 1), {}, {})

    def test_backwards_checkpoint_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            executor = build_adapter_executor(
                task_type="company.master",
                factory=lambda settings: BackwardsCheckpointAdapter(settings),
                work_directory=root,
                evidence_root=root / "evidence",
                settings={},
                secret_env={},
                poll_interval_seconds=0.01,
            )

            with self.assertRaisesRegex(WorkerClientError, "moved backwards"):
                executor(WorkerContext(RecordingClient(), "lease-1", 1), {}, {"cursor": 2})

    def test_terminal_status_cannot_conflict_with_success_result(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            executor = build_adapter_executor(
                task_type="company.master",
                factory=lambda settings: ConflictingAdapter(settings),
                work_directory=root,
                evidence_root=root / "evidence",
                settings={},
                secret_env={},
                poll_interval_seconds=0.01,
            )

            with self.assertRaisesRegex(WorkerClientError, "conflicts with outcome"):
                executor(WorkerContext(RecordingClient(), "lease-1", 1), {}, {})

    def test_requested_stop_calls_adapter_stop(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            adapter = GoodAdapter()
            executor = build_adapter_executor(
                task_type="company.master",
                factory=lambda settings: adapter,
                work_directory=root,
                evidence_root=root / "evidence",
                settings={},
                secret_env={},
                poll_interval_seconds=0.01,
            )
            context = WorkerContext(RecordingClient(), "lease-1", 1)
            context.request_stop("lease_renewal_failed")

            with self.assertRaisesRegex(WorkerClientError, "lease_renewal_failed"):
                executor(context, {}, {})
            self.assertTrue(adapter.stopped)

    def test_configuration_and_doctor_report_real_missing_dependencies(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config_path = root / "worker.json"
            work = root / "master"
            work.mkdir()
            config_path.write_text(json.dumps({
                "schema_version": 1,
                "worker": {
                    "state_file": "private/worker.json",
                    "evidence_root": "evidence",
                },
                "adapters": [{
                    "task_type": "company.master",
                    "factory": f"{__name__}:make_good_adapter",
                    "work_directory": "master",
                    "required_files": ["master.py"],
                    "required_env": ["FD_TEST_REQUIRED_VALUE"],
                }],
            }), encoding="utf-8")
            os.environ.pop("FD_TEST_REQUIRED_VALUE", None)

            config = load_worker_configuration(config_path)
            checks = doctor_configuration(config)
            by_name = {check.name: check for check in checks}

            self.assertFalse(by_name["adapter:company.master:required_files"].passed)
            self.assertFalse(by_name["adapter:company.master:required_env"].passed)
            self.assertTrue(by_name["adapter:company.master:factory"].passed)

    def test_configuration_builds_allowlisted_executor(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "master").mkdir()
            config_path = root / "worker.json"
            config_path.write_text(json.dumps({
                "schema_version": 1,
                "worker": {},
                "adapters": [{
                    "task_type": "company.master",
                    "factory": f"{__name__}:make_good_adapter",
                    "work_directory": "master",
                }],
            }), encoding="utf-8")

            executors = configured_executors(load_worker_configuration(config_path))

            self.assertEqual(set(executors), {"company.master"})

    def test_duplicate_task_types_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "worker.json"
            adapter = {
                "task_type": "company.master",
                "factory": f"{__name__}:make_good_adapter",
            }
            path.write_text(json.dumps({
                "schema_version": 1,
                "worker": {},
                "adapters": [adapter, adapter],
            }), encoding="utf-8")

            with self.assertRaisesRegex(WorkerClientError, "Duplicate adapter"):
                load_worker_configuration(path)

    def test_secret_like_settings_must_use_environment_reference(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "worker.json"
            path.write_text(json.dumps({
                "schema_version": 1,
                "worker": {},
                "adapters": [{
                    "task_type": "company.master",
                    "factory": f"{__name__}:make_good_adapter",
                    "settings": {"token": "must-not-live-here"},
                }],
            }), encoding="utf-8")

            with self.assertRaisesRegex(WorkerClientError, "use secret_env"):
                load_worker_configuration(path)

    def test_invalid_timing_is_a_configuration_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "worker.json"
            path.write_text(json.dumps({
                "schema_version": 1,
                "worker": {"lease_ttl_seconds": "not-a-number"},
                "adapters": [{
                    "task_type": "company.master",
                    "factory": f"{__name__}:make_good_adapter",
                }],
            }), encoding="utf-8")

            with self.assertRaisesRegex(WorkerClientError, "must be an integer"):
                load_worker_configuration(path)


if __name__ == "__main__":
    unittest.main()
