# LAN Worker v1

LAN Worker v1 turns the local Console into an opt-in controller for authorized
RPA processes running on other computers in a trusted private network. It is a
protocol and CLI feature; it does not add demo workers or fake machines to the
production UI.

## What is implemented

- Short-lived, single-use pairing codes.
- Per-worker credentials stored as hashes by the controller.
- Heartbeats with capability and runtime inventory.
- Persistent priority queue with idempotency keys.
- Exclusive leases with TTL, renewal, retry limits, and fencing tokens.
- Ordered, idempotent remote log ingestion.
- Monotonic checkpoints for reconnect and resume.
- SHA-256 verified, chunked evidence upload.
- Completion contracts that reject success without passed checks or required evidence.
- Worker revocation and expired-lease recovery.

Controller state is stored below the Console workspace:

```text
<workspace>/lan_worker/state.json
<workspace>/lan_worker/logs/
<workspace>/lan_worker/evidence/
```

No worker token or pairing code is written to audit logs. The worker credential
file is local to that worker and should not be committed or copied into a
release package.

Task payloads should contain record identifiers and business inputs only. Keep
account passwords, cookies, API keys, and browser profiles in the worker's local
credential store and resolve them inside the local executor.

## Security boundary

LAN Worker is disabled by default. Enable it explicitly:

```powershell
failure-doctor console `
  --host 0.0.0.0 `
  --port 8765 `
  --allow-lan `
  --enable-lan-workers `
  --workspace D:\RpaOps\controller
```

Use HTTPS through a trusted reverse proxy for a persistent deployment. Plain
HTTP to a non-local address requires the worker's explicit `--allow-insecure`
flag and should only be used on a trusted isolated LAN during setup.

The protocol cannot execute a command supplied by the controller. A worker can
only run task types mapped to local `module:function` executors at startup. An
unknown task type is recorded as a real failure; it never falls back to a shell.

## Pair a worker

Create a pairing code with the authenticated Console API. The example uses the
Console token header for an operator-side script; browser calls additionally
use the Console CSRF protections.

```powershell
$headers = @{ "X-Console-Token" = $env:FAILURE_DOCTOR_CONSOLE_TOKEN }
$pairing = Invoke-RestMethod `
  -Method Post `
  -Uri http://127.0.0.1:8765/api/ops/lan-workers/pairing-code `
  -Headers $headers `
  -ContentType application/json `
  -Body '{"ttl_seconds":300,"label":"office-rpa-01"}'
```

On the worker computer:

```powershell
failure-doctor worker register `
  --server https://rpa-controller.internal `
  --pairing-code $pairing.pairing_code `
  --name office-rpa-01 `
  --capability xhs `
  --capability android `
  --state D:\RpaWorker\worker.json

failure-doctor worker doctor --state D:\RpaWorker\worker.json
```

## Connect an existing master script

Keep the existing master script on the worker computer. Add a small local
adapter with this contract:

```python
def run_xhs_master(context, payload, checkpoint):
    context.log("Loading task", step_id="load")
    start_at = int(checkpoint.get("cursor", 0))

    result = existing_master.run(
        record_id=payload["record_id"],
        start_at=start_at,
        on_step=lambda cursor, step: context.checkpoint(
            cursor,
            step_id=step,
            resume_data={"record_id": payload["record_id"]},
        ),
    )
    return {
        "outcome": "success" if result.verified else "failure",
        "retryable": not result.verified,
        "success_contract": {
            "passed": result.verified,
            "checks": result.checks,
        },
        "result": {"record_id": payload["record_id"]},
        "evidence_paths": result.evidence_paths,
        "error": result.error,
    }
```

Start the worker with an explicit allowlist entry:

```powershell
failure-doctor worker run `
  --state D:\RpaWorker\worker.json `
  --executor xhs.publish=my_rpa_adapter:run_xhs_master `
  --lease-ttl 30 `
  --poll-interval 3
```

The current master script remains responsible for the actual browser/Appium
execution. The adapter supplies observability, checkpointing, evidence, and a
truthful completion result.

For a managed lifecycle with local preflight checks, graceful stop, health and
progress polling, automatic evidence directories, and strict success checks,
use the Adapter SDK and JSON configuration described in
[`LAN_WORKER_ADAPTER_GUIDE.md`](LAN_WORKER_ADAPTER_GUIDE.md). The direct
three-argument executor above remains supported for backward compatibility.

## Enqueue a task

```powershell
$body = @{
  task_type = "xhs.publish"
  idempotency_key = "feishu-record-rec_001-v1"
  required_capabilities = @("xhs", "android")
  max_attempts = 3
  requires_evidence = $true
  payload = @{ record_id = "rec_001" }
} | ConvertTo-Json -Depth 5

Invoke-RestMethod `
  -Method Post `
  -Uri http://127.0.0.1:8765/api/ops/lan-workers/tasks/enqueue `
  -Headers $headers `
  -ContentType application/json `
  -Body $body
```

Reusing the same `idempotency_key` returns the original task instead of
creating a duplicate.

## State machine

```text
queued -> leased -> succeeded
                 -> manual_review
                 -> failed
                 -> queued (retryable failure or expired lease, attempts remain)
```

Each lease receives an increasing fencing token. Logs, checkpoints, evidence,
renewal, and completion from an expired lease are rejected. A replacement
worker receives the latest persisted checkpoint and resumes according to the
local executor's implementation.

## API summary

Operator endpoints use Console authentication:

```text
GET  /api/ops/lan-workers
GET  /api/ops/lan-workers/tasks
GET  /api/ops/lan-workers/tasks/{task_id}/logs
POST /api/ops/lan-workers/pairing-code
POST /api/ops/lan-workers/tasks/enqueue
POST /api/ops/lan-workers/{worker_id}/revoke
```

Worker endpoints use `Authorization: Bearer <worker-token>` except registration:

```text
POST /api/worker/v1/register
POST /api/worker/v1/heartbeat
POST /api/worker/v1/leases/acquire
POST /api/worker/v1/leases/{lease_id}/renew
POST /api/worker/v1/leases/{lease_id}/logs
POST /api/worker/v1/leases/{lease_id}/checkpoint
POST /api/worker/v1/leases/{lease_id}/evidence/manifest
POST /api/worker/v1/leases/{lease_id}/evidence/chunk
POST /api/worker/v1/leases/{lease_id}/complete
```

## Current limits

- This is a single-controller protocol backed by an atomic local JSON state file.
- It does not yet provide multi-user RBAC, HA controller election, or a database queue.
- TLS termination and firewall policy remain deployment responsibilities.
- Resume quality depends on the local executor honoring the supplied checkpoint.
- Existing RPA code needs a small local adapter before production onboarding.
