from __future__ import annotations

import base64
import hashlib
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from failure_doctor.lan_worker.controller import LanWorkerController, WorkerProtocolError


class Clock:
    def __init__(self) -> None:
        self.value = datetime(2026, 7, 26, 8, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.value

    def advance(self, seconds: int) -> None:
        self.value += timedelta(seconds=seconds)


def paired_controller(path: Path):
    clock = Clock()
    controller = LanWorkerController(path, clock=clock)
    pairing = controller.create_pairing_code(ttl_seconds=60, label="office-01")
    registration = controller.register_worker(pairing["pairing_code"], {
        "name": "office-worker",
        "capabilities": {"xhs": True, "android": True},
    })
    return controller, clock, registration


class LanWorkerControllerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_pairing_code_is_single_use_and_credentials_are_hashed(self):
        controller, _clock, registration = paired_controller(self.path)
        state_text = controller.state_path.read_text(encoding="utf-8")

        self.assertNotIn(registration["worker_token"], state_text)
        self.assertIn("office-worker", state_text)
        pairing = controller.create_pairing_code(ttl_seconds=60)
        controller.register_worker(pairing["pairing_code"], {"name": "second"})
        with self.assertRaisesRegex(WorkerProtocolError, "already used"):
            controller.register_worker(pairing["pairing_code"], {"name": "third"})

    def test_expired_pairing_code_is_rejected(self):
        clock = Clock()
        controller = LanWorkerController(self.path, clock=clock)
        pairing = controller.create_pairing_code(ttl_seconds=30)
        clock.advance(31)
        with self.assertRaisesRegex(WorkerProtocolError, "expired"):
            controller.register_worker(pairing["pairing_code"], {"name": "late"})

    def test_task_idempotency_capability_matching_and_heartbeat(self):
        controller, _clock, registration = paired_controller(self.path)
        payload = {
            "task_type": "xhs.publish",
            "payload": {"record_id": "rec-1"},
            "required_capabilities": ["xhs", "android"],
            "idempotency_key": "publish-rec-1",
        }
        first = controller.enqueue_task(payload)
        second = controller.enqueue_task(payload)
        acquired = controller.acquire_lease(registration["worker_token"], ttl_seconds=30)
        heartbeat = controller.heartbeat(registration["worker_token"], {"runtime": {"pid": 42}})

        self.assertEqual(first["task_id"], second["task_id"])
        self.assertEqual(acquired["task"]["task_id"], first["task_id"])
        self.assertEqual(heartbeat["runtime"]["pid"], 42)
        with self.assertRaisesRegex(WorkerProtocolError, "different task request"):
            controller.enqueue_task({**payload, "payload": {"record_id": "rec-2"}})

    def test_lease_expiry_requeues_with_checkpoint_and_rejects_stale_fence(self):
        controller, clock, registration = paired_controller(self.path)
        task = controller.enqueue_task({
            "task_type": "xhs.publish",
            "idempotency_key": "resume-1",
            "max_attempts": 2,
            "requires_evidence": False,
        })
        first_lease = controller.acquire_lease(registration["worker_token"], ttl_seconds=10)["lease"]
        controller.save_checkpoint(
            registration["worker_token"],
            first_lease["lease_id"],
            first_lease["fence_token"],
            {"cursor": 3, "step_id": "upload", "resume_data": {"draft_id": "d-1"}},
        )
        clock.advance(11)
        second = controller.acquire_lease(registration["worker_token"], ttl_seconds=10)

        self.assertIs(second["resumed"], True)
        self.assertEqual(second["task"]["checkpoint"]["cursor"], 3)
        self.assertGreater(second["lease"]["fence_token"], first_lease["fence_token"])
        with self.assertRaisesRegex(WorkerProtocolError, "no longer active"):
            controller.complete_lease(
                registration["worker_token"],
                first_lease["lease_id"],
                first_lease["fence_token"],
                {"outcome": "success", "success_contract": {"passed": True}},
            )
        self.assertEqual(controller.get_task(task["task_id"])["status"], "leased")

    def test_logs_are_ordered_and_duplicate_delivery_is_idempotent(self):
        controller, _clock, registration = paired_controller(self.path)
        controller.enqueue_task({
            "task_type": "xhs.publish",
            "idempotency_key": "logs-1",
            "requires_evidence": False,
        })
        lease = controller.acquire_lease(registration["worker_token"])["lease"]
        token = registration["worker_token"]
        result = controller.append_logs(token, lease["lease_id"], lease["fence_token"], [
            {"seq": 1, "message": "start"}, {"seq": 2, "message": "saved"},
        ])
        duplicate = controller.append_logs(token, lease["lease_id"], lease["fence_token"], [
            {"seq": 2, "message": "saved"},
        ])
        with self.assertRaisesRegex(WorkerProtocolError, "sequence gap"):
            controller.append_logs(token, lease["lease_id"], lease["fence_token"], [
                {"seq": 4, "message": "gap"},
            ])

        self.assertEqual(result["accepted"], 2)
        self.assertEqual(duplicate["accepted"], 0)
        lines = (controller.logs_dir / f"{lease['lease_id']}.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual([json.loads(line)["seq"] for line in lines], [1, 2])
        self.assertEqual(
            [entry["message"] for entry in controller.read_task_logs(lease["task_id"])],
            ["start", "saved"],
        )

    def test_success_requires_contract_and_complete_verified_evidence(self):
        controller, _clock, registration = paired_controller(self.path)
        task = controller.enqueue_task({"task_type": "xhs.publish", "idempotency_key": "evidence-1"})
        lease = controller.acquire_lease(registration["worker_token"])["lease"]
        token = registration["worker_token"]
        content = b"verified evidence"
        digest = hashlib.sha256(content).hexdigest()

        with self.assertRaisesRegex(WorkerProtocolError, "passed success contract"):
            controller.complete_lease(token, lease["lease_id"], lease["fence_token"], {"outcome": "success"})
        with self.assertRaisesRegex(WorkerProtocolError, "passed success contract"):
            controller.complete_lease(token, lease["lease_id"], lease["fence_token"], {
                "outcome": "success", "success_contract": {"passed": "false"},
            })
        controller.declare_evidence(token, lease["lease_id"], lease["fence_token"], [{
            "name": "result.json", "size": len(content), "sha256": digest, "total_chunks": 1,
        }])
        with self.assertRaisesRegex(WorkerProtocolError, "complete declared evidence"):
            controller.complete_lease(token, lease["lease_id"], lease["fence_token"], {
                "outcome": "success", "success_contract": {"passed": True},
            })
        upload = controller.upload_evidence_chunk(
            token,
            lease["lease_id"],
            lease["fence_token"],
            name="result.json",
            chunk_index=0,
            data_base64=base64.b64encode(content).decode("ascii"),
            chunk_sha256=digest,
        )
        completed = controller.complete_lease(token, lease["lease_id"], lease["fence_token"], {
            "outcome": "success",
            "success_contract": {"passed": True, "checks": ["draft_saved"]},
        })

        self.assertIs(upload["complete"], True)
        self.assertEqual(completed["status"], "succeeded")
        self.assertEqual(completed["task_id"], task["task_id"])

    def test_worker_revocation_expires_lease_and_blocks_credential(self):
        controller, _clock, registration = paired_controller(self.path)
        controller.enqueue_task({
            "task_type": "xhs.publish",
            "idempotency_key": "revoke-1",
            "requires_evidence": False,
        })
        controller.acquire_lease(registration["worker_token"])
        controller.revoke_worker(registration["worker_id"])

        with self.assertRaisesRegex(WorkerProtocolError, "revoked"):
            controller.heartbeat(registration["worker_token"], {})
        self.assertEqual(controller.list_tasks()[0]["status"], "queued")

    def test_corrupted_state_is_reported_instead_of_silently_reset(self):
        controller = LanWorkerController(self.path)
        controller.state_path.write_text("{broken", encoding="utf-8")
        with self.assertRaisesRegex(WorkerProtocolError, "corrupted"):
            controller.list_tasks()


if __name__ == "__main__":
    unittest.main()
