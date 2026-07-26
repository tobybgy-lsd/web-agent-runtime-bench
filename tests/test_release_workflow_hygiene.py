from __future__ import annotations

import unittest
import sys
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]


class ReleaseWorkflowHygieneTests(unittest.TestCase):
    def test_benchmark_avoids_tag_duplicates_and_covers_supported_python(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "benchmark.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn("branches:\n      - main", workflow)
        self.assertNotIn("tags:", workflow)
        for version in ('"3.10"', '"3.11"', '"3.12"'):
            self.assertIn(f"python-version: {version}", workflow)
        self.assertIn("windows-latest", workflow)
        self.assertIn("macos-latest", workflow)
        self.assertIn("actions/checkout@v6", workflow)
        self.assertIn("actions/setup-python@v6", workflow)
        self.assertIn("actions/setup-node@v6", workflow)
        self.assertIn("actions/upload-artifact@v6", workflow)

    def test_publish_has_one_automatic_trigger_and_installed_wheel_gate(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "publish-pypi.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn("release:\n    types: [published]", workflow)
        self.assertNotIn("tags:", workflow)
        self.assertNotIn("skip-existing", workflow)
        self.assertIn("tag:\n        description:", workflow)
        self.assertIn("required: true", workflow)
        self.assertIn("Validate release identity", workflow)
        self.assertIn("validate_release_identity.py --tag", workflow)
        self.assertIn('gh release view "$RELEASE_TAG"', workflow)
        self.assertIn("ref: ${{ github.event_name == 'release'", workflow)
        for gate in (
            "Install source package for tests",
            "Source test gate",
            "Build package",
            "Check package metadata",
            "Scan built archives for private content",
            "Install built wheel without source dependencies",
            "Smoke installed doctor, diagnose, heal, and bench",
            "Publish to PyPI",
        ):
            self.assertIn(gate, workflow)
        self.assertLess(
            workflow.index("Install source package for tests"),
            workflow.index("Source test gate"),
        )

        smoke = ROOT / "scripts" / "release_wheel_smoke.py"
        self.assertTrue(smoke.exists())
        smoke_text = smoke.read_text(encoding="utf-8")
        for command in ('"doctor"', '"diagnose"', '"heal"', '"bench"'):
            self.assertIn(command, smoke_text)
        self.assertIn('EXPECTED_VERSION = "6.3.2"', smoke_text)
        self.assertIn('heal_report.get("status") != "verified"', smoke_text)

    def test_release_documents_match_the_stable_line(self) -> None:
        dashboard = (ROOT / "validation" / "dashboard.md").read_text(encoding="utf-8")
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        release_notes = ROOT / "docs" / "RELEASE_NOTES_v6.3.2.md"

        self.assertIn("v6.3.2 is the current controlled-maturity stable line", dashboard)
        self.assertIn("Current package stable line: v6.3.2", changelog)
        self.assertIn("## v6.3.2", changelog)
        self.assertTrue(release_notes.exists())
        self.assertIn("Release Identity Patch", release_notes.read_text(encoding="utf-8"))

    def test_secondary_release_labels_do_not_claim_current_status(self) -> None:
        readme_zh = (ROOT / "README.zh-CN.md").read_text(encoding="utf-8")
        dashboard = (ROOT / "validation" / "dashboard.md").read_text(encoding="utf-8")
        self.assertIn("上一稳定版本：v6.3.1 Verified Repair Release", readme_zh)
        self.assertNotIn(
            "v6.0.0 Mobile Automation Stable Standardization Release | pass | Current package stable line",
            dashboard,
        )

    @unittest.skipUnless(sys.version_info >= (3, 11), "release validator uses Python 3.11 tomllib")
    @patch("scripts.validate_release_identity.subprocess.run")
    def test_release_identity_requires_tagged_head_and_matching_version(self, run) -> None:
        from scripts.validate_release_identity import validate_release_identity

        run.return_value.stdout = "v6.3.2\n"
        self.assertEqual(validate_release_identity("v6.3.2", ROOT), "6.3.2")

        run.return_value.stdout = "v6.3.0\n"
        with self.assertRaisesRegex(ValueError, "not tagged"):
            validate_release_identity("v6.3.2", ROOT)

        with self.assertRaisesRegex(ValueError, "vMAJOR.MINOR.PATCH"):
            validate_release_identity("main", ROOT)


if __name__ == "__main__":
    unittest.main()
