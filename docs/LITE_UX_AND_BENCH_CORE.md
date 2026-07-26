# Lite UX and Bench Core

Version 6.3 keeps the existing RPA and adapter implementation while making the
common local workflow smaller and easier to verify.

## Entry points

```powershell
failure-doctor doctor
failure-doctor diagnose <failure-pack> --out <report-dir>
failure-doctor bench
failure-doctor console --mode lite
failure-doctor advanced
```

`doctor` checks the selected workspace, optional Python modules, and local tool
executables without making a network request. `advanced` exposes the existing
legacy parser; it is not a second implementation.

## Install profiles

The base wheel remains dependency-light. Optional extras declare where each
runtime capability belongs:

| Profile | Extra | Purpose |
| --- | --- | --- |
| Core | none | diagnosis, reports, offline benchmark, local console |
| Web | `web` | Playwright runner and spreadsheet-backed Web jobs |
| Android | `android` | Appium Python client; ADB/Appium/scrcpy executables are checked separately |
| OCR | `ocr-paddle` | PaddleOCR and PaddlePaddle |
| Enterprise | `enterprise` | integration boundary; no mandatory third-party service |

## Benchmark contract

`lite-core` contains eight sanitized artifact files covering hydration timing,
expired authentication, challenge-wall detection, download failure, file
chooser upload, popup/new-page handling, selector drift, and storage-state
domain mismatch.

Expected labels are stored independently of the artifacts. Every case is sent
through the real diagnosis classifier, then compared with that expectation.
The report includes:

- case pass rate;
- classification accuracy;
- evidence-contract rate;
- mean and p95 diagnosis latency;
- proof that the suite did not request an external network resource.

The benchmark does not claim task-completion quality on a live website. It is a
repeatable local diagnosis benchmark.

## Console modes

- `lite`: three-action start page plus all existing sections in the sidebar.
- `diagnose`: opens the diagnosis surface.
- `bench`: exposes only the offline benchmark start page.
- `full`: opens the existing full RPA control surface.

Mode selection is injected by the server. Browser requests cannot promote a
restricted console mode.
