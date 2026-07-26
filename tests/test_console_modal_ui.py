from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "failure_doctor" / "console" / "templates" / "index.html").read_text(encoding="utf-8")
JS = (ROOT / "failure_doctor" / "console" / "static" / "console.js").read_text(encoding="utf-8")
CSS = (ROOT / "failure_doctor" / "console" / "static" / "console.css").read_text(encoding="utf-8")


class ConsoleModalUiTests(unittest.TestCase):
    def test_main_console_copy_avoids_unverified_production_claims(self) -> None:
        combined = HTML + JS
        for forbidden in (
            "Root Cause Diagnosis",
            "production ready",
            "ready for production",
            "automatic self-healing",
            "fully autonomous",
            "unattended captcha",
            "captcha bypass",
            "slider bypass",
            "fingerprint bypass",
            "Frida",
            "Xposed",
        ):
            self.assertNotIn(forbidden, combined)
        self.assertIn("Precheck Clues", HTML)

    def test_platform_uses_its_own_centered_confirm_and_version_manager(self) -> None:
        self.assertIn('id="confirm-modal"', HTML)
        self.assertIn('id="ops-version-modal"', HTML)
        self.assertIn("function openConfirmDialog", JS)
        self.assertIn("function openVersionManager", JS)
        self.assertIn("modal-panel-in", CSS)

    def test_flow_delete_uses_the_platform_confirm_dialog_not_browser_confirm(self) -> None:
        handler_start = JS.index('bind(".btn-ops-del"')
        handler_end = JS.index("function renderOpsWorkspace", handler_start)
        handler = JS[handler_start:handler_end]
        self.assertIn("openConfirmDialog", handler)
        self.assertNotIn("confirm(", handler)

    def test_full_workbench_button_is_a_two_way_toggle(self) -> None:
        self.assertIn("function toggleSimpleWorkbench", JS)
        self.assertIn("recordingAdvancedWorkbench.style.display", JS)
        self.assertIn("showRecordingWorkbench(show)", JS)

    def test_recording_primary_actions_use_replay_not_reload_or_fullscreen(self) -> None:
        self.assertIn('id="btn-record-replay"', HTML)
        self.assertIn("function runRecordReplay", JS)
        self.assertIn("function runRecordWebReplay", JS)
        self.assertNotIn('id="btn-record-reload"', HTML)
        self.assertNotIn('id="btn-record-fullscreen"', HTML)

    def test_android_recording_controls_are_visible_and_use_real_actions(self) -> None:
        for marker in (
            'id="btn-android-scan"',
            'id="btn-android-live-mirror"',
            'id="btn-android-screen-record"',
            'id="btn-android-screen-record-stop"',
            'id="btn-android-touch-listen"',
            'id="btn-android-replay-next"',
            'id="btn-android-replay-continuous"',
        ):
            self.assertIn(marker, HTML)
        self.assertIn("/api/android/mirror/start", JS)
        self.assertIn("/api/android/mirror/record/start", JS)
        self.assertIn("/api/android/listener/start", JS)
        self.assertIn("/api/android/replay", JS)

    def test_datasource_and_writeback_buttons_do_not_claim_success_without_backend(self) -> None:
        self.assertIn("/api/web-rpa/datasource/upload", JS)
        self.assertIn("/api/web-rpa/writeback/test", JS)
        self.assertIn("/api/web-rpa/run/datasource-queue", JS)
        self.assertIn("writeback-test", JS)
        self.assertIn("evidence_dir", JS)

    def test_cookie_csrf_tokens_are_used_without_exposing_console_token(self) -> None:
        self.assertIn("TOKEN_INJECTION_PLACEHOLDER", HTML)
        self.assertIn('"X-CSRF-Token"', JS)
        self.assertIn('credentials: "same-origin"', JS)


if __name__ == "__main__":
    unittest.main()
