# Local Capability Publication Audit

This repository intentionally publishes reusable, testable RPA infrastructure
instead of mirroring an entire developer workstation.

## Migrated in the LAN worker branch

- LAN worker protocol and adapter SDK.
- Worker registration, heartbeat, task lease, progress, log, checkpoint,
  evidence, and terminal-result contracts.
- Browser backend capability reporting and the optional BrowserAct adapter.
- Android `scrcpy` realtime mirror and screen-recording sidecar.

## Kept local by design

| Local content | Reason it is not copied verbatim |
| --- | --- |
| Real Web/Android job configuration | May contain endpoints, table IDs, account state, selectors, and device details. |
| Browser storage state, cookies, tokens, and generated credentials | Secrets and authenticated session material. |
| Business-specific selectors and publishing flows | Coupled to a private account and target application version. |
| Screenshots, recordings, spreadsheets, evidence, and validation output | Runtime data rather than source code; may contain personal or business information. |
| Duplicate standalone `web_rpa_job` and `android_rpa_job` trees | Overlap the packaged `failure_doctor.rpa_web` and `failure_doctor.android` modules and include local-only fixtures. |
| Anti-bot or platform-control bypass material | Outside the public diagnostic and authorized RPA scope. |

## Publication rule

A local capability is migrated only when it is generic, secret-free, covered by
tests, and compatible with the package's safety boundary. Local business jobs
should connect through the Adapter SDK instead of being committed to this
repository.
