from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from failure_doctor.console.server import create_console_app
from failure_doctor.console.unified_evidence import build_unified_evidence_summary


class UnifiedEvidenceSummaryTests(unittest.TestCase):
    def test_summary_collects_web_writeback_visual_and_android_recording(self) -> None:
        with TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "console"
            external_android = Path(tmp) / "project_outputs" / "mirror"
            web_run = workspace / "reports" / "web_rpa_real" / "P001"
            web_run.mkdir(parents=True)
            (web_run / "task_manifest.json").write_text(
                json.dumps({"task_id": "P001", "status": "success"}, ensure_ascii=False),
                encoding="utf-8",
            )
            (web_run / "screenshot.png").write_bytes(b"png")
            (web_run / "trace.zip").write_bytes(b"zip")
            (web_run / "diagnosis.json").write_text("{}", encoding="utf-8")
            (web_run / "step_timeline.jsonl").write_text("{}\n", encoding="utf-8")

            writeback = workspace / "web_rpa_results" / "writeback.csv"
            writeback.parent.mkdir(parents=True)
            writeback.write_text("商品ID,状态\nP001,成功\n", encoding="utf-8")

            visual_session = workspace / "recording_sessions" / "rec-demo"
            (visual_session / "videos").mkdir(parents=True)
            (visual_session / "state.json").write_text(
                json.dumps({"status": "stopped", "url": "http://127.0.0.1/mock"}, ensure_ascii=False),
                encoding="utf-8",
            )
            (visual_session / "latest_screenshot.png").write_bytes(b"screen")
            (visual_session / "videos" / "page.webm").write_bytes(b"webm")

            android_record = workspace / "outputs" / "mirror" / "screen.mp4"
            android_record.parent.mkdir(parents=True)
            android_record.write_bytes(b"mp4-data")
            external_record = external_android / "scrcpy.mp4"
            external_record.parent.mkdir(parents=True)
            external_record.write_bytes(b"scrcpy-data")

            summary = build_unified_evidence_summary(
                workspace,
                extra_android_roots=[external_android],
                include_project_root_android=False,
            )

            self.assertEqual(summary["schema_version"], "rpa_unified_evidence_summary/v1")
            self.assertEqual(summary["totals"]["web_run_count"], 1)
            self.assertEqual(summary["totals"]["web_writeback_count"], 1)
            self.assertEqual(summary["totals"]["web_visual_session_count"], 1)
            self.assertEqual(summary["totals"]["android_recording_count"], 2)
            self.assertEqual(summary["web"]["runs"][0]["run_id"], "P001")
            self.assertTrue(summary["web"]["runs"][0]["files"]["screenshot"].endswith("screenshot.png"))
            self.assertTrue(summary["web"]["writebacks"][0]["path"].endswith("writeback.csv"))
            self.assertTrue(summary["web"]["visual_sessions"][0]["latest_screenshot"].endswith("latest_screenshot.png"))
            self.assertTrue(summary["android"]["recordings"][0]["path"].endswith("screen.mp4"))
            self.assertTrue(any(item["path"].endswith("scrcpy.mp4") for item in summary["android"]["recordings"]))

    def test_console_exposes_unified_evidence_summary_api(self) -> None:
        with TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "console"
            (workspace / "outputs" / "mirror").mkdir(parents=True)
            (workspace / "outputs" / "mirror" / "screen.mp4").write_bytes(b"mp4-data")

            app = create_console_app(workspace=workspace, host="127.0.0.1", port=8765)
            status, _headers, body = app.handle(
                "GET",
                "/api/evidence-packages/run-summary",
                {"X-Console-Token": app.token},
                b"",
            )

            self.assertEqual(status, 200)
            payload = json.loads(body.decode("utf-8"))
            self.assertEqual(payload["status"], "ok")
            self.assertGreaterEqual(payload["summary"]["totals"]["android_recording_count"], 1)
            self.assertTrue(
                any(item["path"].endswith("screen.mp4") for item in payload["summary"]["android"]["recordings"])
            )


if __name__ == "__main__":
    unittest.main()
