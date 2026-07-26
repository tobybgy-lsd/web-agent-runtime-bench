from __future__ import annotations

import json

from failure_doctor.console.server import create_console_app


def request(app, method, route, payload=None, *, worker_token="", admin=False):
    headers = {"Content-Type": "application/json"}
    if worker_token:
        headers["Authorization"] = f"Bearer {worker_token}"
    if admin:
        headers["X-Console-Token"] = app.token
    status, _headers, body = app.handle(
        method,
        route,
        headers,
        json.dumps(payload or {}).encode("utf-8"),
    )
    return status, json.loads(body.decode("utf-8"))


def test_worker_api_is_opt_in(tmp_path):
    app = create_console_app(workspace=tmp_path)
    status, payload = request(app, "POST", "/api/worker/v1/register", {"name": "worker"})

    assert status == 404
    assert payload["error"] == "LAN Worker API is disabled"


def test_end_to_end_worker_routes_and_admin_boundary(tmp_path):
    app = create_console_app(workspace=tmp_path, enable_lan_workers=True)
    unauthorized, _ = request(app, "POST", "/api/ops/lan-workers/pairing-code", {})
    pairing_status, pairing = request(
        app,
        "POST",
        "/api/ops/lan-workers/pairing-code",
        {"ttl_seconds": 120, "label": "office"},
        admin=True,
    )
    register_status, registered = request(app, "POST", "/api/worker/v1/register", {
        "pairing_code": pairing["pairing_code"],
        "name": "office-worker",
        "capabilities": {"xhs": True},
    })
    token = registered["worker_token"]
    enqueue_status, enqueued = request(app, "POST", "/api/ops/lan-workers/tasks/enqueue", {
        "task_type": "xhs.publish",
        "idempotency_key": "route-1",
        "required_capabilities": ["xhs"],
        "requires_evidence": False,
    }, admin=True)
    acquire_status, acquired = request(
        app,
        "POST",
        "/api/worker/v1/leases/acquire",
        {"ttl_seconds": 30},
        worker_token=token,
    )
    lease = acquired["lease"]
    complete_status, completed = request(
        app,
        "POST",
        f"/api/worker/v1/leases/{lease['lease_id']}/complete",
        {
            "fence_token": lease["fence_token"],
            "outcome": "success",
            "success_contract": {"passed": True},
        },
        worker_token=token,
    )
    workers_status, _headers, workers_body = app.handle(
        "GET",
        "/api/ops/lan-workers",
        {"X-Console-Token": app.token},
        b"",
    )
    workers = json.loads(workers_body.decode("utf-8"))
    logs_status, _headers, logs_body = app.handle(
        "GET",
        f"/api/ops/lan-workers/tasks/{enqueued['task']['task_id']}/logs",
        {"X-Console-Token": app.token},
        b"",
    )
    logs = json.loads(logs_body.decode("utf-8"))

    assert unauthorized == 403
    assert pairing_status == register_status == enqueue_status == acquire_status == complete_status == 200
    assert enqueued["task"]["task_id"] == completed["task"]["task_id"]
    assert completed["task"]["status"] == "succeeded"
    assert workers_status == 200
    assert workers["workers"][0]["worker_id"] == registered["worker_id"]
    assert logs_status == 200
    assert logs["task_id"] == enqueued["task"]["task_id"]


def test_worker_token_cannot_call_admin_api_and_missing_token_is_rejected(tmp_path):
    app = create_console_app(workspace=tmp_path, enable_lan_workers=True)
    pairing = request(app, "POST", "/api/ops/lan-workers/pairing-code", {}, admin=True)[1]
    registered = request(app, "POST", "/api/worker/v1/register", {
        "pairing_code": pairing["pairing_code"],
        "name": "worker",
    })[1]

    missing_status, _ = request(app, "POST", "/api/worker/v1/heartbeat", {})
    worker_on_admin_status, _ = request(
        app,
        "POST",
        "/api/ops/lan-workers/tasks/enqueue",
        {"task_type": "x", "idempotency_key": "x"},
        worker_token=registered["worker_token"],
    )

    assert missing_status == 403
    assert worker_on_admin_status == 403
