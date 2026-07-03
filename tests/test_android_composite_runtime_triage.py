import unittest

from tools.failure_artifacts.composite import classify_composite_failure_artifact


def artifact(message: str, observations=None):
    return {
        "schema_version": "failure-artifact/v1",
        "run_id": "android_composite_runtime_triage",
        "tool": "appium",
        "target_type": "sanitized_android_failure",
        "summary": "Android composite triage test",
        "error": {"message": message, "stack": "", "status_code": 0},
        "artifacts": {},
        "observations": observations or {},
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


class AndroidCompositeRuntimeTriageTests(unittest.TestCase):
    def test_device_offline_outranks_permission_dialog_and_locator_drift(self):
        sample = artifact(
            "adb: device offline; permission dialog is visible; NoSuchElementException: locator not found for post button",
            {
                "logcat_excerpt": "device offline before click; permission dialog allow permission remained on screen",
                "ui_tree_excerpt": "<node text='Allow' resource-id='com.android.permissioncontroller:id/permission_allow_button'/>",
                "missing_selectors": ["com.example:id/post_button"],
            },
        )

        diagnosis = classify_composite_failure_artifact(sample)
        secondary_types = {item["technical_category"]: item for item in diagnosis["secondary_failures"]}
        repair_text = " ".join(diagnosis["repair_order"]).lower()

        self.assertEqual(diagnosis["diagnosis_mode"], "composite")
        self.assertEqual(diagnosis["primary_failure"]["technical_category"], "android_device_connection")
        self.assertEqual(diagnosis["primary_failure"]["subtype"], "android_device_offline")
        self.assertIn("android_permission_dialog", secondary_types)
        self.assertIn("android_locator_not_found", secondary_types)
        self.assertEqual(secondary_types["android_locator_not_found"]["relationship_to_primary"], "suppressed_downstream")
        self.assertTrue(secondary_types["android_locator_not_found"].get("suppressed_by_primary"))
        self.assertEqual(diagnosis["downstream_failures"][0]["technical_category"], "android_locator_not_found")
        self.assertLess(repair_text.index("device"), repair_text.index("permission"))
        self.assertLess(repair_text.index("permission"), repair_text.index("locator"))

    def test_permission_dialog_outranks_locator_when_device_is_online(self):
        sample = artifact(
            "Permission dialog blocked click; NoSuchElementException: element not found for Share",
            {
                "device_state": "online",
                "ui_tree_excerpt": "<node text='Allow' resource-id='com.android.permissioncontroller:id/permission_allow_button'/>",
                "missing_selectors": ["//*[@text='Share']"],
            },
        )

        diagnosis = classify_composite_failure_artifact(sample)
        secondary_types = {item["technical_category"]: item for item in diagnosis["secondary_failures"]}

        self.assertEqual(diagnosis["primary_failure"]["technical_category"], "android_permission_dialog")
        self.assertIn("android_locator_not_found", secondary_types)
        self.assertEqual(secondary_types["android_locator_not_found"]["relationship_to_primary"], "suppressed_downstream")
        self.assertTrue(secondary_types["android_locator_not_found"].get("suppressed_by_primary"))
        self.assertIn("permission", " ".join(diagnosis["repair_order"]).lower())
        self.assertIn("locator", " ".join(diagnosis["repair_order"]).lower())


if __name__ == "__main__":
    unittest.main()
