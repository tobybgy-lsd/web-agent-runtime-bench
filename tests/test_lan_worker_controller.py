from __future__ import annotations

import base64
import hashlib
import json
from datetime import UTC, datetime, timedelta

import pytest

from failure_doctor.lan_worker.controller import LanWorkerController, WorkerProtocolError


class Clock:
    def __init__(self) -> None:
        self.value = datetime(2026, 7, 26, 8, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.value

    def advance(self, seconds: int) -> None:
        self.value += timedelta(seconds=seconds)


def paired_controller(tmp_path):
    clock = Clock()
    controller = LanWorkerController(tmp_path, clock=clock)
    pairing = controller.create_pairing_code(ttl_seconds=60, label="office-01")
    registration = controller.register_worker(pairing["pairing_code"], {
        "name": "office-worker",
        "capabilities": {"xhs": True, "android": True},
    })
    return controller, clock, registration


def test_pairing_code_is_single_use_and_credentials_are_hashed(tmp_path):
    controller, _clock, registration = paired_controller(tmp_path)
    state_text = controller.state_path.read_text(encoding="utf-8")

    assert registration["worker_token"] not in state_text
    assert "office-worker" in state_text
    pairing = controller.create_pairing_code(ttl_seconds=60)
    controller.register_worker(pairing["pairing_code"], {"name": "second"})
    with pytest.raises(WorkerProtocolError, match="already used"):
        controller.register_worker(pairing["pairing_code"], {"name": "third"})


def test_expired_pairing_code_is_rejected(tmp_path):
    clock = Clock()
    controller = LanWorkerController(tmp_path, clock=clock)
    pairing = controller.create_pairing_code(ttl_seconds=30)
    clock.advance(31)
    with pytest.raises(WorkerProtocolError, match="expired"):
        controller.register_worker(pairing["pairing_code"], {"name": "late"})


def test_task_idempotency_capability_matching_and_heartbeat(tmp_path):
    controller, _clock, registration = paired_controller(tmp_path)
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

    assert first["task_id"] == second["task_id"]
    assert acquired["task"]["task_id"] == first["task_id"]
    assert heartbeat["runtime"]["pid"] == 42

    with pytest.raises(WorkerProtocolError, match="different task request"):
        controller.enqueue_task({**payload, "payload": {"record_id": "rec-2"}})


def test_lease_expiry_requeues_with_checkpoint_and_rejects_stale_fence(tmp_path):
    controller, clock, registration = paired_controller(tmp_path)
    task = controller.enqueue_task({
        "task_type": "xhs.publish",
        "idempotency_key": "resume-1",
        "max_attempts": 2,
        "requires_evidence": False,
    })
    first = controller.acquire_lease(registration["worker_token"], ttl_seconds=10)
    first_lease = first["lease"]
    controller.save_checkpoint(
        registration["worker_token"],
        first_lease["lease_id"],
        first_lease["fence_token"],
        {"cursor": 3, "step_id": "upload", "resume_data": {"draft_id": "d-1"}},
    )
    clock.advance(11)
    second = controller.acquire_lease(registration["worker_token"], ttl_seconds=10)

    assert second["resumed"] is True
    assert second["task"]["checkpoint"]["cursor"] == 3
    assert second["lease"]["fence_token"] > first_lease["fence_token"]
    with pytest.raises(WorkerProtocolError, match="no longer active"):
        controller.complete_lease(
            registration["worker_token"],
            first_lease["lease_id"],
            first_lease["fence_token"],
            {"outcome": "success", "success_contract": {"passed": True}},
        )
    assert controller.get_task(task["task_id"])["status"] == "leased"


def test_logs_are_ordered_and_duplicate_delivery_is_idempotent(tmp_path):
    controller, _clock, registration = paired_controller(tmp_path)
    controller.enqueue_task({
        "task_type": "xhs.publish",
        "idempotency_key": "logs-1",
        "requires_evidence": False,
    })
    lease = controller.acquire_lease(registration["worker_token"])["lease"]
    token = registration["worker_token"]

    result = controller.append_logs(token, lease["lease_id"], lease["fence_token"], [
        {"seq": 1, "message": "start"},
        {"seq": 2, "message": "saved"},
    ])
    duplicate = controller.append_logs(token, lease["lease_id"], lease["fence_token"], [
        {"seq": 2, "message": "saved"},
    ])
    with pytest.raises(WorkerProtocolError, match="sequence gap"):
        controller.append_logs(token, lease["lease_id"], lease["fence_token"], [
            {"seq": 4, "message": "gap"},
        ])

    assert result["accepted"] == 2
    assert duplicate["accepted"] == 0
    lines = (controller.logs_dir / f"{lease['lease_id']}.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["seq"] for line in lines] == [1, 2]
    assert [entry["message"] for entry in controller.read_task_logs(lease["task_id"])] == ["start", "saved"]


def test_success_requires_contract_and_complete_verified_evidence(tmp_path):
    controller, _clock, registration = paired_controller(tmp_path)
    task = controller.enqueue_task({"task_type": "xhs.publish", "idempotency_key": "evidence-1"})
    lease = controller.acquire_lease(registration["worker_token"])["lease"]
    token = registration["worker_token"]
    content = b"verified evidence"
    digest = hashlib.sha256(content).hexdigest()

    with pytest.raises(WorkerProtocolError, match="passed success contract"):
        controller.complete_lease(token, lease["lease_id"], lease["fence_token"], {"outcome": "success"})
    with pytest.raises(WorkerProtocolError, match="passed success contract"):
        controller.complete_lease(token, lease["lease_id"], lease["fence_token"], {
            "outcome": "success",
            "success_contract": {"passed": "false"},
        })
    controller.declare_evidence(token, lease["lease_id"], lease["fence_token"], [{
        "name": "result.json",
        "size": len(content),
        "sha256": digest,
        "total_chunks": 1,
    }])
    with pytest.raises(WorkerProtocolError, match="complete declared evidence"):
        controller.complete_lease(token, lease["lease_id"], lease["fence_token"], {
            "outcome": "success",
            "success_contract": {"passed": True},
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

    assert upload["complete"] is True
    assert completed["status"] == "succeeded"
    assert completed["task_id"] == task["task_id"]


def test_worker_revocation_expires_lease_and_blocks_credential(tmp_path):
    controller, _clock, registration = paired_controller(tmp_path)
    controller.enqueue_task({
        "task_type": "xhs.publish",
        "idempotency_key": "revoke-1",
        "requires_evidence": False,
    })
    controller.acquire_lease(registration["worker_token"])
    controller.revoke_worker(registration["worker_id"])

    with pytest.raises(WorkerProtocolError, match="revoked"):
        controller.heartbeat(registration["worker_token"], {})
    assert controller.list_tasks()[0]["status"] == "queued"


def test_corrupted_state_is_reported_instead_of_silently_reset(tmp_path):
    controller = LanWorkerController(tmp_path)
    controller.state_path.write_text("{broken", encoding="utf-8")

    with pytest.raises(WorkerProtocolError, match="corrupted"):
        controller.list_tasks()
