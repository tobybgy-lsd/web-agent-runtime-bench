# External Playwright Diagnose-Heal-Rerun Validation

Validation date: 2026-07-26

## Result

Agent Failure Doctor completed the same controlled workflow against three independent public Playwright repositories:

1. The repository's selected native test passed before mutation.
2. One existing locator was deliberately changed to a stale value.
3. The repository's native test failed and produced a real Playwright `trace.zip`.
4. `failure-doctor diagnose` classified the trace as `website_change / selector_drift` with 0.90 confidence.
5. `failure-doctor heal` made one exact locator replacement and ran the repository's native test command.
6. The rerun exited with code 0, the heal report was `verified`, and the target matched the pinned upstream commit again.

All three repositories passed this contract. The machine-readable record is `validation/external_playwright_repair_validation.json`.

## Repositories

| Repository | Pinned commit | Native test | Controlled drift | Result |
|---|---|---|---|---|
| [microsoft/playwright-examples](https://github.com/microsoft/playwright-examples) | `4eb82aedf58321da90332e5f7316b64d5914a6b1` | `tests/clock/clock.spec.ts`, `set fixed time` | `clock` to `clock-stale` | diagnose 0.90, heal verified, rerun 0 |
| [checkly/playwright-examples](https://github.com/checkly/playwright-examples) | `a42e8e455e53172155165d206700aba5143433ed` | `controlling-time/tests/control-time.spec.ts`, `control time` | `Start session` to `Start session stale` | diagnose 0.90, heal verified, rerun 0 |
| [blueimp/playwright-example](https://github.com/blueimp/playwright-example) | `cee2a75e98dca8c3ddbda097b2828688de467151` | `test/spec/session.spec.ts`, `session / logs in` | `#recipient` to `#recipient-stale` | diagnose 0.90, heal verified, rerun 0 |

The Microsoft example uses its published clock demo. The Checkly example uses its repository-managed local `http-server`. The blueimp example uses the repository's Python service directly because Docker was unavailable; the selected login test does not require its MailHog service.

## Defects Exposed

The external runs found three defects that local fixtures had not exposed:

- Heal eligibility rejected `website_change / selector_drift` because it checked only the top-level category. It now accepts an allowed locator subtype while keeping non-locator categories blocked.
- Source text was read with universal-newline conversion, so an exact repair could alter CRLF or the final newline. Source reads, backups, patches, and rollback now preserve the original byte-level newline form.
- The anti-bot classifier treated the short substring `x-s` inside ordinary CSS such as `box-shadow` as a dynamic signature marker. `X-S` now requires an independent header/token boundary.

Each defect has a focused regression test.

## Scope

This is external-repository mutation validation, not an organic production incident. It does not establish external user adoption, community adoption, unknown-application repair coverage, business-logic repair, or anti-bot bypass capability. No changes were pushed to the external repositories, and no credentials or real business data were used.
