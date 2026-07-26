from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from failure_doctor.rpa_web.runner import normalize_console_step
from failure_doctor.rpa_web.sop import (
    AccountManager,
    SopPlanner,
    SopRunState,
    classify_interruption,
)


class WebRpaSopTests(unittest.TestCase):
    def test_account_manager_never_exposes_or_stores_plain_password(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manager = AccountManager(Path(tmp))
            saved = manager.save_account(
                account_id="xhs-main",
                label="小红书主账号",
                username="seller@example.com",
                password="SuperSecret123!",
                login_url="https://customer.example.com/login",
            )

            self.assertEqual(saved["account_id"], "xhs-main")
            self.assertNotIn("password", saved)
            self.assertEqual(saved["password_status"], "saved")

            raw = (Path(tmp) / "web_rpa_accounts" / "accounts.json").read_text(encoding="utf-8")
            self.assertNotIn("SuperSecret123!", raw)

            listed = manager.list_accounts()
            self.assertEqual(listed[0]["username_masked"], "s***@example.com")
            listed_text = json.dumps(listed, ensure_ascii=False)
            self.assertNotIn('"password":', listed_text)
            self.assertNotIn("SuperSecret123!", listed_text)

            secret = manager.load_secret("xhs-main")
            self.assertEqual(secret["username"], "seller@example.com")
            self.assertEqual(secret["password"], "SuperSecret123!")

    def test_account_manager_selects_ready_session_before_stale_accounts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manager = AccountManager(Path(tmp))
            manager.save_account("stale", "旧账号", "old@example.com", "oldpw", session_status="expired")
            manager.save_account("ready", "可用账号", "ready@example.com", "newpw", session_status="ready")

            selected = manager.select_account(preferred_id="")

            self.assertEqual(selected["account_id"], "ready")
            self.assertEqual(selected["session_status"], "ready")

    def test_account_manager_keeps_per_account_session_paths_and_can_expire_session(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manager = AccountManager(Path(tmp))
            manager.save_account("shop-a", "shop-a", "a@example.com", "pw", session_status="unknown")

            paths = manager.session_paths("shop-a")
            self.assertEqual(paths["profile_dir"].parts[-3:], ("web_rpa_accounts", "profiles", "shop-a"))
            self.assertEqual(
                paths["storage_state_path"].parts[-4:],
                ("web_rpa_accounts", "sessions", "shop-a", "storage_state.json"),
            )

            ready = manager.update_session("shop-a", session_status="ready", storage_state_path=str(paths["storage_state_path"]))
            self.assertEqual(ready["session_status"], "ready")
            expired = manager.mark_session_expired("shop-a", reason="login_required")
            self.assertEqual(expired["session_status"], "expired")
            self.assertTrue(expired["needs_login"])

    def test_sop_planner_adds_contracts_outputs_and_resume_policy(self) -> None:
        steps = [
            normalize_console_step({"id": "open", "type": "open", "target": "https://example.com"}),
            normalize_console_step({"id": "fill_user", "type": "input", "target": "input[name='user']", "value": "{{account.username}}"}),
            normalize_console_step({"id": "click_save", "type": "click", "target": "button.save", "note": "保存草稿"}),
        ]

        plan = SopPlanner().build_plan(
            flow_id="publish-flow",
            target_url="https://example.com",
            steps=steps,
            account_id="xhs-main",
        )

        self.assertEqual(plan["state"], "planned")
        self.assertEqual(plan["resume_policy"]["mode"], "resume_from_last_safe_checkpoint")
        self.assertEqual(plan["steps"][0]["success_standard"]["type"], "dom_ready")
        self.assertEqual(plan["steps"][1]["success_standard"]["type"], "field_value_equals")
        self.assertIn("screenshot", plan["steps"][2]["artifacts"])
        self.assertEqual(plan["steps"][2]["on_interrupt"]["challenge_or_captcha"], "pause_for_manual_then_resume")

    def test_interruption_classifier_detects_login_captcha_slider_popup_and_loading(self) -> None:
        risk = classify_interruption(
            url="https://customer.example.com/login",
            html="<div class='modal'>请输入验证码，拖动滑块完成验证</div><div>loading...</div>",
            recent_events=[{"type": "click", "target": "body", "note": "空白处"}],
        )

        self.assertTrue(risk["should_pause"])
        self.assertIn("login_required", risk["types"])
        self.assertIn("challenge_or_captcha", risk["types"])
        self.assertIn("popup_overlay", risk["types"])
        self.assertIn("slow_loading", risk["types"])
        self.assertIn("benign_empty_click", risk["types"])
        self.assertEqual(risk["recommended_state"], "waiting_manual_intervention")

    def test_run_state_can_pause_resume_and_skip_completed_steps(self) -> None:
        state = SopRunState.new("run-1", "flow-1", total_steps=3)
        state.mark_running(0)
        state.mark_step_done(0, artifact_dir="reports/P001")
        state.pause("challenge_or_captcha", "验证码需要人工处理")

        self.assertEqual(state.to_dict()["state"], "waiting_manual_intervention")
        self.assertEqual(state.next_step_index(), 1)

        state.resume()
        self.assertEqual(state.to_dict()["state"], "running")
        state.mark_step_done(1)
        state.mark_step_done(2)
        self.assertEqual(state.to_dict()["state"], "completed")

    def test_run_state_keeps_the_current_step_when_waiting_for_manual_intervention(self) -> None:
        state = SopRunState.new("run-manual", "flow-manual", total_steps=2)
        state.mark_running(1)
        state.pause("challenge_or_captcha", "manual verification required")

        payload = state.to_dict()
        self.assertEqual(payload["state"], "waiting_manual_intervention")
        self.assertEqual(payload["next_step_index"], 0)
        self.assertTrue(payload["can_resume"])


if __name__ == "__main__":
    unittest.main()
