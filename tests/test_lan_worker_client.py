from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from failure_doctor.lan_worker.client import LanWorkerClient, WorkerClientError


class FakeClient(LanWorkerClient):
    def __init__(self, task_type="xhs.publish"):
        self.calls = []
        self.capabilities = {"xhs": True}
        self.task_type = task_type

    def doctor(self):
        self.calls.append(("doctor", {}))
        return {"status": "ok"}

    def _post(self, route, payload):
        self.calls.append((route, payload))
        if route.endswith("/leases/acquire"):
            return {
                "lease": {"lease_id": "lease-1", "fence_token": 7, "last_log_seq": 0},
                "task": {
                    "task_id": "task-1",
                    "task_type": self.task_type,
                    "payload": {"record_id": "rec-1"},
                    "checkpoint": {"cursor": 2},
                },
            }
        return {"status": "ok"}


class LanWorkerClientTests(unittest.TestCase):
    def test_run_once_uses_only_explicit_local_executor(self):
        client = FakeClient()
        observed = {}

        def execute(context, payload, checkpoint):
            observed.update({"payload": payload, "checkpoint": checkpoint})
            context.log("running", step_id="publish")
            context.checkpoint(3, step_id="published")
            return {
                "outcome": "success",
                "success_contract": {"passed": True},
                "result": {"draft_id": "draft-1"},
            }

        self.assertTrue(client.run_once({"xhs.publish": execute}))
        self.assertEqual(observed["payload"]["record_id"], "rec-1")
        self.assertEqual(observed["checkpoint"]["cursor"], 2)
        completion = next(payload for route, payload in client.calls if route.endswith("/complete"))
        self.assertIs(completion["success_contract"]["passed"], True)
        self.assertEqual(completion["result"]["draft_id"], "draft-1")

    def test_missing_executor_is_a_real_failure_not_remote_shell_fallback(self):
        client = FakeClient(task_type="unknown.command")

        self.assertTrue(client.run_once({}))
        completion = next(payload for route, payload in client.calls if route.endswith("/complete"))
        self.assertEqual(completion["outcome"], "failure")
        self.assertIs(completion["retryable"], False)
        self.assertIn("No local executor", completion["error"])

    def test_loaded_state_revalidates_insecure_lan_url(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "worker.json"
            state.write_text(json.dumps({
                "server": "http://192.168.1.10:8765",
                "worker_id": "worker-1",
                "worker_token": "secret",
                "capabilities": {},
                "allow_insecure": False,
            }), encoding="utf-8")

            with self.assertRaisesRegex(WorkerClientError, "allow-insecure"):
                LanWorkerClient(state)


if __name__ == "__main__":
    unittest.main()
