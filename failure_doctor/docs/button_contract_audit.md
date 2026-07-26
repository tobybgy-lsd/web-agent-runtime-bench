# RPA Console Button Contract Audit

Scope: `failure_doctor/console/templates/index.html` and `failure_doctor/console/static/console.js`.

This document records the production UI button contract. A button may only show success after a real backend action, a real file/process/evidence result, or a persisted local state change. View-only filters must not show success. Disabled or incomplete actions must block clearly.

## Contract Levels

- P0 backend action: must call an API or real runtime process; success message must use the returned result.
- P1 persisted state: must save state successfully before showing success; failure must roll back the UI.
- P2 view-only: may switch tabs or filter lists; must not claim operational success.
- P3 unavailable: must explain missing config, device, account, evidence, or permissions.

## Fixed In This Pass

- Main cockpit copy: renamed broad claims from "intelligent analysis / self-healing / production-ready" to local precheck, controlled recovery suggestions, evidence, and manual confirmation.
- Main recovery code area: no longer states that a repair code package has already been generated; it now describes trial-run suggestions that require evidence before queueing.
- Ops healed metric: renamed from automatic repair to verified recovery.
- Recording test buttons: renamed from one-click repair wording to trial-run validation and recovery-suggestion wording.
- Feishu sync button: explicitly generates a local sync payload package; it must not claim that records were written to Feishu unless a real Feishu API call confirms it.
- Ops detail `Run`: blocked when flow is disabled; backend `/api/ops/flows/{id}/run` also returns 409 for disabled flows.
- Ops detail `Enqueue`: blocked when flow is disabled; backend `/api/ops/flows/{id}/enqueue` also returns 409.
- Ops `Schedule Tick`: skips disabled flows.
- Ops `Process Queue`: marks already-queued disabled-flow tasks as `skipped_disabled`, not success.
- Ops `Enable/Disable`: saves via `/api/ops/state`; on save failure the UI rolls back.
- Ops `Delete`: cancels queued tasks for the flow, saves via `/api/ops/state`; on save failure the UI rolls back.
- Ops `Resume after manual intervention`: only shows arranged-success after enqueue really returns a task.
- Ops queue count/list: filters disabled-flow queued tasks so stopped flows do not appear as waiting.
- Feishu connection test: removed fake default connection and fake READY/OK message; now calls `/api/web-rpa/datasource/test` and requires real App Token, Table ID, App ID, and App Secret.
- External recording stop: keeps the session when stop fails; only shows draft-ready success when the backend returns a non-failed recording with captured events.
- Android screen recording stop: backend returns `record_ready` and `record_size`; UI only shows success when the recorded file exists and is larger than the minimum evidence threshold.
- Android quick actions `Swipe up`, `Long press`, and `Back`: no longer fail silently when no device is selected; they show a clear device-selection warning.
- Android touch listener: announces that it is caching the pre-click UI tree before listening, so generated steps use the UI state before the user's tap.
- Recorded web flow validation: `recorded_flow` with `required_fields=[]` no longer falls back to legacy title/SKU validation; only actual `{{row.xxx}}` variables are required.
- Recorded web flow execution: empty recordings, all-disabled recordings, or unknown actions are rejected before runtime and cannot be marked as successful zero-step runs.
- Console API GET authentication: all `/api/*` routes, including status, ops state, logs, reports, Android screenshots/UI tree, and account lists, require the local console token.
- Console token handling: the token is no longer embedded as a readable JavaScript value in the homepage; localhost receives an HttpOnly same-site cookie, and LAN mode requires an explicit token to open the page.
- Cookie-authenticated browser writes: `/api/*` POST requests using the HttpOnly cookie now require JSON content type, matching `X-CSRF-Token`, and same-origin `Origin`/`Referer` when those headers are present.
- Remote readiness: browser-submitted `remote_ready`, `remote_check_hash`, and `remote_checked_at` are stripped from saved ops state; real readiness is loaded only from backend-owned `ops_state/remote_checks/*.json`.

## Current Button Classification

- Ops view tabs: P2 view-only. Switch local filter only.
- Ops `Scan due tasks`: P0 backend action. Uses `/api/ops/schedule/tick`.
- Ops `Run queue`: P0 backend action. Uses `/api/ops/queue/process`; message includes processed, skipped, and failed counts.
- Ops `Connect control script`: P1 persisted state. Registers an external-control flow only after saving state.
- Ops `Worker`: P0 backend action. Uses `/api/ops/worker/start` and `/api/ops/worker/stop`.
- Ops `Generate Feishu sync package`: P0 backend action. Generates a local sync package and reports returned path; it is not a real Feishu write unless a configured API call confirms delivery.
- Ops detail `Logs`: P0 evidence read. Reads real run log when available; otherwise states no run log exists.
- Ops detail `Snapshot`: P0 backend action. Uses `/api/ops/flows/{id}/version`.
- Ops detail `Rollback`: P0 backend action. Uses version manager and `/api/ops/versions/{id}/restore`.
- Ops detail `Repair`: P0 backend action. Does diagnosis, snapshot, real run, then marks fixed only when returned run status is success.
- Settings Feishu `Test`: P0 backend action. Uses `/api/web-rpa/datasource/test`.
- Settings Feishu `Set default`: P1 local persisted state. Local browser config only; no operational success claim.
- Settings Feishu `Edit/Delete/Add`: P1 local persisted state. Local browser config only.
- Recording `Start external browser`: P0 backend action. Uses `/api/recording/external/start` and records the returned session id.
- Recording `Stop`: P0 backend action. Uses `/api/recording/external/stop`; success requires returned recording status and captured events.
- Android `Live mirror`: P0 backend action. Uses `/api/android/mirror/start`; UI points the user to the scrcpy/qtscrcpy window and treats page screenshots as fallback evidence only.
- Android `Start screen recording`: P0 backend action. Uses `/api/android/mirror/record/start` and records returned session id/path.
- Android `Stop screen recording`: P0 evidence action. Uses `/api/android/mirror/record/stop`; success requires `record_ready=true`.
- Android `Touch listener`: P0 backend action. Caches UI tree, starts `/api/android/listener/start`, polls events, and converts taps/swipes to inspect-only steps.

## Remaining Audit Backlog

- Recording center buttons: start/stop external recording, replay, save export, clear recording, generate SOP.
- Android buttons: scan device, live mirror, start/stop recording, replay next/continuous/stop, archive failure pack.
- Datasource buttons: upload, preview, field preview, apply variables, batch execution, writeback test.
- Evidence/log center buttons: import report, delete report, open folder, refresh evidence.
- Main diagnostic heuristics: rename or gate any remaining keyword-only diagnosis so it is never presented as a confirmed root cause without evidence.
- Release/package cleanup: remove pyc/cache files and real local config before any public package or GitHub sync.

## Verification

- `node --check failure_doctor\console\static\console.js`
- `python -m py_compile failure_doctor\console\server.py`
- `python -m pytest tests\test_console_modal_ui.py tests\test_console_routes.py -q`
- `python -m pytest tests\test_console_routes.py tests\test_console_modal_ui.py tests\test_web_rpa_p0_convergence.py tests\test_web_rpa_sop.py -q`
- Real HTTP smoke: anonymous `/api/status` rejected, cookie-authenticated `/api/status` accepted, cookie POST without CSRF rejected, cookie POST with CSRF and same origin accepted.
