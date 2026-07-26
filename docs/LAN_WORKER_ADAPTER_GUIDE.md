# LAN Worker Adapter SDK

The Adapter SDK connects an existing local RPA master to LAN Worker without
moving business code or credentials into the public package. The controller
selects a registered `task_type`; the worker only loads a factory explicitly
listed in its local JSON configuration.

## Lifecycle contract

An adapter subclasses `RpaAdapter` and implements five operations:

```text
doctor -> verify imports, local executables, profiles, and permissions
start  -> start the existing master in process or as a local child process
poll   -> report health, progress, logs, and a monotonic checkpoint cursor
stop   -> request graceful shutdown when the worker is interrupted
result -> return evidence and explicit business success checks
```

`poll()` returns `AdapterObservation`. Valid states are `running`,
`succeeded`, `failed`, and `manual_review`. A running adapter that reports
`healthy=False`, an unknown state, or a checkpoint cursor lower than the last
saved cursor is failed rather than shown as healthy.

An adapter cannot mark a run successful by returning only `outcome="success"`.
It must return a non-empty `checks` mapping and every check must pass. The
controller still applies its own completion contract and required-evidence
policy.

## Minimal adapter

Keep this module beside the existing master script on the worker computer. It
is local integration code, not code sent by the controller.

```python
from failure_doctor.lan_worker import (
    AdapterObservation,
    AdapterResult,
    DoctorCheck,
    RpaAdapter,
)


class CompanyMasterAdapter(RpaAdapter):
    def __init__(self, settings):
        self.settings = settings
        self.master = None

    def doctor(self, context):
        import company_master

        return [DoctorCheck("company_master_import", True, company_master.__file__)]

    def start(self, context):
        import company_master

        self.context = context
        self.master = company_master.start(
            record_id=context.payload["record_id"],
            resume_from=int(context.checkpoint.get("cursor") or 0),
            output_directory=context.evidence_directory,
            profile=context.settings["profile"],
            credential=context.secrets["local_credential"],
        )

    def poll(self):
        status = self.master.status()
        return AdapterObservation(
            status=status.state,
            healthy=status.healthy,
            cursor=status.cursor,
            step_id=status.step_id,
            message=status.message,
            completed_steps=tuple(status.completed_steps),
            resume_data={"record_id": status.record_id},
        )

    def stop(self, reason):
        self.master.stop(reason=reason)

    def result(self):
        result = self.master.result()
        return AdapterResult(
            outcome=result.outcome,
            retryable=result.retryable,
            checks={
                "record_matched": result.record_matched,
                "business_receipt_present": result.receipt_path is not None,
            },
            result={"record_id": result.record_id},
            evidence_paths=(result.receipt_path,) if result.receipt_path else (),
            error=result.error,
        )


def create_adapter(settings):
    return CompanyMasterAdapter(settings)
```

This is an interface template. Replace the `company_master` calls with the
existing master's real API. Do not copy account passwords, cookies, device
identifiers, or company paths into this repository.

## Configuration

Copy `docs/lan_worker.example.json` to a private directory on the worker and
change its paths, factory, task type, and dependency declarations. Relative
paths are resolved from the configuration file's directory.

Important fields:

- `factory`: local `module:function` that returns a new `RpaAdapter` per task.
- `required_files`: files relative to `work_directory` that must exist.
- `required_env`: non-secret environment variables required at runtime.
- `secret_env`: maps an adapter alias to an environment-variable name. Values
  are read only on the worker and are never included in doctor output.
- `settings`: non-secret local adapter settings.
- `evidence_root`: parent directory for per-task, per-attempt evidence folders.

The configuration is local operational state. Do not commit a filled copy.

## Preflight doctor

Run local checks before pairing:

```powershell
failure-doctor worker doctor `
  --config D:\RpaWorker\worker.json `
  --offline
```

This returns exit code `0` only when every local check passes. It verifies:

- configuration schema and unique task types;
- work, state, and evidence directory access;
- required files and environment-variable presence;
- adapter factory import and return type;
- adapter-specific `doctor()` checks.

After registration, include controller credentials and heartbeat:

```powershell
failure-doctor worker doctor --config D:\RpaWorker\worker.json
```

The result is `blocked` if local readiness or controller heartbeat fails. It
does not turn missing dependencies into warnings or a fake ready state.

## Run the configured worker

```powershell
failure-doctor worker once --config D:\RpaWorker\worker.json
failure-doctor worker run --config D:\RpaWorker\worker.json
```

Command-line `--executor task_type=module:function` entries remain supported
for backward compatibility. Configuration and command-line entries cannot
define the same task type.

## Evidence and checkpoint rules

The SDK creates this directory for each attempt:

```text
<evidence_root>/<task_id>-attempt-<attempt>/
```

Relative evidence paths are resolved inside that directory. Absolute paths
outside it are rejected. If `AdapterResult.evidence_paths` is empty, all files
under the attempt directory are collected automatically.

Checkpoint cursors must only increase. Put enough identifiers in `resume_data`
to safely determine whether an external side effect already happened, but do
not store secrets there. The existing master remains responsible for making
business actions idempotent.
