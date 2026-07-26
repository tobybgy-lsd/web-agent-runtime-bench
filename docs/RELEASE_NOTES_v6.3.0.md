# Agent Failure Doctor v6.3.0 - Lite UX and Bench Core

This compatibility release keeps the existing diagnosis, RPA, Android, and LAN
Worker implementation while giving local users a smaller default entry point
and a benchmark that exercises real diagnosis code against packaged evidence.

## What changed

- Simplified the default CLI to five discoverable entries while preserving the
  complete legacy command set under `advanced` and its original command names.
- Added a no-network capability doctor with truthful readiness checks for the
  core, Web, Android, OCR, and enterprise integration profiles.
- Added optional dependency profiles for Web, Android, PaddleOCR, and enterprise
  integrations. The base package remains dependency-light.
- Added eight sanitized `lite-core` failure artifacts with expectations stored
  independently from the evidence under test.
- Added classification accuracy, evidence-contract coverage, and execution
  latency metrics to benchmark reports.
- Added a restrained three-action console start page and server-owned console
  modes for lite, diagnosis, benchmark, and full operation.
- Added `failure-doctor heal` for one explicit Playwright locator replacement,
  a required real rerun, automatic rollback on failure, and before/after
  evidence. Only a passing rerun is reported as `verified`.

## Install

```powershell
python -m pip install agent-failure-doctor==6.3.0
failure-doctor doctor
failure-doctor bench
failure-doctor console --mode lite
```

Optional runtimes:

```powershell
python -m pip install "agent-failure-doctor[web]==6.3.0"
python -m pip install "agent-failure-doctor[android]==6.3.0"
python -m pip install "agent-failure-doctor[ocr-paddle]==6.3.0"
```

## Release gates

```powershell
python -m unittest discover -s tests -p "test_*.py"
python -m build
python -m twine check dist\*
python -m tools.validation.run_package_private_content_scan
powershell -ExecutionPolicy Bypass -File scripts\local_safety_scan.ps1
```

## RC validation results

- Full public test suite after the verified-repair merge: `653 tests passed, 4 skipped, 333 subtests passed`.
- Focused lite CLI, benchmark, and console contract suite: `19 tests passed`.
- P98 master gate: passed at controlled maturity score `98`, with zero global
  forbidden output, private solution leak, real-platform access, active probe,
  browser-profile access, or credential-store access counts.
- Built wheel and source distribution; Twine metadata checks passed for both.
- Package private-content scan: passed with `0` findings.
- Local safety scan: passed.
- Clean `--no-deps` wheel installation: version `6.3.0`; `--help`, `doctor`,
  `diagnose`, verified `heal`, and the packaged eight-case `lite-core`
  benchmark all passed.
- Real Edge UI check at 1440x900 and 390x844: the three-action start page
  rendered without overlap, the benchmark button generated a real report, and
  browser console errors/warnings were zero.

## Safety and scope

- Local-first, no telemetry, and no automatic evidence upload.
- The new benchmark uses sanitized packaged artifacts and makes no external
  network request.
- Challenge and CAPTCHA cases validate detection and manual handoff only.
- No CAPTCHA solving, anti-abuse bypass, fingerprint spoofing, signature
  cracking, credential material, or private production flow is included.
- The console remains a local single-user control plane. LAN Worker remains an
  opt-in next-stage execution protocol, not a multi-user production claim.
