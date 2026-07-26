# Agent Failure Doctor v6.3.1 - Verified Repair Release Hygiene

This patch release aligns the published documentation and release path with
the verified Playwright locator repair that shipped in v6.3.0. It adds no new
repair scope and makes no autonomous-healing claim.

## Included capability

`failure-doctor heal` accepts an eligible failure pack, an authorized project,
one exact old locator, one exact replacement, and a real test command. It backs
up the source, applies one unambiguous change, reruns the command, and keeps the
edit only when the command exits successfully. Failed verification rolls the
source back by default.

## Release corrections

- Moved verified repair from `Unreleased` into the stable release line.
- Updated README, changelog, release notes, validation dashboard, package
  metadata, and P98 release references to v6.3.1.
- Stopped benchmark runs from repeating on tag pushes.
- Reduced PyPI publication to the `release.published` path plus manual dispatch.
- Added Python 3.10 and 3.11 Ubuntu coverage while retaining Python 3.12 on
  Ubuntu, Windows, and macOS.
- Upgraded official GitHub Actions to Node.js 24 runtime versions.
- Added a publish-time source test gate, archive privacy scan, clean-wheel
  install, and installed `doctor -> diagnose -> heal -> bench` smoke.

## Install

```powershell
python -m pip install agent-failure-doctor==6.3.1
failure-doctor doctor
failure-doctor diagnose .\examples\failed_runs\strict_mode_locator --out .\report
failure-doctor heal --help
failure-doctor bench
```

## Scope

The repair executor does not discover arbitrary production selectors, modify
business logic, solve challenges, bypass access controls, or call external
services. LAN Worker remains experimental until a real two-computer acceptance
run verifies disconnect recovery, lease expiry, checkpoint resume, logs, and
evidence transfer.
