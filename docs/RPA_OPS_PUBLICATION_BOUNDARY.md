# RPA Ops Publication Boundary

The public repository contains the reusable local control-plane framework, not
an exported copy of a real operator workstation.

## Public-safe

- Web RPA step, variable, wait, verification, queue, and evidence contracts.
- Local console authentication, CSRF protection, button-state contracts, and
  negative tests that prevent fake success.
- Optional browser-backend capability detection.
- Sanitized unit tests and generic documentation.
- Dry-run-first safety gates and manual-review states.

## Local-only

- Real Feishu App IDs, App Secrets, webhooks, Base tokens, table IDs, and rows.
- Browser profiles, cookies, passwords, storage-state files, and login sessions.
- Real merchant-console or social-platform flows and account switching rules.
- Device serials, APK recordings, screenshots, UI trees, and ADB/Appium outputs.
- LAN controller commands, host addresses, shared-folder credentials, and logs.
- Generated evidence, queue checkpoints, console workspaces, and release zips.

## Release gate

Build from a clean Git commit or clean worktree, never from the operator's dirty
runtime directory. Before publishing, run:

```powershell
python -m build
python -m tools.validation.run_package_private_content_scan
python -m pytest tests -q
```

The package scan must report `private_content_found = 0`. A passing source-tree
test alone is not enough because setuptools can discover untracked Python
packages from a dirty workspace.
