# Verified Playwright Locator Repair

`failure-doctor heal` joins diagnosis, one exact source edit, a real rerun, and
before/after evidence into one conservative command.

## Contract

The command will modify source only when all of these are true:

- The failure report is `selector_drift`, `playwright_strict_mode_violation`, or
  `selector_syntax_error`.
- The target is a supported Python or JavaScript/TypeScript source file inside
  the authorized project.
- The old locator occurs exactly once in the selected file.
- The target is not a symlink.
- A Git target has no pre-existing uncommitted change unless the caller passes
  `--allow-dirty-target` explicitly.
- A real verification command is supplied with `--test-command`.

## Result states

| Status | Meaning |
| --- | --- |
| `planned` | Dry run only; no source was changed. |
| `verified` | The exact patch was applied, the real command exited `0`, and the command did not alter the patched source. |
| `failed_rolled_back` | The real command failed and the original source was restored. |
| `failed_patch_retained` | The real command failed and `--keep-failed-patch` explicitly retained the edit. |
| `manual_restore_required` | The test command changed the target source, so automatic rollback was blocked to avoid overwriting concurrent work. |

Only `verified` means the repair passed its execution contract. A generated
patch, a diagnosis, or an edited file is never reported as a successful repair.

## Example

```powershell
failure-doctor heal .\test-results\checkout-failure `
  --project . `
  --target tests\checkout.spec.ts `
  --old-locator "button.old-submit" `
  --new-locator "button[data-testid=submit]" `
  --out .\outputs\checkout-heal `
  --test-command npx playwright test tests\checkout.spec.ts
```

Review `heal_report.json`, `heal_report.md`, `locator.patch`, `backup/`, and
`runs/after-rerun/`. Run with `--dry-run` first when the replacement needs human
review.

This command does not solve challenges, bypass access controls, change browser
fingerprints, extract credentials, or infer a replacement selector from private
production pages.
