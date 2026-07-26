from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from failure_doctor.android.cli import handle_android
from failure_doctor.android.mirror import ScrcpySidecar, stop_process


class AndroidMirrorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.binary = self.root / "scrcpy.exe"
        self.binary.write_bytes(b"")

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_build_mirror_command_uses_explicit_device_and_quality(self) -> None:
        sidecar = ScrcpySidecar(
            binary=str(self.binary),
            output_dir=self.root,
            max_size=1080,
            bit_rate="8M",
            max_fps=60,
        )
        command = sidecar.build_mirror_command("PHONE123")
        self.assertEqual(command[0], str(self.binary.resolve()))
        self.assertEqual(command[1:3], ["--serial", "PHONE123"])
        self.assertIn("--max-size", command)
        self.assertIn("--video-bit-rate", command)
        self.assertIn("--max-fps", command)
        self.assertIn("--stay-awake", command)

    def test_record_command_supports_headless_evidence(self) -> None:
        sidecar = ScrcpySidecar(binary=str(self.binary), output_dir=self.root)
        output = self.root / "evidence" / "run.mp4"
        command, target = sidecar.build_record_command("PHONE123", output, no_display=True)
        self.assertEqual(target, output)
        self.assertIn("--record", command)
        self.assertIn(str(output), command)
        self.assertIn("--no-display", command)

    def test_missing_binary_is_an_explicit_failure(self) -> None:
        result = ScrcpySidecar(binary=str(self.root / "missing.exe")).check()
        self.assertEqual(result["status"], "missing")
        self.assertIn("scrcpy", result["message"])

    @patch("failure_doctor.android.mirror.subprocess.Popen")
    def test_start_record_returns_real_process_metadata(self, popen: unittest.mock.Mock) -> None:
        process = popen.return_value
        process.pid = 4321
        sidecar = ScrcpySidecar(binary=str(self.binary), output_dir=self.root)
        output = self.root / "nested" / "record.mp4"
        metadata, returned = sidecar.start_record("PHONE123", output)
        self.assertIs(returned, process)
        self.assertEqual(metadata.pid, 4321)
        self.assertEqual(metadata.record_path, str(output))
        self.assertTrue(output.parent.is_dir())
        popen.assert_called_once()
        self.assertEqual(
            popen.call_args.kwargs["start_new_session"],
            not sys.platform.startswith("win"),
        )

    def test_stop_process_uses_graceful_signal_before_force(self) -> None:
        class FakeProcess:
            returncode = None

            def __init__(self) -> None:
                self.signals: list[object] = []
                self.terminated = False

            def poll(self):
                return None

            def send_signal(self, value):
                self.signals.append(value)
                self.returncode = 0

            def terminate(self):
                self.terminated = True
                self.returncode = 0

            def wait(self, timeout=None):
                return 0

            def kill(self):
                self.returncode = -9

        process = FakeProcess()
        result = stop_process(process)  # type: ignore[arg-type]
        self.assertEqual(result["status"], "stopped")
        if sys.platform.startswith("win"):
            self.assertTrue(process.signals)
        else:
            self.assertTrue(process.terminated)

    @patch("failure_doctor.android.cli.time.sleep", return_value=None)
    @patch("failure_doctor.android.cli._mirror_from_args")
    def test_mirror_start_rejects_immediate_process_exit(self, mirror_factory, _sleep) -> None:
        metadata = SimpleNamespace(as_dict=lambda: {"pid": 7})
        process = SimpleNamespace(poll=lambda: 1)
        mirror_factory.return_value.start_mirror.return_value = (metadata, process)
        result = handle_android(SimpleNamespace(android_command="mirror-start", serial="PHONE123"))
        self.assertEqual(result, 2)

    @patch("failure_doctor.android.cli.time.sleep", return_value=None)
    @patch("failure_doctor.android.cli._mirror_from_args")
    def test_mirror_start_accepts_running_process(self, mirror_factory, _sleep) -> None:
        metadata = SimpleNamespace(as_dict=lambda: {"pid": 7})
        process = SimpleNamespace(poll=lambda: None)
        mirror_factory.return_value.start_mirror.return_value = (metadata, process)
        result = handle_android(SimpleNamespace(android_command="mirror-start", serial="PHONE123"))
        self.assertEqual(result, 0)


if __name__ == "__main__":
    unittest.main()
