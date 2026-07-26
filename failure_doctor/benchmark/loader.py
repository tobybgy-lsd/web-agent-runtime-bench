from __future__ import annotations

from pathlib import Path
from typing import Any

from failure_doctor.cases.models import read_json

from .models import LITE_CORE_EXPECTATIONS, SUPPORTED_SUITES, synthetic_case


def load_suite(suite: str | Path) -> list[dict[str, Any]]:
    value = str(suite)
    if value == "lite-core":
        root = Path(__file__).resolve().parent / "suites" / "lite_core"
        cases: list[dict[str, Any]] = []
        for case_id, (failure_type, subtype) in LITE_CORE_EXPECTATIONS.items():
            artifact_path = root / case_id / "failure_artifact.json"
            cases.append(
                {
                    "case_id": case_id,
                    "suite": value,
                    "evaluation_mode": "classifier",
                    "expected_failure_type": failure_type,
                    "expected_subtype": subtype,
                    "artifact": read_json(artifact_path),
                    "artifact_path": str(artifact_path),
                }
            )
        return cases
    if value in SUPPORTED_SUITES:
        count = 150 if value == "public-safe" else 60
        return [synthetic_case(f"{value.replace('-', '_')}_{idx + 1:03d}", value, idx) for idx in range(count)]
    root = Path(suite)
    cases: list[dict[str, Any]] = []
    for manifest in sorted(root.rglob("case_manifest.json")):
        cases.append(read_json(manifest))
    return cases
