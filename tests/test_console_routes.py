from __future__ import annotations

import json
import base64
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import quote

from failure_doctor.console.server import _flow_remote_check_hash, _map_scrcpy_window_point, create_console_app


class ConsoleRoutesTests(unittest.TestCase):
    def test_scrcpy_mouse_coordinates_map_only_inside_the_visible_phone_frame(self) -> None:
        mapped = _map_scrcpy_window_point(
            300,
            600,
            client_left=100,
            client_top=200,
            client_width=400,
            client_height=800,
            screen_width=100,
            screen_height=400,
        )
        self.assertEqual(mapped, (50, 200))
        self.assertIsNone(_map_scrcpy_window_point(
            150,
            600,
            client_left=100,
            client_top=200,
            client_width=400,
            client_height=800,
            screen_width=100,
            screen_height=400,
        ))
    def test_console_app_status_and_token_protected_import(self) -> None:
        with TemporaryDirectory() as tmp:
            app = create_console_app(workspace=Path(tmp) / "console", host="127.0.0.1", port=8765)

            status, _headers, body = app.handle("GET", "/api/status", {}, b"")
            self.assertEqual(status, 403)
            self.assertIn("token", body.decode("utf-8").lower())

            headers = {"X-Console-Token": app.token}
            status, headers, body = app.handle("GET", "/api/status", headers, b"")
            self.assertEqual(status, 200)
            self.assertTrue(headers["Content-Type"].startswith("application/json"))
            self.assertTrue(json.loads(body.decode("utf-8"))["local_only"])

            status, _headers, body = app.handle(
                "POST",
                "/api/import-report",
                {},
                json.dumps({"path": str(Path(tmp))}).encode("utf-8"),
            )
            self.assertEqual(status, 403)
            self.assertIn("token", body.decode("utf-8").lower())


    def test_console_index_uses_only_local_assets(self) -> None:
        with TemporaryDirectory() as tmp:
            app = create_console_app(workspace=Path(tmp) / "console", host="127.0.0.1", port=8765)

            status, _headers, body = app.handle("GET", "/", {}, b"")
            html = body.decode("utf-8")

            self.assertEqual(status, 200)
            self.assertIn("<title>Agent Failure Doctor</title>", html)
            self.assertNotIn(app.token, html)
            self.assertNotIn("https://", html)
            self.assertNotIn("http://", html)
            self.assertIn("/static/console.css", html)
            self.assertIn("/static/console.js", html)
            self.assertIn("HttpOnly", _headers.get("Set-Cookie", ""))
            self.assertIn("SameSite=Strict", _headers.get("Set-Cookie", ""))
            self.assertIn("window.CONSOLE_CSRF_TOKEN", html)
            self.assertIn("本地诊断 Playwright 失败", html)
            self.assertTrue(_headers["Content-Type"].endswith("charset=utf-8"))

            status, asset_headers, asset = app.handle("GET", "/static/console.js", {}, b"")
            self.assertEqual(status, 200)
            self.assertIn("javascript", asset_headers["Content-Type"])
            self.assertTrue(asset_headers["Content-Type"].endswith("charset=utf-8"))
            script = asset.decode("utf-8")
            self.assertIn("正在运行离线基准", script)
            self.assertNotIn("鑷姩", script)

    def test_api_get_routes_require_console_token(self) -> None:
        with TemporaryDirectory() as tmp:
            app = create_console_app(workspace=Path(tmp) / "console", host="127.0.0.1", port=8765)
            status, _headers, body = app.handle("GET", "/api/ops/state", {}, b"")
            self.assertEqual(status, 403)
            self.assertIn("token", body.decode("utf-8").lower())

            status, _headers, body = app.handle("GET", "/api/ops/state", {"X-Console-Token": app.token}, b"")
            self.assertEqual(status, 200)
            self.assertIn("flows", json.loads(body.decode("utf-8")))

    def test_lan_index_does_not_issue_token_without_explicit_token(self) -> None:
        with TemporaryDirectory() as tmp:
            app = create_console_app(workspace=Path(tmp) / "console", host="0.0.0.0", port=8765, allow_lan=True)
            status, headers, body = app.handle("GET", "/", {}, b"")
            self.assertEqual(status, 403)
            self.assertNotIn("Set-Cookie", headers)
            self.assertIn("token", body.decode("utf-8").lower())

            status, headers, body = app.handle("GET", f"/?token={app.token}", {}, b"")
            self.assertEqual(status, 200)
            self.assertIn("HttpOnly", headers.get("Set-Cookie", ""))
            self.assertIn("SameSite=Strict", headers.get("Set-Cookie", ""))
            self.assertNotIn(app.token, body.decode("utf-8"))

    def test_cookie_authenticated_post_requires_csrf_json_and_same_origin(self) -> None:
        with TemporaryDirectory() as tmp:
            app = create_console_app(workspace=Path(tmp) / "console", host="127.0.0.1", port=8765)
            status, headers, body = app.handle("GET", "/", {}, b"")
            self.assertEqual(status, 200)
            cookie = headers["Set-Cookie"].split(";", 1)[0]
            html = body.decode("utf-8")
            csrf_match = re.search(r"window\.CONSOLE_CSRF_TOKEN = '([^']+)'", html)
            self.assertIsNotNone(csrf_match)
            csrf = csrf_match.group(1)

            status, _headers, body = app.handle(
                "POST",
                "/api/ops/state",
                {"Cookie": cookie, "Content-Type": "application/json"},
                b"{}",
            )
            self.assertEqual(status, 403)
            self.assertIn("CSRF", body.decode("utf-8"))

            status, _headers, body = app.handle(
                "POST",
                "/api/ops/state",
                {
                    "Cookie": cookie,
                    "Content-Type": "application/x-www-form-urlencoded",
                    "X-CSRF-Token": csrf,
                    "Origin": "http://127.0.0.1:8765",
                },
                b"a=1",
            )
            self.assertEqual(status, 403)
            self.assertIn("application/json", body.decode("utf-8"))

            status, _headers, body = app.handle(
                "POST",
                "/api/ops/state",
                {
                    "Cookie": cookie,
                    "Content-Type": "application/json",
                    "X-CSRF-Token": csrf,
                    "Origin": "https://evil.example",
                },
                b"{}",
            )
            self.assertEqual(status, 403)
            self.assertIn("Cross-origin", body.decode("utf-8"))

            status, _headers, body = app.handle(
                "POST",
                "/api/ops/state",
                {
                    "Cookie": cookie,
                    "Content-Type": "application/json",
                    "X-CSRF-Token": csrf,
                    "Origin": "http://127.0.0.1:8765",
                },
                b"{}",
            )
            self.assertEqual(status, 200)

    def test_web_rpa_accounts_and_sop_routes_do_not_leak_password(self) -> None:
        with TemporaryDirectory() as tmp:
            app = create_console_app(workspace=Path(tmp) / "console", host="127.0.0.1", port=8765)
            headers = {"X-Console-Token": app.token}

            status, _headers, body = app.handle(
                "POST",
                "/api/web-rpa/accounts/save",
                headers,
                json.dumps({
                    "account_id": "xhs-main",
                    "label": "主账号",
                    "username": "seller@example.com",
                    "password": "SecretNeverEcho",
                    "login_url": "https://customer.example.com/login",
                    "session_status": "ready",
                }).encode("utf-8"),
            )
            self.assertEqual(status, 200)
            text = body.decode("utf-8")
            self.assertNotIn("SecretNeverEcho", text)
            self.assertIn("password_status", text)

            status, _headers, body = app.handle("GET", "/api/web-rpa/accounts", headers, b"")
            self.assertEqual(status, 200)
            text = body.decode("utf-8")
            self.assertNotIn("SecretNeverEcho", text)
            self.assertIn("s***@example.com", text)

            status, _headers, body = app.handle(
                "POST",
                "/api/web-rpa/sop/plan",
                headers,
                json.dumps({
                    "flow_id": "demo-flow",
                    "target_url": "https://example.com",
                    "account_id": "xhs-main",
                    "steps": [
                        {"id": "open", "type": "open", "target": "https://example.com"},
                        {"id": "fill", "type": "input", "target": "input[name='title']", "value": "{{row.标题}}"},
                    ],
                }).encode("utf-8"),
            )
            self.assertEqual(status, 200)
            plan = json.loads(body.decode("utf-8"))["plan"]
            self.assertEqual(plan["resume_policy"]["mode"], "resume_from_last_safe_checkpoint")
            self.assertEqual(plan["steps"][1]["success_standard"]["type"], "field_value_equals")

            status, _headers, body = app.handle(
                "POST",
                "/api/web-rpa/sop/risk-scan",
                headers,
                json.dumps({
                    "url": "https://customer.example.com/login",
                    "html": "<div class='modal'>验证码 滑块</div>",
                }).encode("utf-8"),
            )
            self.assertEqual(status, 200)
            risk = json.loads(body.decode("utf-8"))["risk"]
            self.assertTrue(risk["should_pause"])
            self.assertIn("challenge_or_captcha", risk["types"])

    def test_external_recording_binds_selected_account_without_returning_secret(self) -> None:
        with TemporaryDirectory() as tmp:
            app = create_console_app(workspace=Path(tmp) / "console", host="127.0.0.1", port=8765)
            headers = {"X-Console-Token": app.token}
            app.handle(
                "POST",
                "/api/web-rpa/accounts/save",
                headers,
                json.dumps({"account_id": "shop-a", "label": "shop-a", "username": "a@example.com", "password": "NeverReturnThis"}).encode("utf-8"),
            )
            status, _headers, body = app.handle(
                "POST",
                "/api/recording/external/start",
                headers,
                json.dumps({"url": "about:blank", "account_id": "shop-a"}).encode("utf-8"),
            )
            self.assertEqual(status, 200)
            result = json.loads(body.decode("utf-8"))
            self.assertEqual(result["account_id"], "shop-a")
            self.assertNotIn("NeverReturnThis", body.decode("utf-8"))
            app.handle("POST", "/api/recording/external/stop", headers, json.dumps({"session_id": result["session_id"]}).encode("utf-8"))

    def test_recording_can_be_saved_as_a_resumable_web_flow(self) -> None:
        with TemporaryDirectory() as tmp:
            app = create_console_app(workspace=Path(tmp) / "console", host="127.0.0.1", port=8765)
            headers = {"X-Console-Token": app.token}
            status, _headers, body = app.handle(
                "POST",
                "/api/web-rpa/flows/save-recording",
                headers,
                json.dumps({
                    "flow_id": "shop-publish",
                    "name": "shop publish",
                    "target_url": "https://example.com/products",
                    "account_id": "shop-a",
                    "steps": [
                        {"id": "open", "type": "open", "target": "https://example.com/products"},
                        {"id": "save", "type": "click", "target": "button.save"},
                    ],
                }).encode("utf-8"),
            )
            self.assertEqual(status, 200)
            flow = json.loads(body.decode("utf-8"))["flow"]
            self.assertEqual(flow["execution_kind"], "web_recording")
            self.assertEqual(flow["status"], "待试跑")
            self.assertEqual(len(flow["sop_plan"]["steps"]), 2)
            self.assertEqual(flow["account_id"], "shop-a")

            status, _headers, body = app.handle("GET", "/api/ops/state", headers, b"")
            self.assertEqual(status, 200)
            saved = json.loads(body.decode("utf-8"))["flows"]
            self.assertEqual(saved[0]["id"], "shop-publish")

    def test_android_apk_calibration_requires_console_token(self) -> None:
        with TemporaryDirectory() as tmp:
            app = create_console_app(workspace=Path(tmp) / "console", host="127.0.0.1", port=8765)
            status, _headers, body = app.handle(
                "POST",
                "/api/android/calibration/apk",
                {},
                json.dumps({"serial": "device-1", "screen_width": 1080, "screen_height": 2400}).encode("utf-8"),
            )
            self.assertEqual(status, 403)
            self.assertIn("token", body.decode("utf-8").lower())

    def test_encoded_chinese_recording_flow_id_can_run_after_save(self) -> None:
        with TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "console"
            app = create_console_app(workspace=workspace, host="127.0.0.1", port=8765)
            headers = {"X-Console-Token": app.token}
            flow_id = "web-flow-小红书商品定时发布-068470"
            status, _headers, body = app.handle(
                "POST",
                "/api/web-rpa/flows/save-recording",
                headers,
                json.dumps({
                    "flow_id": flow_id,
                    "name": "小红书商品定时发布",
                    "target_url": "https://example.com/publish",
                    "account_id": "shop-a",
                    "data_binding": {"type": "feishu", "table_id": "tbl_xxx"},
                    "row": {"标题": "测试标题", "正文": "测试正文"},
                    "result_table": [{"标题": "测试标题", "正文": "测试正文"}],
                    "steps": [
                        {"id": "open", "type": "open", "target": "https://example.com/publish"},
                        {"id": "title", "type": "input", "target": "input.title", "value": "{{row.标题}}"},
                    ],
                }).encode("utf-8"),
            )
            self.assertEqual(status, 200)
            flow = json.loads(body.decode("utf-8"))["flow"]
            self.assertEqual(flow["id"], flow_id)
            self.assertEqual(flow["command"], "platform://web-recording-replay")
            self.assertEqual(flow["cwd"], str(workspace.resolve()))
            self.assertTrue(flow["evidence_root"].endswith("ops_web_rpa"))
            self.assertEqual(flow["data_binding"]["table_id"], "tbl_xxx")
            self.assertEqual(flow["row"]["标题"], "测试标题")
            self.assertEqual(len(flow["result_table"]), 1)

            fake_result = {
                "ok": True,
                "status": "PASS",
                "evidence_dir": str(workspace / "reports" / "ops_web_rpa" / "P001"),
                "timeline": [{"status": "ok", "step": "open"}],
                "runtime_risk": {},
            }
            with patch("failure_doctor.console.server.PlaywrightTemplateRunner.run_real_row", return_value=fake_result):
                status, _headers, body = app.handle(
                    "POST",
                    f"/api/ops/flows/{quote(flow_id, safe='')}/run",
                    headers,
                    json.dumps({}).encode("utf-8"),
                )
            self.assertEqual(status, 200)
            result = json.loads(body.decode("utf-8"))
            self.assertEqual(result["run"]["status"], "success")

    def test_recorded_web_flow_runs_without_unrelated_product_template_fields(self) -> None:
        with TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "console"
            app = create_console_app(workspace=workspace, host="127.0.0.1", port=8765)
            headers = {"X-Console-Token": app.token}
            app.handle(
                "POST",
                "/api/web-rpa/flows/save-recording",
                headers,
                json.dumps({
                    "flow_id": "plain-recording",
                    "name": "plain recording",
                    "target_url": "https://example.com",
                    "steps": [{"id": "open", "type": "open", "target": "https://example.com"}],
                }).encode("utf-8"),
            )
            fake_result = {"ok": True, "status": "PASS", "evidence_dir": str(workspace / "evidence"), "timeline": [{"status": "ok"}], "runtime_risk": {}}
            with patch("failure_doctor.console.server.PlaywrightTemplateRunner.run_real_row", return_value=fake_result) as runner:
                status, _headers, body = app.handle("POST", "/api/ops/flows/plain-recording/run", headers, b"{}")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body.decode("utf-8"))["run"]["status"], "success")
            self.assertEqual(runner.call_args.args[0], "recorded_flow")
            self.assertEqual(runner.call_args.args[1], {})

    def test_empty_recorded_web_flow_cannot_be_marked_successful(self) -> None:
        with TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "console"
            app = create_console_app(workspace=workspace, host="127.0.0.1", port=8765)
            headers = {"X-Console-Token": app.token}
            app.handle(
                "POST",
                "/api/web-rpa/flows/save-recording",
                headers,
                json.dumps({"flow_id": "empty-recording", "name": "empty recording", "steps": []}).encode("utf-8"),
            )
            status, _headers, body = app.handle("POST", "/api/ops/flows/empty-recording/run", headers, b"{}")
            self.assertEqual(status, 409)
            self.assertIn("no executable steps", body.decode("utf-8").lower())

    def test_recorded_web_flow_rejects_unknown_actions_before_runtime(self) -> None:
        with TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "console"
            app = create_console_app(workspace=workspace, host="127.0.0.1", port=8765)
            headers = {"X-Console-Token": app.token}
            app.handle(
                "POST",
                "/api/web-rpa/flows/save-recording",
                headers,
                json.dumps({
                    "flow_id": "unknown-action",
                    "name": "unknown action",
                    "steps": [{"id": "mystery", "type": "launch_missile", "target": "#x"}],
                }).encode("utf-8"),
            )
            status, _headers, body = app.handle("POST", "/api/ops/flows/unknown-action/run", headers, b"{}")
            self.assertEqual(status, 409)
            self.assertIn("unsupported actions", body.decode("utf-8").lower())

    def test_recorded_web_flow_requires_only_variables_used_by_steps(self) -> None:
        with TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "console"
            app = create_console_app(workspace=workspace, host="127.0.0.1", port=8765)
            headers = {"X-Console-Token": app.token}
            app.handle(
                "POST",
                "/api/web-rpa/flows/save-recording",
                headers,
                json.dumps({
                    "flow_id": "needs-title",
                    "name": "needs title",
                    "steps": [{"id": "title", "type": "input", "target": "input.title", "value": "{{row.标题}}"}],
                }).encode("utf-8"),
            )
            status, _headers, body = app.handle("POST", "/api/ops/flows/needs-title/run", headers, b"{}")
            self.assertEqual(status, 409)
            self.assertIn("标题", body.decode("utf-8"))

    def test_web_flow_pauses_for_login_or_captcha_instead_of_becoming_a_normal_failure(self) -> None:
        with TemporaryDirectory() as tmp:
            app = create_console_app(workspace=Path(tmp) / "console", host="127.0.0.1", port=8765)
            headers = {"X-Console-Token": app.token}
            app.handle(
                "POST",
                "/api/web-rpa/flows/save-recording",
                headers,
                json.dumps({"flow_id": "needs-login", "name": "needs login", "steps": [{"id": "open", "type": "open", "target": "https://example.com"}]}).encode("utf-8"),
            )
            fake_result = {
                "ok": False,
                "status": "FAIL",
                "reason": "login required",
                "evidence_dir": str(Path(tmp) / "evidence"),
                "timeline": [{"status": "failed"}],
                "runtime_risk": {"types": ["login_required"]},
            }
            with patch("failure_doctor.console.server.PlaywrightTemplateRunner.run_real_row", return_value=fake_result):
                status, _headers, body = app.handle(
                    "POST",
                    "/api/ops/flows/needs-login/run",
                    headers,
                    json.dumps({}).encode("utf-8"),
                )
            self.assertEqual(status, 200)
            result = json.loads(body.decode("utf-8"))
            self.assertEqual(result["run"]["status"], "waiting_manual_intervention")
            self.assertEqual(result["flow"]["status"], "等待人工处理")
            self.assertEqual(result["flow"]["manual_intervention"]["types"], ["login_required"])

    def test_ops_remote_check_supports_real_local_control_script_config(self) -> None:
        with TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "console"
            app = create_console_app(workspace=workspace, host="127.0.0.1", port=8765)
            headers = {"X-Console-Token": app.token}
            log_path = workspace / "logs" / "main.log"
            log_path.parent.mkdir(parents=True, exist_ok=True)
            log_path.write_text("line1\nline2\n", encoding="utf-8")

            status, _headers, body = app.handle(
                "POST",
                "/api/ops/remote/check",
                headers,
                json.dumps({
                    "flow": {
                        "execution_kind": "external_control_script",
                        "command": "python --version",
                        "cwd": str(workspace),
                        "external_log_path": str(log_path),
                    }
                }).encode("utf-8"),
            )
            self.assertEqual(status, 200)
            result = json.loads(body.decode("utf-8"))
            self.assertTrue(result["ready"])
            self.assertFalse(result["remote"])
            self.assertIn("line2", result["log_tail"])
            self.assertIn("cwd", {item["name"] for item in result["checks"]})

    def test_client_cannot_forge_remote_ready_in_ops_state(self) -> None:
        with TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "console"
            app = create_console_app(workspace=workspace, host="127.0.0.1", port=8765)
            headers = {"X-Console-Token": app.token}
            flow = {
                "id": "remote-flow",
                "name": "remote flow",
                "status": "待试跑",
                "command": "python --version",
                "cwd": str(workspace),
                "remote_host": "rpa-host",
                "remote_mode": "powershell_remoting",
            }
            flow["remote_ready"] = True
            flow["remote_check_hash"] = _flow_remote_check_hash(flow)
            flow["remote_checked_at"] = "2099-01-01 00:00:00"
            status, _headers, body = app.handle(
                "POST",
                "/api/ops/state",
                headers,
                json.dumps({"flows": [flow]}).encode("utf-8"),
            )
            self.assertEqual(status, 200)
            saved = json.loads(body.decode("utf-8"))["flows"][0]
            self.assertFalse(saved.get("remote_ready"))
            self.assertEqual(saved.get("remote_check_hash"), "")

            status, _headers, body = app.handle("POST", "/api/ops/flows/remote-flow/run", headers, b"{}")
            self.assertEqual(status, 409)
            self.assertIn("remote flow is not ready", body.decode("utf-8").lower())

    def test_disabled_ops_flow_cannot_run_enqueue_or_be_scheduled(self) -> None:
        with TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "console"
            app = create_console_app(workspace=workspace, host="127.0.0.1", port=8765)
            headers = {"X-Console-Token": app.token}
            flow = {
                "id": "disabled-flow",
                "name": "disabled flow",
                "status": "已停用",
                "command": "python --version",
                "cwd": str(workspace),
                "schedule": {"enabled": True, "next_run_at": "2000-01-01 00:00:00"},
            }
            app.handle(
                "POST",
                "/api/ops/state",
                headers,
                json.dumps({"flows": [flow], "queue": [{"task_id": "task-disabled", "flow_id": "disabled-flow", "status": "queued"}]}).encode("utf-8"),
            )

            status, _headers, body = app.handle("POST", "/api/ops/flows/disabled-flow/run", headers, b"{}")
            self.assertEqual(status, 409)
            self.assertIn("disabled", body.decode("utf-8").lower())

            status, _headers, body = app.handle("POST", "/api/ops/flows/disabled-flow/enqueue", headers, b"{}")
            self.assertEqual(status, 409)
            self.assertIn("disabled", body.decode("utf-8").lower())

            status, _headers, body = app.handle("POST", "/api/ops/schedule/tick", headers, b"{}")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body.decode("utf-8"))["queued"], 0)

            status, _headers, body = app.handle("POST", "/api/ops/queue/process", headers, json.dumps({"limit": 1}).encode("utf-8"))
            self.assertEqual(status, 200)
            task = json.loads(body.decode("utf-8"))["tasks"][0]
            self.assertEqual(task["status"], "skipped_disabled")
            self.assertIn("disabled", task["error"].lower())

    def test_ops_remote_log_tail_is_restricted_and_redacted(self) -> None:
        with TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "console"
            app = create_console_app(workspace=workspace, host="127.0.0.1", port=8765)
            headers = {"X-Console-Token": app.token}
            outside = Path(tmp) / "outside.log"
            outside.write_text("Authorization: Bearer SECRET_TOKEN\n", encoding="utf-8")

            status, _headers, body = app.handle(
                "POST",
                "/api/ops/remote/check",
                headers,
                json.dumps({"flow": {"command": "python --version", "cwd": str(workspace), "external_log_path": str(outside)}}).encode("utf-8"),
            )
            self.assertEqual(status, 200)
            result = json.loads(body.decode("utf-8"))
            self.assertEqual(result["log_tail"], "")
            self.assertIn("outside trusted roots", next(item["detail"] for item in result["checks"] if item["name"] == "external_log_path"))

            trusted_log = workspace / "logs" / "trusted.log"
            trusted_log.parent.mkdir(parents=True, exist_ok=True)
            trusted_log.write_text("Cookie: session=SECRET\nurl=https://x.test?a=1&token=SECRET\n", encoding="utf-8")
            status, _headers, body = app.handle(
                "POST",
                "/api/ops/remote/check",
                headers,
                json.dumps({"flow": {"command": "python --version", "cwd": str(workspace), "external_log_path": str(trusted_log)}}).encode("utf-8"),
            )
            self.assertEqual(status, 200)
            result = json.loads(body.decode("utf-8"))
            self.assertIn("[REDACTED]", result["log_tail"])
            self.assertNotIn("SECRET", result["log_tail"])

    def test_remote_flow_requires_saved_ready_gate_before_run_or_enqueue(self) -> None:
        with TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "console"
            app = create_console_app(workspace=workspace, host="127.0.0.1", port=8765)
            headers = {"X-Console-Token": app.token}
            flow = {
                "id": "remote-flow",
                "name": "remote flow",
                "status": "待接入",
                "command": "python --version",
                "cwd": r"C:\\rpa",
                "remote_host": "RPA-PC-01",
                "remote_ready": False,
            }
            app.handle("POST", "/api/ops/state", headers, json.dumps({"flows": [flow]}).encode("utf-8"))

            status, _headers, body = app.handle("POST", "/api/ops/flows/remote-flow/run", headers, b"{}")
            self.assertEqual(status, 409)
            self.assertIn("not ready", body.decode("utf-8").lower())

            status, _headers, body = app.handle("POST", "/api/ops/flows/remote-flow/enqueue", headers, b"{}")
            self.assertEqual(status, 409)
            self.assertIn("not ready", body.decode("utf-8").lower())

    def test_allow_lan_rejects_raw_command_ops_execution(self) -> None:
        with TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "console"
            app = create_console_app(workspace=workspace, host="127.0.0.1", port=8765, allow_lan=True)
            headers = {"X-Console-Token": app.token}
            flow = {
                "id": "local-command",
                "name": "local command",
                "status": "待试跑",
                "command": "python --version",
                "cwd": str(workspace),
            }
            app.handle("POST", "/api/ops/state", headers, json.dumps({"flows": [flow]}).encode("utf-8"))

            status, _headers, body = app.handle("POST", "/api/ops/flows/local-command/run", headers, b"{}")
            self.assertEqual(status, 403)
            self.assertIn("allow_lan", body.decode("utf-8"))

            status, _headers, body = app.handle("POST", "/api/ops/flows/local-command/enqueue", headers, b"{}")
            self.assertEqual(status, 403)
            self.assertIn("allow_lan", body.decode("utf-8"))

    def test_allow_lan_run_ignores_request_flow_override_raw_command_bypass(self) -> None:
        with TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "console"
            app = create_console_app(workspace=workspace, host="127.0.0.1", port=8765, allow_lan=True)
            headers = {"X-Console-Token": app.token}
            app.handle(
                "POST",
                "/api/web-rpa/flows/save-recording",
                headers,
                json.dumps({
                    "flow_id": "safe-recording",
                    "name": "safe recording",
                    "steps": [{"id": "open", "type": "open", "target": "https://example.com"}],
                }).encode("utf-8"),
            )
            fake_result = {"ok": True, "status": "PASS", "evidence_dir": str(workspace / "evidence"), "timeline": [{"status": "ok"}], "runtime_risk": {}}
            with patch("failure_doctor.console.server._run_command", side_effect=AssertionError("raw command must not run")), \
                 patch("failure_doctor.console.server.PlaywrightTemplateRunner.run_real_row", return_value=fake_result):
                status, _headers, body = app.handle(
                    "POST",
                    "/api/ops/flows/safe-recording/run",
                    headers,
                    json.dumps({
                        "flow": {
                            "execution_kind": "external_control_script",
                            "command": "python -c \"print('bypass')\"",
                            "cwd": str(workspace),
                        }
                    }).encode("utf-8"),
                )
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body.decode("utf-8"))["run"]["status"], "success")

    def test_remote_ready_is_bound_to_command_host_and_cwd_hash(self) -> None:
        with TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "console"
            app = create_console_app(workspace=workspace, host="127.0.0.1", port=8765)
            headers = {"X-Console-Token": app.token}
            flow = {
                "id": "remote-ready-flow",
                "name": "remote ready flow",
                "status": "待试跑",
                "command": "python old.py",
                "cwd": r"C:\\rpa",
                "remote_host": "RPA-PC-01",
                "remote_mode": "powershell_remoting",
                "remote_ready": True,
            }
            flow["remote_check_hash"] = _flow_remote_check_hash(flow)
            app.handle("POST", "/api/ops/state", headers, json.dumps({"flows": [flow]}).encode("utf-8"))

            changed = dict(flow)
            changed["command"] = "python new.py"
            status, _headers, body = app.handle("POST", "/api/ops/state", headers, json.dumps({"flows": [changed]}).encode("utf-8"))
            self.assertEqual(status, 200)
            saved = json.loads(body.decode("utf-8"))["flows"][0]
            self.assertFalse(saved["remote_ready"])
            self.assertEqual(saved["remote_check_hash"], "")

            status, _headers, body = app.handle("POST", "/api/ops/flows/remote-ready-flow/run", headers, b"{}")
            self.assertEqual(status, 409)
            self.assertIn("not ready", body.decode("utf-8").lower())

    def test_ticket_notification_requires_configured_webhook_and_confirms_real_send(self) -> None:
        with TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "console"
            app = create_console_app(workspace=workspace, host="127.0.0.1", port=8765)
            headers = {"X-Console-Token": app.token}
            ticket = {"id": "ticket-1", "name": "真实工单", "applicant": "测试用户", "status": "待评估"}

            status, _headers, body = app.handle(
                "POST", "/api/ops/tickets/notify", headers, json.dumps({"ticket": ticket}).encode("utf-8")
            )
            self.assertEqual(status, 409)
            self.assertIn("not configured", body.decode("utf-8"))

            app.handle(
                "POST", "/api/ops/state", headers, json.dumps({"settings": {"feishu_webhook_url": "https://example.invalid/hook"}}).encode("utf-8")
            )
            with patch("failure_doctor.console.server._send_feishu_webhook", return_value={"sent": True, "status_code": 200}):
                status, _headers, body = app.handle(
                    "POST", "/api/ops/tickets/notify", headers, json.dumps({"ticket": ticket}).encode("utf-8")
                )
            self.assertEqual(status, 200)
            self.assertTrue(json.loads(body.decode("utf-8"))["result"]["sent"])

    def test_datasource_upload_and_writeback_require_real_artifacts(self) -> None:
        with TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "console"
            app = create_console_app(workspace=workspace, host="127.0.0.1", port=8765)
            headers = {"X-Console-Token": app.token}

            empty_csv = base64.b64encode("商品ID,状态\n".encode("utf-8")).decode("ascii")
            status, _headers, body = app.handle(
                "POST",
                "/api/web-rpa/datasource/upload",
                headers,
                json.dumps({"name": "empty.csv", "contentBase64": empty_csv}).encode("utf-8"),
            )
            self.assertEqual(status, 400)
            self.assertIn("no data rows", body.decode("utf-8"))

            rows_csv = base64.b64encode("商品ID,状态\nP001,待发布\n".encode("utf-8")).decode("ascii")
            status, _headers, body = app.handle(
                "POST",
                "/api/web-rpa/datasource/upload",
                headers,
                json.dumps({"name": "rows.csv", "contentBase64": rows_csv}).encode("utf-8"),
            )
            self.assertEqual(status, 200)
            uploaded = json.loads(body.decode("utf-8"))
            self.assertEqual(uploaded["row_count"], 1)
            self.assertTrue(Path(uploaded["path"]).exists())

            status, _headers, body = app.handle(
                "POST",
                "/api/web-rpa/writeback/test",
                headers,
                json.dumps({"rows": []}).encode("utf-8"),
            )
            self.assertEqual(status, 400)
            self.assertIn("rows are required", body.decode("utf-8"))

            status, _headers, body = app.handle(
                "POST",
                "/api/web-rpa/writeback/test",
                headers,
                json.dumps({"rows": [{"商品ID": "P001", "结果": "PASS"}]}).encode("utf-8"),
            )
            self.assertEqual(status, 200)
            result = json.loads(body.decode("utf-8"))
            self.assertEqual(result["rows"], 1)
            self.assertTrue(Path(result["path"]).exists())
            self.assertGreater(Path(result["path"]).stat().st_size, 3)

    def test_report_delete_uses_real_report_directory(self) -> None:
        with TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "console"
            app = create_console_app(workspace=workspace, host="127.0.0.1", port=8765)
            headers = {"X-Console-Token": app.token}
            report_dir = workspace / "reports" / "web_rpa_real"
            report_dir.mkdir(parents=True)
            (report_dir / "diagnosis.json").write_text("{}", encoding="utf-8")

            status, _headers, _body = app.handle("POST", "/api/report/web_rpa_real/delete", headers, b"{}")
            self.assertEqual(status, 200)
            self.assertFalse(report_dir.exists())

            status, _headers, body = app.handle("POST", "/api/report/web_rpa_real/delete", headers, b"{}")
            self.assertEqual(status, 404)
            self.assertIn("Report not found", body.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
