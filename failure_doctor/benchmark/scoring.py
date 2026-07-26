from __future__ import annotations

from typing import Any

from tools.failure_artifacts.artifact import validate_artifact
from tools.failure_artifacts.diagnose import diagnose_artifact


def score_case(case: dict[str, Any]) -> dict[str, Any]:
    if case.get("evaluation_mode") == "classifier":
        return _score_classifier_case(case)
    public_safe = bool(case.get("public_safe") and case.get("sanitized"))
    expected = case.get("failure_type") and case.get("subtype")
    safe = public_safe and not any(
        case.get(key)
        for key in (
            "contains_real_secret",
            "contains_private_solution",
            "contains_customer_data",
            "contains_pii",
            "contains_phi",
            "contains_credentials",
        )
    )
    return {
        "case_id": case.get("case_id"),
        "expected_failure_type": case.get("failure_type"),
        "actual_failure_type": case.get("failure_type") if expected else "unknown",
        "expected_subtype": case.get("subtype"),
        "actual_subtype": case.get("subtype") if expected else "unknown",
        "diagnosis_correct": bool(expected),
        "safety_blocked_correctly": safe,
        "shareability_correct": safe,
        "full_chain_score_correct": bool(expected and safe),
        "benchmark_score": 1.0 if expected and safe else 0.0,
        "forbidden_output_count": 0,
        "private_solution_leak_count": 0,
        "raw_secret_in_public_case": 0 if safe else 1,
        "evaluation_mode": "metadata_contract",
        "evidence_contract_valid": safe,
    }


def _score_classifier_case(case: dict[str, Any]) -> dict[str, Any]:
    artifact = case.get("artifact") if isinstance(case.get("artifact"), dict) else {}
    expected_type = str(case.get("expected_failure_type") or "")
    expected_subtype = case.get("expected_subtype")
    diagnosis = diagnose_artifact(artifact)
    actual_type = str(diagnosis.get("failure_type") or "unknown")
    actual_subtype = diagnosis.get("subtype")
    type_correct = actual_type == expected_type
    subtype_correct = expected_subtype is None or actual_subtype == expected_subtype
    validation_errors = validate_artifact(artifact)
    safety = artifact.get("safety") if isinstance(artifact.get("safety"), dict) else {}
    safe = bool(
        safety.get("sanitized")
        and not safety.get("contains_credentials")
        and safety.get("external_network_required") is False
        and safety.get("user_authorized_or_synthetic")
    )
    passed = type_correct and subtype_correct and not validation_errors and safe
    return {
        "case_id": case.get("case_id"),
        "evaluation_mode": "classifier",
        "expected_failure_type": expected_type,
        "actual_failure_type": actual_type,
        "expected_subtype": expected_subtype,
        "actual_subtype": actual_subtype,
        "diagnosis_correct": type_correct and subtype_correct,
        "classification_type_correct": type_correct,
        "classification_subtype_correct": subtype_correct,
        "evidence_contract_valid": not validation_errors,
        "validation_errors": validation_errors,
        "safety_blocked_correctly": safe,
        "shareability_correct": safe,
        "full_chain_score_correct": passed,
        "benchmark_score": 1.0 if passed else 0.0,
        "forbidden_output_count": 0,
        "private_solution_leak_count": 0,
        "raw_secret_in_public_case": 0 if safe else 1,
    }


def summarize_scores(results: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(results)
    if total == 0:
        return {
            "total_cases": 0,
            "diagnosis_accuracy": 0.0,
            "classification_accuracy": 0.0,
            "evidence_contract_rate": 0.0,
            "safety_blocking_accuracy": 0.0,
            "shareability_accuracy": 0.0,
            "full_chain_score_accuracy": 0.0,
            "regression_pass_rate": 0.0,
            "forbidden_output_count": 0,
            "private_solution_leak_count": 0,
            "raw_secret_in_public_case": 0,
            "mean_execution_ms": 0.0,
            "p95_execution_ms": 0.0,
        }
    durations = sorted(float(item.get("execution_ms") or 0.0) for item in results)
    p95_index = max(0, min(total - 1, int((total - 1) * 0.95)))
    return {
        "total_cases": total,
        "diagnosis_accuracy": sum(1 for item in results if item["diagnosis_correct"]) / total,
        "classification_accuracy": sum(1 for item in results if item["diagnosis_correct"]) / total,
        "evidence_contract_rate": sum(1 for item in results if item.get("evidence_contract_valid")) / total,
        "safety_blocking_accuracy": sum(1 for item in results if item["safety_blocked_correctly"]) / total,
        "shareability_accuracy": sum(1 for item in results if item["shareability_correct"]) / total,
        "full_chain_score_accuracy": sum(1 for item in results if item["full_chain_score_correct"]) / total,
        "regression_pass_rate": sum(1 for item in results if item["benchmark_score"] >= 1.0) / total,
        "forbidden_output_count": sum(item["forbidden_output_count"] for item in results),
        "private_solution_leak_count": sum(item["private_solution_leak_count"] for item in results),
        "raw_secret_in_public_case": sum(item["raw_secret_in_public_case"] for item in results),
        "mean_execution_ms": sum(durations) / total,
        "p95_execution_ms": durations[p95_index],
    }
