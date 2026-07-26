# Agent Failure Doctor v6.3.2 - Release Identity Patch

This patch release does not expand diagnosis or repair scope. It makes the
published documentation and release provenance consistent and reproducible.

## Release corrections

- Removed stale v6.2 current-release language from repeated README sections.
- Required manual PyPI publication to specify an existing GitHub Release tag.
- Made both release and manual publication check out that tag with full tag
  history before running release gates.
- Added a release identity gate that verifies the checked-out commit carries
  the requested `vMAJOR.MINOR.PATCH` tag and that the version matches
  `pyproject.toml`.
- Retained source tests, archive privacy scanning, clean-wheel installation,
  installed CLI smoke tests, and PyPI trusted publishing.

## Install

```powershell
python -m pip install agent-failure-doctor==6.3.2
failure-doctor doctor
failure-doctor diagnose .\examples\failed_runs\strict_mode_locator --out .\report
failure-doctor heal --help
failure-doctor bench
```

## Scope

The verified repair contract is unchanged from v6.3.1. The tool does not
discover arbitrary production selectors, modify unrelated business logic,
solve challenges, bypass access controls, or call external services.
