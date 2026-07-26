from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


def _winget_candidates() -> list[Path]:
    root = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
    if not root.exists():
        return []
    return sorted(root.glob("Genymobile.scrcpy_*/*/scrcpy.exe"), reverse=True)


@dataclass(frozen=True)
class MirrorProcess:
    session_id: str
    kind: str
    pid: int
    command: list[str]
    stdout_log: str
    stderr_log: str
    record_path: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


class ScrcpySidecar:
    """Run scrcpy as a visual and recording sidecar for Android automation.

    ADB/Appium remains responsible for execution and element location. This
    adapter only starts a realtime mirror or writes video evidence.
    """

    def __init__(
        self,
        *,
        binary: str = "",
        output_dir: str | Path = "outputs/mirror",
        max_size: int | None = None,
        bit_rate: str = "",
        max_fps: int | None = None,
        window_title: str = "RPA Android Live Mirror",
        stay_awake: bool = True,
        no_audio: bool = False,
    ) -> None:
        self.binary = str(binary or os.environ.get("RPA_SCRCPY_PATH") or "scrcpy").strip()
        self.output_path = Path(output_dir).expanduser()
        self.max_size = max_size
        self.bit_rate = str(bit_rate or "").strip()
        self.max_fps = max_fps
        self.window_title = str(window_title or "").strip()
        self.stay_awake = stay_awake
        self.no_audio = no_audio

    def resolve_binary(self) -> str:
        candidate = Path(self.binary).expanduser()
        if candidate.exists() and candidate.is_file():
            return str(candidate.resolve())
        if candidate.is_absolute() or candidate.parent != Path("."):
            return ""
        discovered = shutil.which(self.binary)
        if discovered:
            return discovered
        for winget_path in _winget_candidates():
            if winget_path.is_file():
                return str(winget_path)
        return ""

    def check(self) -> dict[str, Any]:
        binary = self.resolve_binary()
        if not binary:
            return {
                "status": "missing",
                "binary": self.binary,
                "message": "scrcpy was not found; install it or set RPA_SCRCPY_PATH.",
            }
        try:
            completed = subprocess.run(
                [binary, "--version"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=8,
                shell=False,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return {"status": "failed", "binary": binary, "message": str(exc)}
        lines = (completed.stdout or completed.stderr or "").splitlines()
        return {
            "status": "ready" if completed.returncode == 0 else "failed",
            "binary": binary,
            "version": lines[0] if lines else "",
            "returncode": completed.returncode,
        }

    def next_record_path(self) -> Path:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return self.output_path / f"android_mirror_{stamp}_{uuid.uuid4().hex[:6]}.mp4"

    def build_mirror_command(self, serial: str = "") -> list[str]:
        binary = self.resolve_binary()
        if not binary:
            raise FileNotFoundError("scrcpy was not found; install it or set RPA_SCRCPY_PATH")
        command = [binary]
        if serial:
            command.extend(["--serial", serial])
        if self.max_size:
            command.extend(["--max-size", str(self.max_size)])
        if self.bit_rate:
            command.extend(["--video-bit-rate", self.bit_rate])
        if self.max_fps:
            command.extend(["--max-fps", str(self.max_fps)])
        if self.window_title:
            command.extend(["--window-title", self.window_title])
        if self.stay_awake:
            command.append("--stay-awake")
        if self.no_audio:
            command.append("--no-audio")
        return command

    def build_record_command(
        self,
        serial: str = "",
        output_path: str | Path | None = None,
        *,
        no_display: bool = False,
    ) -> tuple[list[str], Path]:
        target = Path(output_path).expanduser() if output_path else self.next_record_path()
        command = self.build_mirror_command(serial)
        command.extend(["--record", str(target)])
        if no_display:
            command.append("--no-display")
        return command, target

    def start_mirror(self, serial: str = "") -> tuple[MirrorProcess, subprocess.Popen[Any]]:
        return self._start("mirror", self.build_mirror_command(serial), None)

    def start_record(
        self,
        serial: str = "",
        output_path: str | Path | None = None,
        *,
        no_display: bool = False,
    ) -> tuple[MirrorProcess, subprocess.Popen[Any]]:
        command, target = self.build_record_command(serial, output_path, no_display=no_display)
        target.parent.mkdir(parents=True, exist_ok=True)
        return self._start("record", command, target)

    def _start(
        self,
        kind: str,
        command: list[str],
        record_path: Path | None,
    ) -> tuple[MirrorProcess, subprocess.Popen[Any]]:
        self.output_path.mkdir(parents=True, exist_ok=True)
        session_id = f"{kind}-{uuid.uuid4().hex[:10]}"
        stdout_log = self.output_path / f"{session_id}.stdout.log"
        stderr_log = self.output_path / f"{session_id}.stderr.log"
        creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) if sys.platform.startswith("win") else 0
        stdout_handle = stdout_log.open("w", encoding="utf-8", errors="replace")
        stderr_handle = stderr_log.open("w", encoding="utf-8", errors="replace")
        try:
            process = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=stdout_handle,
                stderr=stderr_handle,
                shell=False,
                creationflags=creationflags,
                start_new_session=not sys.platform.startswith("win"),
            )
        finally:
            stdout_handle.close()
            stderr_handle.close()
        metadata = MirrorProcess(
            session_id=session_id,
            kind=kind,
            pid=int(process.pid),
            command=command,
            stdout_log=str(stdout_log),
            stderr_log=str(stderr_log),
            record_path=str(record_path) if record_path else None,
        )
        return metadata, process


def stop_process(process: subprocess.Popen[Any], timeout: float = 5.0) -> dict[str, Any]:
    """Stop scrcpy gracefully so its recording container can be finalized."""

    if process.poll() is not None:
        return {"status": "stopped", "returncode": process.returncode}
    try:
        if sys.platform.startswith("win"):
            process.send_signal(signal.CTRL_BREAK_EVENT)
        else:
            process.terminate()
        process.wait(timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        process.terminate()
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=timeout)
    return {"status": "stopped", "returncode": process.returncode}
