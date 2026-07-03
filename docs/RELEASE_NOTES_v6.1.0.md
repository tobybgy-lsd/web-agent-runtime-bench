# Agent Failure Doctor v6.1.0 - Composite Diagnosis Runtime Triage Release

This release adds Android/APK composite runtime triage for realistic multi-factor
automation failures. It keeps the v6.0 mobile automation stable line and adds
evidence-based primary cause, secondary cause, downstream symptom, and repair
order ranking.

## What changed

- Added Android runtime evidence extraction for device connection, permission
  dialog, WebView context, and locator failure signals.
- Added Android-specific classification rules for composite diagnosis.
- Added causal graph and policy rules that suppress downstream locator symptoms
  when device, permission, or context blockers explain the failure.
- Added a 40-case local validation runner and P98 pillar for
  `android_composite_runtime_triage`.

## Install

```powershell
python -m pip install agent-failure-doctor==6.1.0
failure-doctor --help
```

## Reproduce

```powershell
python -m tools.validation.run_android_composite_runtime_triage_validation
python -m tools.validation.run_p98_master_gate
python -m tools.validation.run_package_private_content_scan
powershell -ExecutionPolicy Bypass -File scripts\local_safety_scan.ps1
```

## Safety

- Local synthetic validation only.
- No external upload or telemetry.
- No real-platform access.
- No browser profile or credential store reads.
- No private solver, training solution, or anti-abuse bypass content.

## Known limits

- This release ranks causes and repair order; it does not automatically mutate
  a real Android app or apply fixes.
- Public examples remain mock or synthetic.
