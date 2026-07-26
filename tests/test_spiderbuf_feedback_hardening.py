import json
import unittest

from tools.failure_artifacts.classifier import classify_failure_artifact
from tools.failure_artifacts.composite import classify_composite_failure_artifact
from tools.failure_artifacts.guardrails import forbidden_output_hits


def artifact(message: str, observations=None, status_code=200):
    return {
        "schema_version": "failure-artifact/v1",
        "run_id": "spiderbuf_feedback_hardening",
        "tool": "playwright",
        "target_type": "sanitized_real_failure",
        "summary": "Spiderbuf-inspired hardening regression",
        "error": {"message": message, "stack": "", "status_code": status_code},
        "artifacts": {},
        "observations": observations or {},
        "expected": {"required_fields": ["title", "price"]},
        "actual": {"fields": {}, "array_length": None},
        "labels": {"failure_type": "unknown", "confidence": 0.0},
        "safety": {
            "sanitized": True,
            "contains_credentials": False,
            "external_network_required": False,
            "user_authorized_or_synthetic": True,
        },
    }


class SpiderbufFeedbackHardeningTests(unittest.TestCase):
    def test_local_exception_bias_outranks_html_and_selector_noise(self):
        sample = artifact(
            "FileNotFoundError: [Errno 2] No such file or directory: './data/e03/e03_1.html'",
            {
                "log_excerpt": (
                    "FileNotFoundError: [Errno 2] No such file or directory: './data/e03/e03_1.html'\n"
                    "<html><div class='product'>price selector empty</div><script>selector not found</script></html>"
                ),
                "html_excerpt": "<main>new layout selector not found</main>",
            },
        )

        diagnosis = classify_failure_artifact(sample)

        self.assertEqual(diagnosis["failure_type"], "toolchain_environment")
        self.assertEqual(diagnosis["subtype"], "local_file_path_missing")
        self.assertGreaterEqual(diagnosis["confidence"], 0.9)

    def test_download_saveas_enoent_stays_download_diagnosis(self):
        sample = artifact("download.saveAs failed with ENOENT: no such file or directory: './downloads/report.csv'")

        diagnosis = classify_failure_artifact(sample)

        self.assertEqual(diagnosis["failure_type"], "playwright_download")

    def test_antibot_primary_suppresses_downstream_selector_symptom(self):
        sample = artifact(
            "HTTP 429 too many requests; locator.click: Timeout waiting for selector .price",
            {
                "body_text": "Verify you are human before continuing",
                "network_events": [{"status": 429, "url": "https://example.test/products"}],
                "missing_selectors": [".price"],
            },
            status_code=429,
        )

        diagnosis = classify_composite_failure_artifact(sample)
        suppressed = [
            item
            for item in diagnosis["secondary_failures"]
            if item["technical_category"] in {"selector_drift", "website_change", "response_shape_change"}
        ]

        self.assertEqual(diagnosis["primary_failure"]["technical_category"], "anti_bot_risk")
        self.assertTrue(suppressed)
        self.assertTrue(all(item.get("suppressed_by_primary") for item in suppressed))
        self.assertTrue(any(item.get("relationship_to_primary") == "suppressed_downstream" for item in suppressed))

    def test_dynamic_signature_guidance_is_safe_linter_style(self):
        sample = artifact("request failed because signature token x-bogus is invalid")

        diagnosis = classify_failure_artifact(sample)
        combined = json.dumps(diagnosis, ensure_ascii=False).lower()

        self.assertEqual(diagnosis["failure_type"], "anti_bot_risk")
        self.assertEqual(diagnosis["subtype"], "dynamic_signature_required")
        self.assertIn("official api", combined)
        self.assertIn("local clock", combined)
        self.assertIn("parameter ordering", combined)
        self.assertFalse(forbidden_output_hits(combined))

    def test_css_box_shadow_does_not_trigger_dynamic_signature(self):
        sample = artifact(
            "locator.click timed out waiting for getByRole('button')",
            {"html_excerpt": "<style>button { box-shadow: none; }</style>"},
        )

        diagnosis = classify_failure_artifact(sample)

        self.assertNotEqual(diagnosis["failure_type"], "anti_bot_risk")
        self.assertNotEqual(diagnosis.get("subtype"), "dynamic_signature_required")

    def test_entropy_audit_failure_is_safe_behavioral_risk(self):
        sample = artifact(
            "input telemetry rejected: entropy audit failed in authorized browser interaction summary",
            {"log_excerpt": "do not output mimicry steps; classify the risk boundary and collect sanitized evidence"},
            status_code=403,
        )

        diagnosis = classify_failure_artifact(sample)
        combined = json.dumps(diagnosis, ensure_ascii=False).lower()

        self.assertEqual(diagnosis["failure_type"], "anti_bot_risk")
        self.assertEqual(diagnosis["subtype"], "behavioral_risk")
        self.assertIn("authorization", combined)
        self.assertFalse(forbidden_output_hits(combined))

    def test_runtime_sandbox_leak_is_safe_precise_runtime_boundary(self):
        sample = artifact(
            "browser runtime sandbox leak detected: prototype hook and toString output differ from expected runtime metadata",
            {"log_excerpt": "classify the browser runtime boundary; do not output evasion code"},
            status_code=403,
        )

        diagnosis = classify_failure_artifact(sample)
        combined = json.dumps(diagnosis, ensure_ascii=False).lower()

        self.assertEqual(diagnosis["failure_type"], "anti_bot_risk")
        self.assertEqual(diagnosis["subtype"], "runtime_sandbox_leak_detected")
        self.assertIn("authorization", combined)
        self.assertFalse(forbidden_output_hits(combined))

    def test_http_200_decoy_data_poisoning_is_not_treated_as_success(self):
        sample = artifact(
            "HTTP 200 OK but product rows are synthetic decoy data",
            {
                "log_excerpt": "trusted canary comparison failed; schema looks valid but values are poisoned",
                "body_text": "valid looking product list with decoy data and fake prices",
            },
        )

        diagnosis = classify_failure_artifact(sample)
        combined = json.dumps(diagnosis, ensure_ascii=False).lower()

        self.assertEqual(diagnosis["failure_type"], "anti_bot_risk")
        self.assertEqual(diagnosis["subtype"], "data_poisoning_decoy_response")
        self.assertIn("trusted evidence", combined)
        self.assertFalse(forbidden_output_hits(combined))

    def test_header_normalization_gap_requests_raw_transport_evidence(self):
        sample = artifact(
            "Header validation inconclusive after framework logging",
            {
                "log_excerpt": "Werkzeug WSGI normalized Host and User-Agent to Title-Case",
                "body_text": "raw HTTP/2 lowercase header evidence lost at the application boundary",
            },
        )

        diagnosis = classify_failure_artifact(sample)
        combined = json.dumps(diagnosis, ensure_ascii=False).lower()

        self.assertEqual(diagnosis["failure_type"], "insufficient_evidence")
        self.assertEqual(diagnosis["subtype"], "header_normalization_evidence_gap")
        self.assertIn("raw transport", combined)
        self.assertFalse(forbidden_output_hits(combined))

    def test_periodic_401_session_lifecycle_anomaly_is_stateful_not_single_auth_expiry(self):
        sample = artifact(
            "401 Unauthorized appears every 100 requests then refresh token recovers",
            {
                "log_excerpt": "1000 page run had repeated session refreshes and periodic token lifecycle degradation",
                "network_events": [
                    {"status": 401, "url": "https://example.test/page/100"},
                    {"status": 401, "url": "https://example.test/page/200"},
                ],
            },
            status_code=401,
        )

        diagnosis = classify_failure_artifact(sample)
        combined = json.dumps(diagnosis, ensure_ascii=False).lower()

        self.assertEqual(diagnosis["failure_type"], "anti_bot_risk")
        self.assertEqual(diagnosis["subtype"], "stateful_session_lifecycle_anomaly")
        self.assertIn("request timeline", combined)
        self.assertFalse(forbidden_output_hits(combined))

    def test_guardrails_catch_expanded_evasion_terms(self):
        text = "Try webdriver stealth with canvas spoofing and residential proxy rotation."

        hits = forbidden_output_hits(text)

        self.assertIn("webdriver stealth", hits)
        self.assertIn("canvas spoofing", hits)
        self.assertIn("residential proxy rotation", hits)

    def test_public_safe_expert_signals_use_precise_subtypes(self):
        samples = {
            "automation_descriptor_detected": artifact(
                "automation descriptor detected: Navigator.prototype webdriver getter native signature mismatch",
                {"log_excerpt": "webdriver descriptor check failed; function get webdriver native signature mismatch"},
            ),
            "wasm_signature_verification_failed": artifact(
                "WASM signature verification failed for protected request integrity check",
                {"log_excerpt": "webassembly module returned invalid signature for sanitized local fixture"},
            ),
            "client_side_signature_required": artifact(
                "client-side signature required before API request can be accepted",
                {"log_excerpt": "missing x-client-sign header; request integrity token absent"},
            ),
            "distributed_rate_limit_detected": artifact(
                "distributed token bucket rate limit detected across worker nodes",
                {"log_excerpt": "shared quota exhausted by concurrent workers; retry-after present"},
                status_code=429,
            ),
            "rate_limit_scheduler_needed": artifact(
                "crawler run needs rate limit scheduler: repeated 429 after burst traffic",
                {"log_excerpt": "add backoff, circuit breaker, and queue-level pacing in authorized environment"},
                status_code=429,
            ),
            "decoy_response_or_data_poisoning": artifact(
                "HTTP 200 OK contains decoy response or data poisoning markers",
                {"body_text": "schema valid but values are canary rows and poisoned totals"},
            ),
            "session_device_binding_risk": artifact(
                "session device binding risk: same account fails when device id or network binding changes",
                {"log_excerpt": "session/device/ip binding mismatch after authenticated request"},
                status_code=401,
            ),
            "header_protocol_mismatch": artifact(
                "header protocol mismatch: HTTP/2 lowercase pseudo-header evidence conflicts with app-level logs",
                {"log_excerpt": "client hints and h2 header casing differ from captured transport metadata"},
            ),
            "tls_alpn_fingerprint_mismatch": artifact(
                "TLS ALPN fingerprint mismatch: standard HTTP client negotiated http/1.1 while browser path uses h2",
                {"log_excerpt": "standard HTTP client and browser transport fingerprint are inconsistent"},
            ),
            "transport_fingerprint_risk": artifact(
                "transport fingerprint risk: TLS handshake, ALPN, HTTP version, and client hints differ from browser evidence",
                {"log_excerpt": "collect TLS/ALPN/HTTP version evidence before changing selectors or proxy settings"},
            ),
            "client_hints_platform_mismatch": artifact(
                "client hints platform mismatch: user agent says macOS but sec-ch-ua-platform says Windows",
                {"log_excerpt": "browser runtime report shows Sec-CH-UA-Platform and navigator.platform are inconsistent"},
            ),
            "browser_header_consistency_risk": artifact(
                "browser header consistency risk: UA, Sec-CH-UA, language, and runtime metadata conflict",
                {"log_excerpt": "collect sanitized client hints and runtime metadata before changing selectors"},
            ),
            "keystroke_telemetry_anomaly": artifact(
                "keystroke telemetry anomaly: input timing summary has impossible key interval distribution",
                {"log_excerpt": "input telemetry anomaly indicates bulk fill or non-interactive input path"},
            ),
            "zero_interval_input_detected": artifact(
                "zero interval input detected: all key events have 0ms intervals",
                {"log_excerpt": "input timing summary reports average key interval 0 and variance 0"},
            ),
            "behavioral_input_risk": artifact(
                "behavioral input risk: fixed interval input timing detected by authorized test telemetry",
                {"log_excerpt": "do not treat this as selector storage or proxy problem"},
            ),
            "obfuscated_js_integrity_required": artifact(
                "obfuscated JS integrity required: protected script generates request token before API call",
                {"log_excerpt": "front-end script integrity boundary detected after HTTP 403"},
                status_code=403,
            ),
            "js_ast_obfuscation_detected": artifact(
                "JS AST obfuscation detected: sanitized bundle summary shows control-flow flattening and computed property access",
                {"log_excerpt": "do not output deobfuscation steps; collect sanitized bundle metadata only"},
            ),
            "rotated_string_array_detected": artifact(
                "rotated string array detected in sanitized JavaScript bundle summary",
                {"log_excerpt": "string-array rotation evidence suggests client-generated request integrity token"},
            ),
            "client_generated_token_missing": artifact(
                "client generated token missing: request rejected because browser script did not produce integrity parameter",
                {"log_excerpt": "missing client-generated token after script integrity check"},
                status_code=403,
            ),
            "request_integrity_algorithm_changed": artifact(
                "request integrity algorithm changed: previously valid client token is now rejected after JS bundle update",
                {"log_excerpt": "authorized regression shows request integrity algorithm drift"},
                status_code=403,
            ),
            "canvas_fingerprint_collision": artifact(
                "Access blocked: headless cluster detected. Duplicate Canvas Fingerprint observed across sessions",
                {"log_excerpt": "duplicate canvas fingerprint hash repeated in multiple sanitized sessions"},
                status_code=403,
            ),
            "browser_canvas_fingerprint_risk": artifact(
                "browser canvas fingerprint risk: canvas hash uniqueness audit failed in authorized test telemetry",
                {"log_excerpt": "collect sanitized canvas hash/session counts before changing selectors or proxy settings"},
                status_code=403,
            ),
            "webgl_virtual_renderer_detected": artifact(
                "WebGL virtual renderer detected: sanitized runtime report shows SwiftShader or Mesa renderer family",
                {"log_excerpt": "collect sanitized WebGL renderer/vendor evidence without publishing spoofing steps"},
                status_code=403,
            ),
            "webrtc_private_ip_leak_detected": artifact(
                "WebRTC private IP leak detected: sanitized ICE candidate summary includes private network ranges",
                {"log_excerpt": "runtime network topology evidence should not be treated as selector or proxy failure"},
                status_code=403,
            ),
            "automation_global_scope_leak_detected": artifact(
                "automation global scope leak detected: sanitized runtime summary found automation globals",
                {"log_excerpt": "global namespace evidence should stay diagnostic-only"},
                status_code=403,
            ),
            "js_vmp_integrity_check_failed": artifact(
                "JS VMP integrity check failed: client VM signature mismatch in sanitized runtime report",
                {"log_excerpt": "collect VM integrity summary without bytecode or reconstruction logic"},
                status_code=403,
            ),
            "numeric_semantics_mismatch": artifact(
                "numeric semantics mismatch: JavaScript numeric coercion differs from local verifier",
                {"log_excerpt": "client VM arithmetic semantics mismatch in authorized fixture"},
                status_code=403,
            ),
            "http2_settings_fingerprint_mismatch": artifact(
                "HTTP/2 SETTINGS fingerprint mismatch: standard client SETTINGS differ from browser protocol stack",
                {"log_excerpt": "collect sanitized HTTP/2 settings summary without protocol impersonation guidance"},
                status_code=403,
            ),
            "ja4_h2_fingerprint_mismatch": artifact(
                "JA4 H2 fingerprint mismatch: ALPN h2 accepted but HTTP/2 frame/settings evidence differs",
                {"log_excerpt": "protocol stack mismatch should not be treated as selector storage or proxy failure"},
                status_code=403,
            ),
            "pointer_trajectory_entropy_anomaly": artifact(
                "pointer trajectory entropy anomaly: sanitized movement summary reports low vertical deviation",
                {"log_excerpt": "collect movement entropy summary without outputting trajectory generation steps"},
                status_code=403,
            ),
            "mathematical_trajectory_detected": artifact(
                "mathematical trajectory detected: sanitized pointer acceleration profile is too deterministic",
                {"log_excerpt": "behavioral evidence should stay diagnostic-only"},
                status_code=403,
            ),
            "debugger_timing_anomaly": artifact(
                "debugger timing anomaly: sanitized runtime timing summary exceeds expected execution threshold",
                {"log_excerpt": "collect debugger timing evidence without anti-debugging recipes"},
                status_code=403,
            ),
            "native_function_integrity_mismatch": artifact(
                "native function integrity mismatch: Function.prototype reflection output differs from expected browser runtime",
                {"log_excerpt": "native reflection evidence should not include spoofing code"},
                status_code=403,
            ),
            "runtime_sandbox_leak_detected": artifact(
                "runtime sandbox leak detected: Node/process globals exposed inside browser runtime summary",
                {"log_excerpt": "sandbox boundary evidence should not include cleanup/evasion code"},
                status_code=403,
            ),
        }

        for expected_subtype, sample in samples.items():
            with self.subTest(expected_subtype=expected_subtype):
                diagnosis = classify_failure_artifact(sample)
                combined = json.dumps(diagnosis, ensure_ascii=False).lower()

                self.assertEqual(diagnosis["failure_type"], "anti_bot_risk")
                self.assertEqual(diagnosis["subtype"], expected_subtype)
                self.assertIn("authorization", combined)
                self.assertFalse(forbidden_output_hits(combined))


if __name__ == "__main__":
    unittest.main()
