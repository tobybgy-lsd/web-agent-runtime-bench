# Agent Failure Doctor v6.2.0 - Local RPA Ops & Browser Backend Release

This release adds a public-safe, local-first operations surface for recorded Web
RPA workflows while preserving the existing diagnosis, Android, and P98 stable
lines. It focuses on truthful execution state, explicit success contracts, and
clean separation between reusable public code and private operator data.

## What changed

- Added the local RPA Ops console for flow registration, datasource binding,
  queueing, evidence review, SOP contracts, and controlled recovery.
- Added the Web Playwright runner stack with explicit variables, waits,
  verification, task queue, failure handoff, and evidence contracts.
- Added capability and operational-state reporting for Playwright, BrowserAct,
  and Ego Browser without claiming unavailable runtimes are connected.
- Added an optional BrowserAct adapter for official skill handshake, browser
  inventory, named sessions, semantic state, navigation, click, input,
  screenshots, waits, diagnostics, and explicit close.
- Hardened console authentication, CSRF and Origin validation, remote-readiness
  trust boundaries, recorder process shutdown, and negative flow validation.

## Install

```powershell
python -m pip install agent-failure-doctor==6.2.0
failure-doctor --help
failure-doctor console --help
```

Optional deterministic Web RPA runtime:

```powershell
python -m pip install "agent-failure-doctor[web-rpa]==6.2.0"
playwright install chromium
```

BrowserAct remains a separately installed optional CLI. Playwright remains the
default backend.

## Reproduce release gates

```powershell
python -m pytest tests -q
python -m build
python -m tools.validation.run_package_private_content_scan
powershell -ExecutionPolicy Bypass -File scripts\local_safety_scan.ps1
```

## RC7 validation results

The release candidate was validated from a clean worktree on Windows with
Python 3.12:

- Full public test suite: `605 passed, 4 skipped, 333 subtests passed`.
- Focused release, version-alignment, and P98 regression suite: `36 passed`.
- Wheel and source distribution build: passed.
- Twine metadata validation for both archives: passed.
- Package private-content scan: passed with `0` findings.
- Local safety scan: passed.
- Clean wheel installation: installed version `6.2.0`; both
  `failure-doctor --help` and `failure-doctor console --help` exited with code
  `0`.

The optional BrowserAct adapter was also exercised against a configured local
runtime for handshake, browser inventory, named session lifecycle, semantic
state, navigation, click, input/readback, screenshot, diagnostics, and close.
The runtime returned error `210206` for `wait stable` on a minimal static page;
this is documented as an advisory backend limitation and was not converted
into a successful business result.

## Safety and publication boundary

- Local-first and loopback-only by default.
- No telemetry or automatic evidence upload.
- No real credentials, Feishu secrets, browser profiles, cookies, storage
  state, device identifiers, production business flows, screenshots,
  recordings, or LAN controller configuration in the public package.
- Browser backend availability is not business success. A flow succeeds only
  after its own verification contract and evidence pass.
- No CAPTCHA bypass, access-control evasion, fingerprint spoofing, signature
  cracking, or private anti-abuse recipes are included.

## Known limits

- The console is a local single-user control plane, not yet a production LAN
  multi-user controller.
- BrowserAct is optional and requires its own installed CLI and configured local
  browser. Its `wait stable` result is advisory; business success still depends
  on the flow contract.
- Ego Browser is capability-detected only and is not presented as operational
  unless its supported runtime is actually available.
