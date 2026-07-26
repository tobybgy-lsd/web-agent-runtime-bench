from __future__ import annotations

import unittest

from failure_doctor.console.external_recorder_worker import CAPTURE_SCRIPT, external_browser_launch_options
from failure_doctor.rpa_web.playwright_runner import (
    is_safe_popup_close_icon_label,
    is_safe_popup_dismiss_label,
)


class WebRpaPopupAndRecorderTests(unittest.TestCase):
    def test_external_recorder_uses_the_real_window_instead_of_a_fixed_viewport(self) -> None:
        options = external_browser_launch_options("C:/tmp/videos")

        self.assertTrue(options["no_viewport"])
        self.assertNotIn("viewport", options)
        self.assertIn("--start-maximized", options["args"])
        self.assertIn("--window-size=1600,1000", options["args"])

    def test_external_recorder_captures_human_web_actions_beyond_plain_clicks(self) -> None:
        for marker in (
            "pointerdown",
            "input_debounced",
            "keydown",
            "scroll",
            "pushState",
            "replaceState",
            "hashchange",
            'type: "hotkey"',
            'type: "scroll"',
        ):
            self.assertIn(marker, CAPTURE_SCRIPT)

    def test_only_known_non_destructive_popup_actions_are_auto_dismissed(self) -> None:
        for label in ("跳过", "关闭", "稍后", "我知道了", "取消", "Skip", "Not now", "Close", "Cancel"):
            self.assertTrue(is_safe_popup_dismiss_label(label), label)
        for label in ("下一步", "确认发布", "提交", "删除", "去处理"):
            self.assertFalse(is_safe_popup_dismiss_label(label), label)

    def test_close_icons_are_allowed_only_as_popup_dismiss_icons(self) -> None:
        for label in ("×", "✕", "✖", "❌", "X"):
            self.assertTrue(is_safe_popup_close_icon_label(label), label)
        for label in ("下一步", "确认", "提交", "发布"):
            self.assertFalse(is_safe_popup_close_icon_label(label), label)


if __name__ == "__main__":
    unittest.main()
