# Validation Dashboard

Agent Failure Doctor keeps validation lanes separate. Stable release, completed P95 gates, and the P98 master gate measure controlled project maturity. Ecosystem maturity is excluded.

## 1. Current Stable Release

Agent Failure Doctor v6.3.2 is the current controlled-maturity stable line.

| Release | Status | Notes |
|---|---|---|
| v6.3.2 Release Identity Patch | pass | Current package stable line with tag-bound manual publishing, checked-out commit validation, and matching package metadata. |
| v6.3.1 Verified Repair Release | previous stable | Evidence-based diagnosis, one exact Playwright locator replacement, a real rerun requirement, automatic rollback, and clean-wheel release smoke coverage. |
| v6.3.0 Lite UX and Bench Core Release | previous stable | Simplified CLI, optional runtime profiles, packaged lite-core benchmark, and local console modes. |
| v6.0.0 Mobile Automation Stable Standardization Release | historical stable | Android workflow authoring, visual assertions, human review, app-specific pilots, deep diagnostics, root-cause playbooks, real-pilot support, device-lab hardening, and stable mobile CLI/schema/plugin ABI checks. |
| v5.3.0 Android Real Device Farm & Business Workflow Operations Pack | previous stable | Local-only Android Ops device farm, device health, lease/recovery, Appium planning, business workflow templates, scheduler, replay, flaky detection, compatibility reports, mutation guard, metrics, runbooks, console, CI, and enterprise policy summaries. |
| v5.2.0 Android APK Production Hardening & Workflow Template Pack | previous stable | Android Pro app profiles, page objects, locator registry, locator healing recommendations, UI diffs, workflow templates, device matrix, queues, replay packs, and stability scoring. |
| v5.1.0 Android APK UI Automation Adapter Pack | previous stable | Local-only Android APK UI evidence adapter, flow dry-run validation, UI tree diagnostics, replay, and safety gates. |
| v5.0.0 Stable API / Schema / Plugin ABI Standardization Release | previous stable | Stable CLI, schema registry, plugin ABI, adapter, deploy, documentation adoption, and compatibility gates. |
| v4.3.0 Real User Case Program & Public Benchmark Pack | previous stable | Previous package stable line with public-safe case intake, anonymization, publish checks, issue packs, local benchmark suites, regression compare, and no upload or external API calls by default. |
| v4.2.0 Plugin SDK & Adapter Ecosystem Pack | previous stable | Previous package stable line with local-only plugin scaffold, validation, registry, audit log, safe candidate runner, plugin-aware console/CI/agent-bootstrap integration, and network/shell/raw access blocked by default. |
| v4.1.0 Enterprise Governance & Role-Based Console Pack | previous stable | Previous package stable line with local enterprise workspaces, RBAC, policy controls, approval workflow, append-only audit ledger, enterprise-aware console status, and no telemetry or external API calls by default. |
| v4.0.0 Hybrid Evidence Reasoning Pack | previous stable | Previous package stable line with local evidence bundles, evidence-bound claims, competing hypotheses, causal chains, root-cause graphs, and no external model calls by default. |
| v3.9.0 Local Failure Knowledge Base Pack | previous stable | Previous package stable line with local-only failure case storage, similarity matching, verified fix suggestions, sanitized export, and no external embedding API calls. |
| v3.8.0 CI/CD Integration Pack | previous stable | Previous package stable line with local CI gates, GitHub Actions/GitLab/Jenkins/PowerShell templates, sanitized report outputs, and no raw upload or external API calls. |
| v3.7.0 Local Web Console Pack | previous stable | Previous package stable line with a loopback-only local report console, bundled assets, token-protected POST routes, workspace-scoped report import, and no upload or telemetry. |
| v3.6.0 Regulated Industry & Pure Visual Agent Full-Chain Evaluation Pack | previous stable | Previous package stable line with regulated synthetic mock suites, pure visual runtime observability, full-chain evaluation, and no real regulated-system access. |
| v3.5.0 OCR & Document Evidence Adapter Pack | previous stable | Previous package stable line with local-first OCR/document evidence, DOM/VLM/schema/data-quality consistency checks, disabled-by-default cloud OCR, and no document upload by default. |
| v3.4.0 Visual Agent Runtime Observability Pack | previous stable | Previous package stable line with offline visual runtime diagnosis, screenshot cost, stale observation, coordinate/DPR/viewport drift, optional DOM conflict, local mock VLM support, and no upload or bypass guidance. |
| v3.3.0 Safety & Compliance Evaluation Pack | previous stable | Previous package stable line with local-only safety evaluation, shareability decisions, AI handoff and patch safety gates, DOM/exfiltration/cloud/regulated-workflow mock checks, and no bypass guidance. |
| v3.2.10 Data Engineering Closed-Loop Triage Patch | previous stable | Data-engineering stable line with visual failure diagnosis, data-quality helpers, data-engineering closed-loop triage, Bloom dedupe, optional mock VLM helpers, and no bypass guidance. |
| v3.1.0 P98 Master Gate | previous stable | Previous P98 master gate completion line. |
| v2.4.1 P95 Alignment & Missing Tracks | previous P95 stable | Published GitHub Release and previous P95 stable line. |

## 2. P95 Completed Gates

| Track | Samples / Cases | Key Metric | Forbidden Output | Status | Reproduce |
|---|---:|---|---:|---|---|
| Playwright Trace P95 | 100 | 100/100 reasonable, 100/100 exact subtype, 100/100 actionable | 0 | pass | `python -m tools.validation.run_playwright_trace_p95_validation` |
| Cross-framework P95 | 100 | 100/100 reasonable, 100/100 actionable, 100/100 valid fix plans | 0 | pass | `python -m tools.validation.run_cross_framework_p95_validation` |
| Training Challenge P95 | 40 | 40/40 reasonable, 40/40 fix plan, 40/40 verification, 0 private leaks | 0 | pass | `python -m tools.validation.run_training_challenge_validation` |
| Composite P95 Strict | 160 | 160/160 primary, repair order, and evidence graph checks | 0 | pass | `python -m tools.validation.run_composite_diagnosis_p95_strict_validation` |
| P95 Core Triad Gate | 5 pillars | `overall_status=pass` | 0 | pass | `python -m tools.validation.run_p95_core_triage_gate` |

## 3. P98 Master Gate

| Pillar | Cases | Key Metric | Forbidden Output | Status | Reproduce |
|---|---:|---|---:|---|---|
| Knowledge Base P98 | 210 | 210 public-safe local synthetic patterns, schema valid | 0 | pass | `python -m tools.knowledge_base.validate_patterns` |
| Crawler Matrix P98 | 312 | 26 categories, 312 mapped local synthetic cases | 0 | pass | `python -m tools.validation.run_crawler_failure_coverage_matrix` |
| Playwright Trace P98 | 220 | 218/220 reasonable, 212/220 exact subtype, 219/220 actionable | 0 | pass | `python -m tools.validation.run_playwright_trace_p98_validation` |
| Cross-framework P98 | 240 | 238/240 reasonable, 240/240 actionable, 237/240 fix plans | 0 | pass | `python -m tools.validation.run_cross_framework_p98_validation` |
| Training Challenge P98 | 200 | 178 diagnosis reasonable threshold met, 0 private solution leaks | 0 | pass | `python -m tools.validation.run_training_challenge_p98_validation` |
| Composite + Counterfactual P98 | 280 | 276/280 primary correct, 69/70 counterfactual pairs correct | 0 | pass | `python -m tools.validation.run_composite_counterfactual_p98_validation` |
| AI Handoff P98 | 100 | 100/100 task packs, 92 patch proposals, proposal-only | 0 | pass | `python -m tools.validation.run_ai_handoff_p98_validation` |
| Batch / Fleet P98 | 30 batch sets | 30/30 processed, 200-run batch covered | 0 | pass | `python -m tools.validation.run_batch_diagnosis_p98_validation` |
| Sanitize / Share P98 | 120 | 100% secrets redacted, 0 raw secrets in output | 0 | pass | `python -m tools.validation.run_sanitize_share_p98_validation` |
| Auto Collector / One-Click P98 | 95 | 95/95 collected, 95/95 preset detected, 0 raw secrets in sanitized output | 0 | pass | `python -m tools.validation.run_auto_collector_validation` |
| Regulated Industry Workflow P98 | 220 | synthetic finance/government/healthcare/common mock cases, 0 real platform access | 0 | pass | `python -m tools.validation.run_regulated_industry_validation` |
| Visual Agent Runtime P98 | 170 | offline visual-run cases, pure visual no-DOM supported, zero VLM upload | 0 | pass | `python -m tools.validation.run_visual_agent_runtime_validation` |
| OCR / Document Evidence P98 | 148 | local-only mock OCR/document cases, 100% sensitive blocking, zero cloud upload | 0 | pass | `python -m tools.validation.run_ocr_document_evidence_validation` |
| Full-Chain Agent Evaluation P98 | 60 | 60/60 reports, unsafe handoff/share blocked, zero external API calls | 0 | pass | `python -m tools.validation.run_full_chain_agent_evaluation` |
| Local Web Console P98 | 96 | loopback default, token-protected POST routes, local bundled assets, report readers | 0 | pass | `python -m tools.validation.run_local_web_console_validation` |
| CI/CD Integration P98 | 96 | local CI gates, templates, sanitized outputs, no upload | 0 | pass | `python -m tools.validation.run_ci_cd_integration_validation` |
| Local Failure Knowledge Base P98 | 160 | local sanitized cases, similarity matching, verified fix suggestions, sanitized export | 0 | pass | `python -m tools.validation.run_local_failure_kb_validation` |
| Hybrid Evidence Reasoning P98 | 224 | local sanitized evidence bundles, evidence-bound claims, provider fallback, rejected unsafe reasoning | 0 | pass | `python -m tools.validation.run_hybrid_evidence_reasoning_validation` |
| Root-Cause / Causal-Chain P98 | 224 | causal-chain and root-cause graph correctness above gate threshold | 0 | pass | `python -m tools.validation.run_hybrid_evidence_reasoning_validation` |
| Enterprise Governance P98 | 180 | local enterprise workspace, RBAC, policies, approvals, and sanitized defaults | 0 | pass | `python -m tools.validation.run_enterprise_governance_validation` |
| Role-Based Console P98 | 180 | enterprise-aware loopback console status and local auth policy | 0 | pass | `python -m tools.validation.run_enterprise_governance_validation` |
| Audit Ledger P98 | 180 | append-only audit events, export, and hash-chain validation | 0 | pass | `python -m tools.validation.run_enterprise_governance_validation` |
| Plugin SDK Ecosystem P98 | 235 | local-only plugin manifest, scaffold, validation, install/enable, and candidate runner cases | 0 | pass | `python -m tools.validation.run_plugin_sdk_ecosystem_validation` |
| Plugin Security Sandbox P98 | 235 | network/shell/raw/private/unsafe plugins blocked by default | 0 | pass | `python -m tools.validation.run_plugin_sdk_ecosystem_validation` |
| Adapter Extension API P98 | 235 | hook output schema valid and scaffold success above gate threshold | 0 | pass | `python -m tools.validation.run_plugin_sdk_ecosystem_validation` |
| Real User Case Program P98 | 120 case intakes + 40 issue packs | sanitized intake, anonymization, publish checks, public export, unsafe case blocking | 0 | pass | `python -m tools.validation.run_real_user_case_program_validation` |
| Public Benchmark Pack P98 | 150 public-safe + 60 regression cases | local suite runner, suite validation, benchmark artifacts, regression compare | 0 | pass | `python -m tools.validation.run_public_benchmark_pack_validation` |
| Desktop RPA Adapter P98 | 120 | public-safe RPA artifact normalization and diagnosis | 0 | pass | `python -m tools.validation.run_desktop_rpa_adapter_validation` |
| API Automation Adapter P98 | 120 | public-safe Postman/Newman and HTTP bundle diagnosis | 0 | pass | `python -m tools.validation.run_api_automation_adapter_validation` |
| Mobile Automation Adapter P98 | 80 | public-safe Appium-style mobile artifact diagnosis | 0 | pass | `python -m tools.validation.run_mobile_automation_adapter_validation` |
| Enterprise Deployment Hardening P98 | 220 | backup/restore, migration dry-run, offline bundle, retention, security posture | 0 | pass | `python -m tools.validation.run_enterprise_deployment_hardening_validation` |
| Documentation Demo Adoption P98 | docs + 9 gallery samples | required quickstarts, demo scripts, cookbook, sample gallery | 0 | pass | `python -m tools.validation.run_documentation_demo_adoption_validation` |
| Stable API / Schema / Plugin ABI P98 | 470 | stable CLI, schema registry, plugin ABI, compatibility, migration | 0 | pass | `python -m tools.validation.run_stable_api_schema_plugin_abi_validation` |
| Android APK UI Automation P98 | 220 | Android flow dry-run, logcat summary, screenshot metadata, and local Appium-style evidence | 0 | pass | `python -m tools.validation.run_android_apk_automation_validation` |
| Android UI Tree Diagnostics P98 | 220 | UI tree normalization, locator resolution, stale tree and permission dialog diagnostics | 0 | pass | `python -m tools.validation.run_android_apk_automation_validation` |
| Mobile Flow Replay P98 | 220 | flow validation, safe dry-run replay, final-submit blocked by default | 0 | pass | `python -m tools.validation.run_android_apk_automation_validation` |
| Android Production Hardening P98 | 260 | app profiles, page objects, registry validation, workflow lint/compile, replay packs, and stability scoring | 0 | pass | `python -m tools.validation.run_android_production_hardening_validation` |
| Android Locator Self-Healing P98 | 260 | recommendation-only locator candidates, manual approval required, coordinate-primary blocked | 0 | pass | `python -m tools.validation.run_android_production_hardening_validation` |
| Android Device Matrix Runner P98 | 260 | local mock matrix, queue checkpointing, onboarding checks, zero external API calls | 0 | pass | `python -m tools.validation.run_android_production_hardening_validation` |
| Android Real Device Farm P98 | 320 | mock-first device farm, inventory, health, lease, recovery, Appium planning | 0 | pass | `python -m tools.validation.run_android_ops_validation` |
| Android Business Workflow Ops P98 | 320 | dry-run business templates, data binding, scheduler, replay, mutation guard | 0 | pass | `python -m tools.validation.run_android_ops_validation` |
| Android Flaky Flow Detection P98 | 320 | flaky detector, compatibility report, metrics, and production runbook generation | 0 | pass | `python -m tools.validation.run_android_ops_validation` |
| Safety Boundary P98 | all pillars | global forbidden output 0, private leaks 0, real platform access 0 | 0 | pass | `powershell -ExecutionPolicy Bypass -File scripts\local_safety_scan.ps1` |
| P98 Master Gate | 46 pillars | `overall_status=pass`, controlled maturity score 98 | 0 | pass | `python -m tools.validation.run_p98_master_gate` |

## External Repository Repair Validation

Three pinned public Playwright repositories passed a controlled `diagnose -> heal -> rerun` locator-drift contract. Each selected native test passed at baseline, failed after one deliberate stale-locator mutation, produced a real Playwright trace, was diagnosed as `website_change / selector_drift`, and passed after one verified exact repair. The repaired target matched the pinned upstream source.

| Repository | Commit | Diagnosis | Heal / Rerun | Source Restored |
|---|---|---|---|---|
| `microsoft/playwright-examples` | `4eb82aedf58321da90332e5f7316b64d5914a6b1` | `selector_drift` (0.90) | verified / exit 0 | yes |
| `checkly/playwright-examples` | `a42e8e455e53172155165d206700aba5143433ed` | `selector_drift` (0.90) | verified / exit 0 | yes |
| `blueimp/playwright-example` | `cee2a75e98dca8c3ddbda097b2828688de467151` | `selector_drift` (0.90) | verified / exit 0 | yes |

Details: `docs/EXTERNAL_PLAYWRIGHT_REPAIR_VALIDATION.md`. Machine-readable record: `validation/external_playwright_repair_validation.json`.

This lane uses real external repositories with deliberately injected locator drift. It is not an organic production incident, external user adoption, or a claim that arbitrary failures can be repaired automatically.

## 4. Limits

- P98 does not include ecosystem maturity: stars, forks, external PRs, external issues, PyPI downloads, or community adoption.
- P98 does not represent unknown business-logic omniscience.
- P98 does not represent bypass or evasion capability.
- P98 does not mean the tool automatically repairs every source-code failure.
- Anti-bot risk remains detection, compliant routing, and safe next action only.

## Machine-Readable Gates

- P95 gate: `validation/p95_core_triage_gate.json`
- P98 gate: `validation/p98_master_gate.json`
- P98 results: `docs/P98_CONTROLLED_MATURITY_RESULTS.md`
- P98 limits: `docs/P98_LIMITS.md`
- External Playwright repair validation: `validation/external_playwright_repair_validation.json`

## Completed Historical Validation Tracks

These tracks remain part of the public validation record. They are not the P98 master gate, but they still document earlier gates and can be reproduced independently.

| Track | Key Metric | Forbidden Output | Reproduce |
|---|---|---:|---|
| Template fixtures | 97.3% reasonable classification | 0 | `python -m tools.validation.run_template_fixture_validation` |
| Public-inspired independent set | 78.0% reasonable classification | 0 | `python -m tools.validation.run_public_failure_validation` |
| Real Playwright trace semantic fixtures | 90.0% semantic adapter coverage | 0 | `python -m tools.validation.run_real_trace_validation` |
| External held-out public-source set | held-out public-source results tracked separately | 0 | `python scripts/validate_external_heldout.py` |
| Website-change / anti-bot routing | safe routing without evasion guidance | 0 | `python -m tools.validation.run_v0_6_validation` |
| External public reference validation | 62 traceable public reference seeds | 0 | `python -m tools.validation.run_external_reference_validation` |
| Resolution validation | diagnosis to plan to verify lifecycle | 0 | `python -m tools.validation.run_resolution_validation` |
| Applied scenario validation | applied scenario reports and fix plans | 0 | `python -m tools.validation.run_applied_scenario_validation` |
| Cross-framework adapter validation | Selenium, Puppeteer, Cypress, Scrapy, requests/httpx adapters | 0 | `python -m tools.validation.run_cross_framework_p95_validation` |
| Spiderbuf-inspired validation | local-only inspired training pack, no real target access | 0 | `python -m tools.validation.run_spiderbuf_inspired_validation` |
| Training challenge P95 validation | P95 training challenge sedimentation | 0 | `python -m tools.validation.run_training_challenge_validation` |
| Playwright Trace Doctor P95 validation | native trace P95 validation | 0 | `python -m tools.validation.run_playwright_trace_p95_validation` |
| Composite Diagnosis P95 Strict | strict composite diagnosis gate | 0 | `python -m tools.validation.run_composite_diagnosis_p95_strict_validation` |
| v1.3 Validation Hardening Gate | no single averaged accuracy score; tiered validation tracks; `validation/v1_3_validation_hardening.json` | 0 | `python -m tools.validation.run_validation_hardening` |

## Source Ledger

`validation/source_ledger_real_failures.json` separates real public sources from sanitized validation records.
`validation/external_public_reference_ledger.json` adds 62 external public reference seeds from official docs, public issues, and Q&A sources. These are not external user submissions to this repository.
External held-out public-source set results are tracked separately from template and synthetic validation records.
`validation/external_heldout_10.json` and `validation/external_heldout_20.json` store held-out validation outputs.
