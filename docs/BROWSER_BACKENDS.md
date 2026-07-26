# Browser Backend Roadmap

Agent Failure Doctor keeps Playwright as the default deterministic execution
backend. Optional agent-browser runtimes must be detected locally before the
console can offer them. A missing CLI is reported as unavailable; it is never
shown as connected or successful.

## Current contract

`failure_doctor.rpa_web.browser_backends` exposes a side-effect-free capability
probe for:

- Playwright: deterministic replay, trace evidence, storage state, and headless
  execution.
- BrowserAct: local Chrome sessions, compact semantic state, isolated sessions,
  and human handoff when the optional `browser-act` CLI is installed.
- Ego Browser: logged-in browser sessions, semantic snapshots, isolated Spaces,
  and batched page actions when the optional `ego-browser` CLI is installed.

The console exposes the real local result at:

```text
GET /api/web-rpa/browser-backends
```

The endpoint is protected by the same local console authentication as every
other `/api/*` route.

Install the optional Web RPA runtime dependencies with:

```text
python -m pip install "agent-failure-doctor[web-rpa]"
playwright install chromium
```

## Integration order

1. Keep recorded SOP execution on Playwright until a flow explicitly selects a
   different backend.
2. Normalize every backend result into the existing step timeline, screenshot,
   DOM/snapshot, trace/log, and manual-review evidence contract.
3. Add BrowserAct as an optional Windows adapter after CLI smoke tests cover
   session creation, state capture, click/fill, file upload, handoff, and resume.
4. Add Ego Browser after its CLI and browser runtime are available and verified
   on the target operating system.
5. Never treat backend availability, a completed command, or a generated script
   as business success. The flow's success contract and evidence must pass.

## Publication and safety boundary

The public project may include backend contracts, capability probes, sanitized
tests, and evidence normalization. It must not include real browser profiles,
cookies, passwords, storage-state files, account pools, private proxy settings,
or site-specific production flows.

BrowserAct's public Skills repository and Ego Lite's public repository are MIT
licensed. This project does not vendor either implementation. It calls an
optional locally installed CLI through a future adapter.

References:

- https://github.com/browser-act/skills
- https://github.com/CitroLabs/ego-lite
- https://www.egolite.app/
