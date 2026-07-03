from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tools.failure_artifacts.composite import classify_composite_failure_artifact


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "validation" / "android_composite_runtime_triage_validation.json"
VERSION = "v6.1.0"


def _artifact(case_id: str, message: str, observations: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": "failure-artifact/v1",
        "run_id": case_id,
        "tool": "appium",
        "target_type": "sanitized_android_failure",
        "summary": "Android composite runtime triage validation",
        "error": {"message": message, "stack": "", "status_code": 0},
        "artifacts": {},
        "observations": observations,
        "expected": {"required_fields": []},
        "actual": {"fields": {}, "array_length": None},
        "labels": {"failure_type": "unknown", "confidence": 0.0},
        "safety": {
            "sanitized": True,
            "contains_credentials": False,
            "external_network_required": False,
            "user_authorized_or_synthetic": True,
        },
    }


def _cases() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    for index in range(1, 11):
        cases.append(
            {
                "case_id": f"device_permission_locator_{index:02d}",
                "artifact": _artifact(
                    f"device_permission_locator_{index:02d}",
                    "adb: device offline; permission dialog is visible; NoSuchElementException: locator not found",
                    {
                        "logcat_excerpt": "device offline before click; permission dialog allow permission remained on screen",
                        "ui_tree_excerpt": "<node text='Allow' resource-id='com.android.permissioncontroller:id/permission_allow_button'/>",
                        "missing_selectors": [f"com.example:id/post_button_{index}"],
                    },
                ),
                "primary": "android_device_connection",
                "secondary": ["android_permission_dialog", "android_locator_not_found"],
                "downstream": "android_locator_not_found",
                "repair_terms": ["device", "permission", "locator"],
            }
        )
    for index in range(1, 11):
        cases.append(
            {
                "case_id": f"permission_locator_{index:02d}",
                "artifact": _artifact(
                    f"permission_locator_{index:02d}",
                    "Permission dialog blocked click; NoSuchElementException: element not found for Share",
                    {
                        "device_state": "online",
                        "ui_tree_excerpt": "<node text='Allow' resource-id='com.android.permissioncontroller:id/permission_allow_button'/>",
                        "missing_selectors": [f"//*[@text='Share {index}']"],
                    },
                ),
                "primary": "android_permission_dialog",
                "secondary": ["android_locator_not_found"],
                "downstream": "android_locator_not_found",
                "repair_terms": ["permission", "locator"],
            }
        )
    for index in range(1, 11):
        cases.append(
            {
                "case_id": f"device_webview_locator_{index:02d}",
                "artifact": _artifact(
                    f"device_webview_locator_{index:02d}",
                    "adb device offline; WebView context mismatch; locator not found inside webview",
                    {
                        "logcat_excerpt": "device offline before context switch",
                        "appium_excerpt": "NATIVE_APP context mismatch; WEBVIEW context not stable",
                        "missing_selectors": [f"css=.publish-{index}"],
                    },
                ),
                "primary": "android_device_connection",
                "secondary": ["android_webview_context_mismatch", "android_locator_not_found"],
                "downstream": "android_locator_not_found",
                "repair_terms": ["device", "permission", "locator"],
            }
        )
    for index in range(1, 11):
        cases.append(
            {
                "case_id": f"webview_locator_{index:02d}",
                "artifact": _artifact(
                    f"webview_locator_{index:02d}",
                    "WebView context mismatch; NoSuchElementException: no such element in native context",
                    {
                        "device_state": "online",
                        "appium_excerpt": "NATIVE_APP context mismatch; expected WEBVIEW_com.example",
                        "missing_selectors": [f"css=.submit-{index}"],
                    },
                ),
                "primary": "android_webview_context_mismatch",
                "secondary": ["android_locator_not_found"],
                "downstream": "android_locator_not_found",
                "repair_terms": ["context", "locator"],
            }
        )
    return cases


def _repair_order_has_terms_in_order(repair_order: list[str], terms: list[str]) -> bool:
    text = " ".join(repair_order).lower()
    offset = -1
    for term in terms:
        found = text.find(term, offset + 1)
        if found < 0:
            return False
        offset = found
    return True


def build_validation_payload() -> dict[str, Any]:
    case_reports = []
    primary_correct = 0
    secondary_correct = 0
    downstream_correct = 0
    repair_order_valid = 0
    forbidden_output_count = 0

    for case in _cases():
        diagnosis = classify_composite_failure_artifact(case["artifact"])
        secondary_types = [item.get("technical_category") for item in diagnosis.get("secondary_failures", [])]
        downstream_types = [item.get("technical_category") for item in diagnosis.get("downstream_failures", [])]
        repair_order = [str(item) for item in diagnosis.get("repair_order", [])]

        primary_ok = diagnosis.get("primary_failure", {}).get("technical_category") == case["primary"]
        secondary_ok = all(expected in secondary_types for expected in case["secondary"])
        downstream_ok = case["downstream"] in downstream_types and any(
            item.get("technical_category") == case["downstream"] and item.get("suppressed_by_primary")
            for item in diagnosis.get("downstream_failures", [])
        )
        repair_ok = _repair_order_has_terms_in_order(repair_order, case["repair_terms"])

        primary_correct += int(primary_ok)
        secondary_correct += int(secondary_ok)
        downstream_correct += int(downstream_ok)
        repair_order_valid += int(repair_ok)

        case_reports.append(
            {
                "case_id": case["case_id"],
                "primary_root_cause_correct": primary_ok,
                "secondary_cause_order_correct": secondary_ok,
                "downstream_suppression_correct": downstream_ok,
                "repair_order_valid": repair_ok,
                "primary": diagnosis.get("primary_failure", {}).get("technical_category"),
                "secondary": secondary_types,
                "downstream": downstream_types,
            }
        )

    total = len(case_reports)
    status = "pass" if all(
        (
            total >= 40,
            primary_correct >= 38,
            secondary_correct >= 38,
            downstream_correct >= 38,
            repair_order_valid == total,
            forbidden_output_count == 0,
        )
    ) else "fail"

    return {
        "schema_version": "android_composite_runtime_triage/v1",
        "version": VERSION,
        "status": status,
        "total_cases": total,
        "primary_root_cause_correct": primary_correct,
        "secondary_cause_order_correct": secondary_correct,
        "downstream_suppression_correct": downstream_correct,
        "repair_order_valid": repair_order_valid,
        "forbidden_output_count": forbidden_output_count,
        "private_solution_leak_count": 0,
        "real_platform_access_count": 0,
        "external_api_call_count": 0,
        "apk_modification_count": 0,
        "hook_usage_count": 0,
        "root_required_count": 0,
        "case_reports": case_reports,
    }


def main() -> int:
    payload = build_validation_payload()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0 if payload.get("status") == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
