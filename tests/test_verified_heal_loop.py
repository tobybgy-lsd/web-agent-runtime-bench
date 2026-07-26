from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from failure_doctor.heal import HealBlocked, execute_verified_locator_repair


ROOT = Path(__file__).resolve().parents[1]
SELECTOR_DIAGNOSIS = {
    "technical_category": "selector_drift",
    "failure_type": "selector_drift",
    "subtype": "missing_selector",
}


class VerifiedHealLoopTests(unittest.TestCase):
    def test_verified_repair_keeps_patch_and_writes_real_rerun_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = root / "project"
            out = root / "heal"
            project.mkdir()
            source = project / "checkout.spec.ts"
            source.write_text('await page.locator("button.old").click();\n', encoding="utf-8")
            check = project / "verify.py"
            check.write_text(
                "from pathlib import Path\n"
                "text = Path('checkout.spec.ts').read_text(encoding='utf-8')\n"
                "raise SystemExit(0 if 'button.new' in text else 9)\n",
                encoding="utf-8",
            )

            report = execute_verified_locator_repair(
                project=project,
                diagnosis=SELECTOR_DIAGNOSIS,
                old_locator="button.old",
                new_locator="button.new",
                target=Path("checkout.spec.ts"),
                test_command=[sys.executable, "verify.py"],
                out_dir=out,
            )

            self.assertEqual(report["status"], "verified")
            self.assertTrue(report["verified"])
            self.assertIn("button.new", source.read_text(encoding="utf-8"))
            self.assertEqual((out / "runs" / "after-rerun" / "exit_code.txt").read_text().strip(), "0")
            self.assertTrue((out / "backup" / "checkout.spec.ts").exists())
            self.assertTrue((out / "locator.patch").exists())

    def test_failed_rerun_restores_original_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = root / "project"
            project.mkdir()
            source = project / "checkout.py"
            original = 'page.locator("button.old").click()\n'
            source.write_text(original, encoding="utf-8")

            report = execute_verified_locator_repair(
                project=project,
                diagnosis=SELECTOR_DIAGNOSIS,
                old_locator="button.old",
                new_locator="button.new",
                target=Path("checkout.py"),
                test_command=[sys.executable, "-c", "raise SystemExit(7)"],
                out_dir=root / "heal",
            )

            self.assertEqual(report["status"], "failed_rolled_back")
            self.assertFalse(report["verified"])
            self.assertEqual(source.read_text(encoding="utf-8"), original)
            self.assertEqual(report["test"]["exit_code"], 7)

    def test_ambiguous_source_is_blocked_before_any_edit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            first = project / "one.ts"
            second = project / "two.ts"
            first.write_text("button.old\n", encoding="utf-8")
            second.write_text("button.old\n", encoding="utf-8")

            with self.assertRaisesRegex(HealBlocked, "ambiguous"):
                execute_verified_locator_repair(
                    project=project,
                    diagnosis=SELECTOR_DIAGNOSIS,
                    old_locator="button.old",
                    new_locator="button.new",
                    test_command=[sys.executable, "-c", "raise SystemExit(0)"],
                    out_dir=project / "out",
                )

            self.assertEqual(first.read_text(encoding="utf-8"), "button.old\n")
            self.assertEqual(second.read_text(encoding="utf-8"), "button.old\n")

    def test_missing_verification_executable_restores_original_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = root / "project"
            project.mkdir()
            source = project / "flow.ts"
            original = 'const selector = "button.old";\n'
            source.write_text(original, encoding="utf-8")

            report = execute_verified_locator_repair(
                project=project,
                diagnosis=SELECTOR_DIAGNOSIS,
                old_locator="button.old",
                new_locator="button.new",
                target=Path("flow.ts"),
                test_command=["definitely-not-an-installed-command-4e2f"],
                out_dir=root / "heal",
            )

            self.assertEqual(report["status"], "failed_rolled_back")
            self.assertEqual(report["test"]["launch_error"], "FileNotFoundError")
            self.assertEqual(source.read_text(encoding="utf-8"), original)

    def test_non_locator_diagnosis_is_not_auto_modified(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "test.ts").write_text("button.old\n", encoding="utf-8")

            with self.assertRaisesRegex(HealBlocked, "not eligible"):
                execute_verified_locator_repair(
                    project=project,
                    diagnosis={"technical_category": "network_http_error"},
                    old_locator="button.old",
                    new_locator="button.new",
                    test_command=[sys.executable, "-c", "raise SystemExit(0)"],
                    out_dir=project / "out",
                )

    def test_selector_drift_subtype_is_eligible_under_website_change(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = root / "project"
            project.mkdir()
            source = project / "flow.ts"
            source.write_text('page.getByTestId("old")\n', encoding="utf-8")

            report = execute_verified_locator_repair(
                project=project,
                diagnosis={
                    "failure_type": "website_change",
                    "technical_category": "website_change",
                    "subtype": "selector_drift",
                },
                old_locator='page.getByTestId("old")',
                new_locator='page.getByTestId("new")',
                target=Path("flow.ts"),
                test_command=[sys.executable, "-c", "raise SystemExit(0)"],
                out_dir=root / "heal",
            )

            self.assertEqual(report["failure_type"], "selector_drift")
            self.assertEqual(report["status"], "verified")
            self.assertIn('getByTestId("new")', source.read_text(encoding="utf-8"))

    def test_repair_preserves_crlf_and_missing_final_newline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = root / "project"
            project.mkdir()
            source = project / "flow.ts"
            source.write_bytes(b'const first = "old";\r\nconst second = true;')

            report = execute_verified_locator_repair(
                project=project,
                diagnosis=SELECTOR_DIAGNOSIS,
                old_locator="old",
                new_locator="new",
                target=Path("flow.ts"),
                test_command=[sys.executable, "-c", "raise SystemExit(0)"],
                out_dir=root / "heal",
            )

            self.assertEqual(report["status"], "verified")
            self.assertEqual(
                source.read_bytes(),
                b'const first = "new";\r\nconst second = true;',
            )

    def test_target_outside_project_is_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = root / "project"
            project.mkdir()
            outside = root / "outside.ts"
            outside.write_text("button.old\n", encoding="utf-8")

            with self.assertRaisesRegex(HealBlocked, "inside the authorized project"):
                execute_verified_locator_repair(
                    project=project,
                    diagnosis=SELECTOR_DIAGNOSIS,
                    old_locator="button.old",
                    new_locator="button.new",
                    target=outside,
                    test_command=[sys.executable, "-c", "raise SystemExit(0)"],
                    out_dir=root / "heal",
                )

    @unittest.skipUnless(hasattr(os, "symlink"), "symbolic links are unsupported")
    def test_symbolic_link_target_is_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = root / "project"
            project.mkdir()
            real_source = project / "real.ts"
            link_source = project / "linked.ts"
            real_source.write_text("button.old\n", encoding="utf-8")
            try:
                link_source.symlink_to(real_source)
            except OSError as exc:
                self.skipTest(f"symbolic-link creation is unavailable: {exc}")

            with self.assertRaisesRegex(HealBlocked, "symbolic-link"):
                execute_verified_locator_repair(
                    project=project,
                    diagnosis=SELECTOR_DIAGNOSIS,
                    old_locator="button.old",
                    new_locator="button.new",
                    target=Path("linked.ts"),
                    test_command=[sys.executable, "-c", "raise SystemExit(0)"],
                    out_dir=root / "heal",
                )

    def test_cli_runs_diagnosis_patch_and_verification_as_one_command(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = root / "project"
            failure = root / "failure"
            out = root / "heal"
            project.mkdir()
            failure.mkdir()
            (failure / "error.log").write_text(
                "TimeoutError: locator.click: Timeout waiting for selector button.old\n",
                encoding="utf-8",
            )
            (project / "flow.py").write_text('LOCATOR = "button.old"\n', encoding="utf-8")
            (project / "verify.py").write_text(
                "from pathlib import Path\n"
                "raise SystemExit(0 if 'button.new' in Path('flow.py').read_text() else 8)\n",
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "failure_doctor",
                    "heal",
                    str(failure),
                    "--project",
                    str(project),
                    "--target",
                    "flow.py",
                    "--old-locator",
                    "button.old",
                    "--new-locator",
                    "button.new",
                    "--out",
                    str(out),
                    "--test-command",
                    sys.executable,
                    "verify.py",
                ],
                cwd=ROOT,
                text=True,
                encoding="utf-8",
                capture_output=True,
            )

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            report = json.loads((out / "heal_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "verified")
            self.assertTrue((out / "before_report" / "diagnosis.json").exists())


if __name__ == "__main__":
    unittest.main()
