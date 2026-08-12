from __future__ import annotations

import json
import mimetypes
import os
import base64
import hashlib
import re
import secrets
import signal
import shutil
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
import xml.etree.ElementTree as ET
import importlib.util
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib import request
from urllib.parse import parse_qs, unquote, urlparse

from .readers import build_report_index, read_console_report
from .redaction import dumps_json
from .security import ConsoleSecurityError, assert_host_allowed, make_local_token, safe_join, validate_local_token
from .unified_evidence import build_unified_evidence_summary
from .workspace import append_audit, import_report, init_workspace, list_report_dirs, load_manifest, read_audit
from failure_doctor.kb.store import KnowledgeBase
from failure_doctor.benchmark.runner import run_benchmark
from failure_doctor.lan_worker.controller import LanWorkerController, WorkerProtocolError
from failure_doctor.rpa_web.business_runner import PlaywrightTemplateRunner, RecordedDraftRunner
from failure_doctor.rpa_web.browser_backends import browser_backend_status_payload
from failure_doctor.rpa_web.datasource import (
    DataSourceConfig,
    create_data_source_adapter,
    load_table_file,
    rows_to_csv,
    validate_datasource_config,
)
from failure_doctor.rpa_web.runner import batch_dry_run, dry_run_task, normalize_console_step
from failure_doctor.rpa_web.safety import guard_steps
from failure_doctor.rpa_web.sop import AccountManager, SopPlanner, classify_interruption, load_run_state, save_run_state, SopRunState
from failure_doctor.rpa_web.task_templates import get_task_template, list_task_templates
from failure_doctor.rpa_web.variables import resolve_variables, suggest_variable_bindings


PACKAGE_DIR = Path(__file__).resolve().parent
STATIC_DIR = PACKAGE_DIR / "static"
TEMPLATE_DIR = PACKAGE_DIR / "templates"
PROJECT_ROOT = PACKAGE_DIR.parent.parent
WEB_RPA_SAMPLE_DATASOURCE = PROJECT_ROOT / "examples" / "web_rpa_products.csv"
_OPS_WORKERS: dict[str, dict[str, Any]] = {}
_RECORDING_PROCESSES: dict[str, subprocess.Popen[Any]] = {}
_ANDROID_TOUCH_LISTENERS: dict[str, dict[str, Any]] = {}
_ANDROID_MIRROR_PROCESSES: dict[str, dict[str, Any]] = {}


def _find_scrcpy_executable() -> str:
    candidates: list[Path | str | None] = [
        os.environ.get("RPA_SCRCPY_PATH"),
        shutil.which("scrcpy"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links" / "scrcpy.exe",
        Path("D:/QtScrcpy/scrcpy.exe"),
        Path("D:/qtscrcpy/scrcpy.exe"),
        Path("C:/Program Files/scrcpy/scrcpy.exe"),
    ]
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate).expanduser()
        if path.exists():
            return str(path)
        if isinstance(candidate, str) and shutil.which(candidate):
            return shutil.which(candidate) or ""
    winget_root = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
    if winget_root.exists():
        for candidate in sorted(winget_root.glob("Genymobile.scrcpy_*/*/scrcpy.exe"), reverse=True):
            if candidate.exists():
                return str(candidate)
    return ""


def _scrcpy_base_command(serial: str = "") -> list[str]:
    binary = _find_scrcpy_executable()
    if not binary:
        raise RuntimeError("scrcpy not found. Install scrcpy or set RPA_SCRCPY_PATH.")
    cmd = [binary]
    if serial:
        cmd += ["--serial", _safe_adb_serial(serial)]
    cmd += [
        "--max-size",
        os.environ.get("RPA_SCRCPY_MAX_SIZE", "1080"),
        "--video-bit-rate",
        os.environ.get("RPA_SCRCPY_BIT_RATE", "8M"),
        "--max-fps",
        os.environ.get("RPA_SCRCPY_MAX_FPS", "60"),
        "--window-title",
        "RPA Android Live Mirror",
        "--stay-awake",
    ]
    return cmd


def _start_android_mirror_process(workspace: Path, serial: str, *, record: bool = False) -> dict[str, Any]:
    out_dir = workspace / "outputs" / "mirror"
    out_dir.mkdir(parents=True, exist_ok=True)
    session_id = f"{'record' if record else 'mirror'}-{uuid.uuid4().hex[:10]}"
    cmd = _scrcpy_base_command(serial)
    record_path = None
    if record:
        record_path = out_dir / f"android_mirror_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}.mp4"
        cmd += ["--record", str(record_path)]
    stdout_log = out_dir / f"{session_id}.stdout.log"
    stderr_log = out_dir / f"{session_id}.stderr.log"
    creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) if sys.platform.startswith("win") else 0
    proc = subprocess.Popen(
        cmd,
        stdout=stdout_log.open("w", encoding="utf-8", errors="replace"),
        stderr=stderr_log.open("w", encoding="utf-8", errors="replace"),
        stdin=subprocess.DEVNULL,
        shell=False,
        creationflags=creationflags,
    )
    payload = {
        "status": "started",
        "session_id": session_id,
        "kind": "record" if record else "mirror",
        "serial": serial,
        "pid": proc.pid,
        "command": cmd,
        "stdout_log": str(stdout_log),
        "stderr_log": str(stderr_log),
        "record_path": str(record_path) if record_path else "",
        "started_at": datetime.utcnow().isoformat() + "Z",
    }
    _ANDROID_MIRROR_PROCESSES[session_id] = {"process": proc, **payload}
    return payload


def _stop_android_mirror_process(session_id: str) -> dict[str, Any]:
    if session_id == "all":
        stopped = []
        for key in list(_ANDROID_MIRROR_PROCESSES):
            stopped.append(_stop_android_mirror_process(key))
        return {"status": "ok", "stopped": stopped}
    session = _ANDROID_MIRROR_PROCESSES.pop(str(session_id or ""), None)
    if not session:
        return {"status": "not_found", "session_id": session_id}
    proc = session.get("process")
    if isinstance(proc, subprocess.Popen) and proc.poll() is None:
        if sys.platform.startswith("win"):
            try:
                proc.send_signal(signal.CTRL_BREAK_EVENT)
            except Exception:
                proc.terminate()
        else:
            proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)
    record_path = str(session.get("record_path") or "")
    record_size = 0
    record_ready = False
    if record_path:
        path = Path(record_path)
        if path.exists():
            record_size = path.stat().st_size
            record_ready = record_size > 4096
    return {
        "status": "stopped",
        "session_id": session_id,
        "returncode": proc.returncode if isinstance(proc, subprocess.Popen) else None,
        "record_path": record_path,
        "record_size": record_size,
        "record_ready": record_ready,
    }


def _safe_upload_name(name: str, default: str = "datasource.csv") -> str:
    text = Path(str(name or default)).name
    text = re.sub(r"[^A-Za-z0-9._\-\u4e00-\u9fff]+", "_", text).strip("._")
    return text or default


def _find_ocr_python() -> str:
    candidates: list[Path | str | None] = [
        os.environ.get("RPA_OCR_PYTHON"),
        Path.cwd() / "OCR_Runtime" / ".venv" / "Scripts" / "python.exe",
        Path(sys.executable).resolve().parent / "OCR_Runtime" / ".venv" / "Scripts" / "python.exe",
        Path("D:/OCR_Runtime/.venv/Scripts/python.exe"),
    ]
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate).expanduser()
        if path.exists():
            return str(path)
    return shutil.which("python") or shutil.which("py") or ""


def _find_appium_python() -> str:
    candidates: list[Path | str | None] = [
        os.environ.get("RPA_APPIUM_PYTHON"),
        shutil.which("python"),
        shutil.which("py"),
        Path("C:/Users/Administrator/AppData/Local/Programs/Python/Python312/python.exe"),
        Path.cwd() / "Appium_Runtime" / ".venv" / "Scripts" / "python.exe",
    ]
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate).expanduser()
        executable = str(path) if path.exists() else str(candidate)
        try:
            probe = subprocess.run(
                [executable, "-c", "import importlib.util; raise SystemExit(0 if importlib.util.find_spec('appium') else 2)"],
                capture_output=True,
                text=True,
                timeout=8,
                shell=False,
            )
            if probe.returncode == 0:
                return executable
        except Exception:
            continue
    return ""


def _now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _recording_dir(workspace: Path | str) -> Path:
    return Path(workspace).expanduser().resolve() / "recording_sessions"


def _recording_session_dir(workspace: Path | str, session_id: str) -> Path:
    safe_id = "".join(ch for ch in session_id if ch.isalnum() or ch in {"-", "_"})
    if not safe_id:
        raise ValueError("Invalid recording session id")
    return _recording_dir(workspace) / safe_id


def _read_recording_state(session_dir: Path) -> dict[str, Any]:
    return _read_json_file(session_dir / "state.json", {
        "status": "starting",
        "url": "",
        "title": "",
        "event_count": 0,
    })


def _read_recording_events(session_dir: Path) -> list[dict[str, Any]]:
    events_path = session_dir / "events.jsonl"
    if not events_path.exists():
        return []
    events: list[dict[str, Any]] = []
    for line in events_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            events.append(item)
    return events


def _recording_event_to_step(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": item.get("seq") or uuid.uuid4().hex,
        "type": item.get("type") or "click",
        "target": item.get("target") or "",
        "val": item.get("val") or "",
        "dataField": "",
        "note": item.get("note") or "",
    }


def _find_adb_executable() -> str:
    candidates: list[Path | str | None] = [
        os.environ.get("RPA_ADB"),
        shutil.which("adb"),
        Path("D:/Program Files/MuMuPlayer/nx_main/adb.exe"),
        Path("D:/Program Files/MuMuPlayer/nx_device/12.0/shell/adb.exe"),
        Path("C:/Program Files/Android/platform-tools/adb.exe"),
        Path.home() / "AppData" / "Local" / "Android" / "Sdk" / "platform-tools" / "adb.exe",
    ]
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate).expanduser()
        if path.exists():
            return str(path)
        if isinstance(candidate, str) and shutil.which(candidate):
            return str(candidate)
    return ""


def _run_adb(args: list[str], timeout: int = 10, *, binary: bool = False) -> subprocess.CompletedProcess[Any]:
    adb = _find_adb_executable()
    if not adb:
        raise RuntimeError("ADB executable not found")
    return subprocess.run(
        [adb, *args],
        timeout=timeout,
        capture_output=True,
        text=not binary,
        shell=False,
    )


def _android_calibration_dir(workspace: Path | str) -> Path:
    path = Path(workspace).expanduser().resolve() / "android_calibration"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _android_calibration_file(workspace: Path | str, serial: str) -> Path:
    safe = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in _safe_adb_serial(serial))
    return _android_calibration_dir(workspace) / f"{safe}.json"


def _read_android_calibration(workspace: Path | str, serial: str) -> dict[str, Any]:
    path = _android_calibration_file(workspace, serial)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_android_calibration(workspace: Path | str, serial: str, calibration: dict[str, Any]) -> dict[str, Any]:
    data = dict(calibration)
    data["serial"] = _safe_adb_serial(serial)
    data["updated_at"] = datetime.utcnow().isoformat() + "Z"
    path = _android_calibration_file(workspace, serial)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    data["path"] = str(path)
    return data


def _write_android_apk_calibration(workspace: Path | str, payload: dict[str, Any]) -> dict[str, Any]:
    device_key = str(payload.get("serial") or payload.get("device_key") or payload.get("model") or "apk-device").strip()
    safe = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in device_key)[:80] or "apk-device"
    data = {
        "status": "ok",
        "source": "calibration-apk",
        "device_key": device_key,
        "screen_width": int(payload.get("screen_width") or 0),
        "screen_height": int(payload.get("screen_height") or 0),
        "density": payload.get("density"),
        "status_bar": payload.get("status_bar"),
        "nav_bar": payload.get("nav_bar"),
        "orientation": payload.get("orientation") or "",
        "brand": payload.get("brand") or "",
        "model": payload.get("model") or "",
        "sdk": payload.get("sdk") or "",
        "points": payload.get("points") if isinstance(payload.get("points"), list) else [],
        "updated_at": datetime.utcnow().isoformat() + "Z",
    }
    path = _android_calibration_dir(workspace) / f"apk-{safe}.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    data["path"] = str(path)
    return data


def _parse_adb_wm_size(output: str) -> tuple[int, int]:
    import re

    matches = re.findall(r"(\d+)\s*x\s*(\d+)", str(output or ""))
    if not matches:
        return 1080, 1920
    width, height = matches[-1]
    return int(width), int(height)


def _parse_getevent_abs_ranges(output: str) -> dict[str, Any]:
    import re

    ranges: dict[str, dict[str, int]] = {}
    current = ""
    for line in str(output or "").splitlines():
        if "ABS_MT_POSITION_X" in line or "ABS_X" in line:
            current = "x"
            ranges.setdefault("x", {})
        elif "ABS_MT_POSITION_Y" in line or "ABS_Y" in line:
            current = "y"
            ranges.setdefault("y", {})
        if current:
            min_match = re.search(r"min\s+(-?\d+)", line)
            max_match = re.search(r"max\s+(-?\d+)", line)
            if min_match:
                ranges.setdefault(current, {})["min"] = int(min_match.group(1))
            if max_match:
                ranges.setdefault(current, {})["max"] = int(max_match.group(1))
                current = ""
    return {
        "touch_min_x": ranges.get("x", {}).get("min", 0),
        "touch_max_x": ranges.get("x", {}).get("max", 0),
        "touch_min_y": ranges.get("y", {}).get("min", 0),
        "touch_max_y": ranges.get("y", {}).get("max", 0),
    }


def _parse_getevent_value(value: str) -> int | None:
    normalized = str(value or "").strip().upper()
    if normalized in {"DOWN", "PRESS", "PRESSED"}:
        return 1
    if normalized in {"UP", "RELEASE", "RELEASED"}:
        return 0
    try:
        return int(normalized, 16)
    except ValueError:
        try:
            return int(normalized, 10)
        except ValueError:
            return None


def _build_android_auto_calibration(workspace: Path | str, serial: str) -> dict[str, Any]:
    safe_serial = _safe_adb_serial(serial)
    wm = _run_adb(["-s", safe_serial, "shell", "wm", "size"], timeout=8)
    width, height = _parse_adb_wm_size(wm.stdout or "")
    ranges = {"touch_min_x": 0, "touch_max_x": width - 1, "touch_min_y": 0, "touch_max_y": height - 1}
    try:
        events = _run_adb(["-s", safe_serial, "shell", "getevent", "-lp"], timeout=8)
        parsed = _parse_getevent_abs_ranges(events.stdout or "")
        if parsed.get("touch_max_x", 0) > 0 and parsed.get("touch_max_y", 0) > 0:
            ranges.update(parsed)
    except Exception:
        pass
    calibration = {
        "status": "ok",
        "source": "adb-auto",
        "screen_width": width,
        "screen_height": height,
        "orientation": "portrait" if height >= width else "landscape",
        **ranges,
    }
    return _write_android_calibration(workspace, safe_serial, calibration)


def _map_android_touch_to_screen(raw_x: int, raw_y: int, calibration: dict[str, Any]) -> tuple[int, int]:
    width = int(calibration.get("screen_width") or 1080)
    height = int(calibration.get("screen_height") or 1920)
    min_x = int(calibration.get("touch_min_x") or 0)
    max_x = int(calibration.get("touch_max_x") or (width - 1))
    min_y = int(calibration.get("touch_min_y") or 0)
    max_y = int(calibration.get("touch_max_y") or (height - 1))
    if max_x <= min_x:
        max_x = width - 1
    if max_y <= min_y:
        max_y = height - 1
    x = round((raw_x - min_x) * (width - 1) / max(1, max_x - min_x))
    y = round((raw_y - min_y) * (height - 1) / max(1, max_y - min_y))
    return max(0, min(width - 1, x)), max(0, min(height - 1, y))


def _map_scrcpy_window_point(
    point_x: int,
    point_y: int,
    *,
    client_left: int,
    client_top: int,
    client_width: int,
    client_height: int,
    screen_width: int,
    screen_height: int,
) -> tuple[int, int] | None:
    """Map a mouse point inside a letterboxed scrcpy client area to Android pixels."""
    if min(client_width, client_height, screen_width, screen_height) <= 0:
        return None
    scale = min(client_width / screen_width, client_height / screen_height)
    content_width = screen_width * scale
    content_height = screen_height * scale
    content_left = client_left + (client_width - content_width) / 2
    content_top = client_top + (client_height - content_height) / 2
    if not (content_left <= point_x < content_left + content_width and content_top <= point_y < content_top + content_height):
        return None
    mapped_x = round((point_x - content_left) * screen_width / content_width)
    mapped_y = round((point_y - content_top) * screen_height / content_height)
    return max(0, min(screen_width - 1, mapped_x)), max(0, min(screen_height - 1, mapped_y))


def _start_scrcpy_mouse_listener(
    stop_event: threading.Event,
    calibration: dict[str, Any],
    append_event: Any,
) -> threading.Thread | None:
    """Capture mouse clicks in our scrcpy window because scrcpy control does not emit getevent touches."""
    if os.name != "nt":
        return None
    import ctypes

    class Point(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    class Rect(ctypes.Structure):
        _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

    user32 = ctypes.windll.user32
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short
    user32.GetCursorPos.argtypes = [ctypes.POINTER(Point)]
    user32.GetCursorPos.restype = ctypes.c_bool
    user32.WindowFromPoint.argtypes = [Point]
    user32.WindowFromPoint.restype = ctypes.c_void_p
    user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    user32.GetAncestor.restype = ctypes.c_void_p
    user32.GetWindowTextLengthW.argtypes = [ctypes.c_void_p]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetClientRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(Rect)]
    user32.GetClientRect.restype = ctypes.c_bool
    user32.ClientToScreen.argtypes = [ctypes.c_void_p, ctypes.POINTER(Point)]
    user32.ClientToScreen.restype = ctypes.c_bool
    screen_width = int(calibration.get("screen_width") or 0)
    screen_height = int(calibration.get("screen_height") or 0)

    def window_title(hwnd: int) -> str:
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buffer, len(buffer))
        return buffer.value

    def worker() -> None:
        was_down = False
        while not stop_event.is_set():
            is_down = bool(user32.GetAsyncKeyState(0x01) & 0x8000)
            if is_down and not was_down:
                point = Point()
                if user32.GetCursorPos(ctypes.byref(point)):
                    hwnd = user32.WindowFromPoint(point)
                    root = user32.GetAncestor(hwnd, 2) if hwnd else 0  # GA_ROOT
                    if root and "RPA Android Live Mirror" in window_title(root):
                        rect = Rect()
                        top_left = Point(0, 0)
                        if user32.GetClientRect(root, ctypes.byref(rect)) and user32.ClientToScreen(root, ctypes.byref(top_left)):
                            mapped = _map_scrcpy_window_point(
                                point.x,
                                point.y,
                                client_left=top_left.x,
                                client_top=top_left.y,
                                client_width=rect.right - rect.left,
                                client_height=rect.bottom - rect.top,
                                screen_width=screen_width,
                                screen_height=screen_height,
                            )
                            if mapped:
                                append_event({
                                    "type": "tap",
                                    "source": "scrcpy_window_mouse",
                                    "raw_x": point.x,
                                    "raw_y": point.y,
                                    "x": mapped[0],
                                    "y": mapped[1],
                                    "duration_ms": 1,
                                    "created_at": datetime.utcnow().isoformat() + "Z",
                                })
            was_down = is_down
            stop_event.wait(0.015)

    thread = threading.Thread(target=worker, name="scrcpy-window-mouse", daemon=True)
    thread.start()
    return thread


def _build_android_point_step(serial: str, x: int, y: int, *, source: str = "android-listener", raw: dict[str, Any] | None = None, ui_xml: str = "") -> dict[str, Any]:
    node = None
    locator = None
    try:
        xml = str(ui_xml or "").strip() or _dump_android_uiautomator_xml(serial)
        node = _select_android_node_at_point(xml, x, y)
        locator = _android_locator_for_node(node)
    except RuntimeError:
        node = None
        locator = None
    return {
        "id": f"android-{uuid.uuid4().hex[:8]}",
        "type": "android_tap",
        "target": f"{x},{y}",
        "val": "",
        "dataField": "",
        "note": f"Phone tap {x},{y}" + (f" - {locator['label']}" if locator else ""),
        "locator": locator,
        "node": node,
        "source": source,
        "raw": raw or {},
    }


def _start_android_touch_listener(workspace: Path | str, serial: str) -> dict[str, Any]:
    safe_serial = _safe_adb_serial(serial)
    calibration = _read_android_calibration(workspace, safe_serial) or _build_android_auto_calibration(workspace, safe_serial)
    adb = _find_adb_executable()
    if not adb:
        raise RuntimeError("ADB executable not found")
    session_id = f"touch-{uuid.uuid4().hex[:10]}"
    events: list[dict[str, Any]] = []
    events_lock = threading.Lock()
    stop_event = threading.Event()

    def append_event(event: dict[str, Any]) -> None:
        with events_lock:
            event["seq"] = len(events) + 1
            events.append(event)
    proc = subprocess.Popen(
        [adb, "-s", safe_serial, "shell", "getevent", "-lt"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=False,
    )

    def worker() -> None:
        raw_x: int | None = None
        raw_y: int | None = None
        start_raw: tuple[int, int] | None = None
        last_raw: tuple[int, int] | None = None
        gesture_started_at = 0.0
        touching = False

        def emit_gesture() -> None:
            nonlocal start_raw, last_raw, gesture_started_at, touching
            if not start_raw or not last_raw:
                touching = False
                return
            start_x, start_y = _map_android_touch_to_screen(start_raw[0], start_raw[1], calibration)
            end_x, end_y = _map_android_touch_to_screen(last_raw[0], last_raw[1], calibration)
            dx = abs(end_x - start_x)
            dy = abs(end_y - start_y)
            duration_ms = max(1, round((datetime.utcnow().timestamp() - gesture_started_at) * 1000))
            event_type = "tap" if max(dx, dy) < 28 and duration_ms < 900 else "swipe"
            event: dict[str, Any] = {
                "type": event_type,
                "source": "android_device_touch",
                "raw_x": last_raw[0],
                "raw_y": last_raw[1],
                "x": end_x,
                "y": end_y,
                "duration_ms": duration_ms,
                "created_at": datetime.utcnow().isoformat() + "Z",
            }
            if event_type == "swipe":
                event.update({
                    "x1": start_x,
                    "y1": start_y,
                    "x2": end_x,
                    "y2": end_y,
                })
            append_event(event)
            start_raw = None
            last_raw = None
            touching = False

        while not stop_event.is_set():
            if proc.stdout is None:
                break
            line = proc.stdout.readline()
            if not line:
                if proc.poll() is not None:
                    break
                continue
            parts = line.strip().split()
            if len(parts) < 4:
                continue
            code = parts[-2]
            value = parts[-1]
            parsed_value = _parse_getevent_value(value)
            if parsed_value is None:
                continue
            if code == "ABS_MT_TRACKING_ID" and parsed_value >= 0:
                touching = True
                start_raw = None
                last_raw = None
                gesture_started_at = datetime.utcnow().timestamp()
            elif code == "ABS_MT_TRACKING_ID" and parsed_value in (0xFFFFFFFF, -1):
                emit_gesture()
            elif code == "BTN_TOUCH" and parsed_value == 1:
                touching = True
                gesture_started_at = datetime.utcnow().timestamp()
                start_raw = None
                last_raw = None
            elif code == "BTN_TOUCH" and parsed_value == 0:
                emit_gesture()
            elif code in {"ABS_MT_POSITION_X", "ABS_X"}:
                raw_x = parsed_value
            elif code in {"ABS_MT_POSITION_Y", "ABS_Y"}:
                raw_y = parsed_value
            elif code == "SYN_REPORT" and touching and raw_x is not None and raw_y is not None:
                if start_raw is None:
                    start_raw = (raw_x, raw_y)
                last_raw = (raw_x, raw_y)

    thread = threading.Thread(target=worker, name=f"android-touch-{session_id}", daemon=True)
    thread.start()
    scrcpy_mouse_thread = _start_scrcpy_mouse_listener(stop_event, calibration, append_event)
    _ANDROID_TOUCH_LISTENERS[session_id] = {
        "session_id": session_id,
        "serial": safe_serial,
        "calibration": calibration,
        "events": events,
        "process": proc,
        "stop_event": stop_event,
        "thread": thread,
        "scrcpy_mouse_thread": scrcpy_mouse_thread,
        "events_lock": events_lock,
        "started_at": datetime.utcnow().isoformat() + "Z",
    }
    return {
        "status": "ok",
        "session_id": session_id,
        "serial": safe_serial,
        "calibration": calibration,
        "capture_modes": ["android_device_touch", "scrcpy_window_mouse"] if scrcpy_mouse_thread else ["android_device_touch"],
    }


def _stop_android_touch_listener(session_id: str) -> dict[str, Any]:
    listener = _ANDROID_TOUCH_LISTENERS.pop(str(session_id or ""), None)
    if not listener:
        return {"status": "ok", "session_id": session_id, "stopped": False}
    listener["stop_event"].set()
    proc = listener.get("process")
    if isinstance(proc, subprocess.Popen) and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()
    return {"status": "ok", "session_id": session_id, "stopped": True, "events": len(listener.get("events") or [])}


def _parse_adb_devices(output: str) -> list[dict[str, str]]:
    devices: list[dict[str, str]] = []
    for line in output.splitlines():
        line = line.strip()
        if not line or line.startswith("List of devices"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, status = parts[0], parts[1]
        detail = " ".join(parts[2:])
        model = ""
        for token in parts[2:]:
            if token.startswith("model:"):
                model = token.split(":", 1)[1]
                break
        devices.append({"serial": serial, "status": status, "model": model, "detail": detail})
    return devices


def _first_online_android_serial(devices: list[dict[str, str]]) -> str:
    for device in devices:
        if device.get("status") == "device" and device.get("serial"):
            return str(device["serial"])
    return ""


def _safe_adb_serial(serial: str) -> str:
    serial = str(serial or "").strip()
    if not serial:
        raise ValueError("serial is required")
    allowed = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._:-")
    if any(ch not in allowed for ch in serial):
        raise ValueError("invalid adb serial")
    return serial


def _parse_android_bounds(bounds: str) -> list[int] | None:
    import re

    match = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", str(bounds or "").strip())
    if not match:
        return None
    left, top, right, bottom = [int(part) for part in match.groups()]
    if right < left or bottom < top:
        return None
    return [left, top, right, bottom]


def _android_node_from_element(element: ET.Element) -> dict[str, Any]:
    bounds = _parse_android_bounds(element.attrib.get("bounds", ""))
    return {
        "text": element.attrib.get("text", ""),
        "resource_id": element.attrib.get("resource-id", ""),
        "content_desc": element.attrib.get("content-desc", ""),
        "class_name": element.attrib.get("class", ""),
        "package": element.attrib.get("package", ""),
        "clickable": element.attrib.get("clickable", "") == "true",
        "enabled": element.attrib.get("enabled", "") != "false",
        "bounds": bounds or [0, 0, 0, 0],
    }


def _android_node_score(node: dict[str, Any], x: int, y: int) -> tuple[int, int, int, int, int]:
    left, top, right, bottom = node["bounds"]
    width = max(0, right - left)
    height = max(0, bottom - top)
    area = width * height
    center_x = left + width // 2
    center_y = top + height // 2
    center_distance = abs(center_x - x) + abs(center_y - y)
    has_semantic = int(bool(node.get("resource_id") or node.get("text") or node.get("content_desc")))
    clickable = int(bool(node.get("clickable")))
    enabled = int(bool(node.get("enabled")))
    is_tiny = int(width < 12 or height < 12)
    return (-clickable, -enabled, center_distance, is_tiny, area if has_semantic else area + 1000000)


def _select_android_node_at_point(xml: str, x: int, y: int) -> dict[str, Any] | None:
    if not str(xml or "").strip():
        return None
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return None
    candidates: list[dict[str, Any]] = []
    for element in root.iter("node"):
        node = _android_node_from_element(element)
        left, top, right, bottom = node["bounds"]
        if left <= x <= right and top <= y <= bottom:
            candidates.append(node)
    if not candidates:
        return None
    return sorted(candidates, key=lambda node: _android_node_score(node, x, y))[0]


def _escape_uiautomator_text(value: str) -> str:
    return str(value or "").replace("\\", "\\\\").replace('"', '\\"')


def _android_locator_for_node(node: dict[str, Any] | None) -> dict[str, str] | None:
    if not node:
        return None
    resource_id = str(node.get("resource_id") or "").strip()
    text = str(node.get("text") or "").strip()
    content_desc = str(node.get("content_desc") or "").strip()
    class_name = str(node.get("class_name") or "").strip()
    label_parts = [part for part in [text, content_desc, resource_id, class_name] if part]
    label = " | ".join(label_parts[:3]) or "unlabeled Android node"
    weak_container_ids = {"android:id/content"}
    if resource_id and resource_id not in weak_container_ids:
        return {"strategy": "id", "value": resource_id, "appium_by": "AppiumBy.ID", "label": label}
    if content_desc:
        return {"strategy": "accessibility_id", "value": content_desc, "appium_by": "AppiumBy.ACCESSIBILITY_ID", "label": label}
    if text:
        selector = f'new UiSelector().text("{_escape_uiautomator_text(text)}")'
        return {"strategy": "android_uiautomator_text", "value": selector, "appium_by": "AppiumBy.ANDROID_UIAUTOMATOR", "label": label}
    if class_name:
        selector = f'new UiSelector().className("{_escape_uiautomator_text(class_name)}")'
        return {"strategy": "android_uiautomator_class", "value": selector, "appium_by": "AppiumBy.ANDROID_UIAUTOMATOR", "label": label}
    return None


def _dump_android_uiautomator_xml(serial: str) -> str:
    dump = _run_adb(["-s", serial, "shell", "uiautomator", "dump", "/sdcard/window_dump.xml"], timeout=15)
    if dump.returncode != 0:
        raise RuntimeError(f"uiautomator dump failed: {dump.stderr}")
    cat = _run_adb(["-s", serial, "shell", "cat", "/sdcard/window_dump.xml"], timeout=10)
    xml = cat.stdout or ""
    read_errors = []
    if cat.returncode != 0:
        read_errors.append(str(cat.stderr or "shell cat failed"))
    if not xml.strip():
        cat_exec = _run_adb(["-s", serial, "exec-out", "cat", "/sdcard/window_dump.xml"], timeout=10, binary=True)
        if cat_exec.returncode == 0 and cat_exec.stdout:
            xml = cat_exec.stdout.decode("utf-8", errors="ignore")
        else:
            err = cat_exec.stderr.decode("utf-8", errors="ignore") if isinstance(cat_exec.stderr, bytes) else str(cat_exec.stderr or "")
            read_errors.append(err or "exec-out cat returned empty")
    if not xml.strip():
        raise RuntimeError(f"uiautomator read returned empty XML: {'; '.join(read_errors)}")
    return xml


def _check_appium_environment(serial: str = "") -> dict[str, Any]:
    import importlib.util

    python_client_ok = importlib.util.find_spec("appium") is not None
    external_python = _find_appium_python()
    external_python_client_ok = bool(external_python)
    appium_cli = shutil.which("appium") or shutil.which("appium.cmd") or ""
    appium_version = ""
    if appium_cli:
        try:
            version_proc = subprocess.run([appium_cli, "--version"], capture_output=True, text=True, timeout=6, shell=False)
            if version_proc.returncode == 0:
                appium_version = (version_proc.stdout or "").strip()
        except Exception:
            appium_version = ""
    server_ok = False
    server_detail = "not running"
    try:
        with request.urlopen("http://127.0.0.1:4723/status", timeout=2) as response:  # noqa: S310 - local Appium status probe
            server_ok = 200 <= response.status < 300
            server_detail = f"HTTP {response.status}"
    except Exception as exc:
        server_detail = str(exc)
    adb_error = ""
    try:
        devices = _parse_adb_devices((_run_adb(["devices", "-l"], timeout=8).stdout or ""))
    except Exception as exc:
        devices = []
        adb_error = str(exc)
    if serial:
        device_ok = any(d["serial"] == serial and d["status"] == "device" for d in devices)
    else:
        device_ok = bool(_first_online_android_serial(devices))
    return {
        "status": "READY" if (python_client_ok or external_python_client_ok) and server_ok and device_ok else "WARN",
        "python_client_ok": python_client_ok,
        "external_python": external_python,
        "external_python_client_ok": external_python_client_ok,
        "appium_cli": appium_cli,
        "appium_version": appium_version,
        "server_ok": server_ok,
        "server_detail": server_detail,
        "device_ok": device_ok,
        "devices": devices,
        "adb_error": adb_error,
    }


def _build_appium_dry_run_script(serial: str, steps: list[dict[str, Any]]) -> str:
    safe_steps = []
    for step in steps:
        if not isinstance(step, dict):
            continue
        locator = step.get("locator") if isinstance(step.get("locator"), dict) else None
        if not locator:
            continue
        safe_steps.append({
            "id": str(step.get("id") or ""),
            "type": str(step.get("type") or ""),
            "note": str(step.get("note") or ""),
            "locator": {
                "strategy": str(locator.get("strategy") or ""),
                "value": str(locator.get("value") or ""),
                "label": str(locator.get("label") or ""),
            },
        })
    steps_json = json.dumps(safe_steps, ensure_ascii=False)
    serial_json = json.dumps(serial)
    return f'''# Appium validate_only dry-run. It reads page_source and validates locators; no click/tap/input is executed.
import json
from appium import webdriver
from appium.options.android import UiAutomator2Options
from appium.webdriver.common.appiumby import AppiumBy

SERIAL = {serial_json}
STEPS = json.loads({json.dumps(steps_json, ensure_ascii=False)})
validate_only = True

def by_for(locator):
    strategy = locator.get("strategy")
    value = locator.get("value")
    if strategy == "id":
        return AppiumBy.ID, value
    if strategy == "accessibility_id":
        return AppiumBy.ACCESSIBILITY_ID, value
    if strategy and strategy.startswith("android_uiautomator"):
        return AppiumBy.ANDROID_UIAUTOMATOR, value
    raise ValueError(f"unsupported locator strategy: {{strategy}}")

options = UiAutomator2Options()
options.platform_name = "Android"
options.automation_name = "UiAutomator2"
options.udid = SERIAL
options.no_reset = True

driver = webdriver.Remote("http://127.0.0.1:4723", options=options)
try:
    source = driver.page_source
    print("page_source length:", len(source or ""))
    for idx, step in enumerate(STEPS, 1):
        by, value = by_for(step["locator"])
        element = driver.find_element(by, value)
        print(f"[PASS] {{idx}} {{step.get('note') or step.get('id')}} -> {{by}}={{value}} displayed={{element.is_displayed()}}")
finally:
    driver.quit()
'''


def _run_appium_dry_run(serial: str, steps: list[dict[str, Any]]) -> dict[str, Any]:
    script = _build_appium_dry_run_script(serial, steps)
    env = _check_appium_environment(serial)
    locators = [step for step in steps if isinstance(step, dict) and isinstance(step.get("locator"), dict)]
    if not locators:
        return {"status": "WARN", "result": "no_locator_steps", "script": script, "stdout": "", "stderr": "No semantic Android locators to validate."}
    python_runner = sys.executable if env.get("python_client_ok") else str(env.get("external_python") or "")
    if not ((env.get("python_client_ok") or env.get("external_python_client_ok")) and env.get("server_ok") and env.get("device_ok") and python_runner):
        return {"status": "WARN", "result": "environment_not_ready", "environment": env, "script": script, "stdout": "", "stderr": "Appium environment is not ready; script generated only."}
    child_env = os.environ.copy()
    child_env["PYTHONIOENCODING"] = "utf-8"
    child_env["PYTHONUTF8"] = "1"
    completed = subprocess.run(
        [python_runner, "-c", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=45,
        shell=False,
        env=child_env,
    )
    return {
        "status": "PASS" if completed.returncode == 0 else "FAIL",
        "result": "validated" if completed.returncode == 0 else "validation_failed",
        "environment": env,
        "script": script,
        "stdout": completed.stdout or "",
        "stderr": completed.stderr or "",
        "returncode": completed.returncode,
    }


def _replay_android_steps(serial: str, steps: list[dict[str, Any]]) -> dict[str, Any]:
    safe_serial = _safe_adb_serial(serial)
    if not safe_serial:
        raise RuntimeError("No Android device selected")
    logs: list[str] = []
    executed = 0
    for idx, step in enumerate(steps, 1):
        if not isinstance(step, dict):
            continue
        step_type = str(step.get("type") or "")
        command: list[str] | None = None
        if step_type == "android_tap":
            try:
                x_raw, y_raw = str(step.get("target") or "0,0").split(",", 1)
            except ValueError:
                logs.append(f"[SKIP] {idx} invalid tap target: {step.get('target')}")
                continue
            command = ["-s", safe_serial, "shell", "input", "tap", str(_safe_int(x_raw, 0)), str(_safe_int(y_raw, 0))]
        elif step_type == "android_swipe":
            parts = str(step.get("target") or "540,1500,540,500").split(",")
            if len(parts) < 4:
                logs.append(f"[SKIP] {idx} invalid swipe target: {step.get('target')}")
                continue
            duration = _safe_int(step.get("val"), 500)
            command = [
                "-s", safe_serial, "shell", "input", "swipe",
                str(_safe_int(parts[0], 540)),
                str(_safe_int(parts[1], 1500)),
                str(_safe_int(parts[2], 540)),
                str(_safe_int(parts[3], 500)),
                str(duration),
            ]
        elif step_type == "android_long_press":
            try:
                x_raw, y_raw = str(step.get("target") or "540,960").split(",", 1)
            except ValueError:
                logs.append(f"[SKIP] {idx} invalid long press target: {step.get('target')}")
                continue
            x = str(_safe_int(x_raw, 540))
            y = str(_safe_int(y_raw, 960))
            duration = str(_safe_int(step.get("val"), 900))
            command = ["-s", safe_serial, "shell", "input", "swipe", x, y, x, y, duration]
        elif step_type == "android_back":
            command = ["-s", safe_serial, "shell", "input", "keyevent", "4"]
        elif step_type == "android_text":
            text = str(step.get("val") or "").replace(" ", "%s")
            command = ["-s", safe_serial, "shell", "input", "text", text]
        else:
            logs.append(f"[SKIP] {idx} unsupported step: {step_type}")
            continue
        completed = _run_adb(command, timeout=10)
        joined = "adb " + " ".join(command)
        if completed.returncode != 0:
            logs.append(f"[FAIL] {idx} {joined} -> {completed.stderr or completed.stdout}")
            return {"status": "FAIL", "serial": safe_serial, "executed": executed, "logs": logs}
        executed += 1
        logs.append(f"[OK] {idx} {joined}")
        time.sleep(0.35)
    return {"status": "PASS", "serial": safe_serial, "executed": executed, "logs": logs}


def _android_ops_dir(workspace: Path | str) -> Path:
    path = Path(workspace).expanduser().resolve() / "android_ops"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _build_android_device_ledger(workspace: Path | str) -> dict[str, Any]:
    adb = _find_adb_executable()
    devices: list[dict[str, Any]] = []
    if adb:
        try:
            parsed = _parse_adb_devices((_run_adb(["devices", "-l"], timeout=8).stdout or ""))
        except Exception:
            parsed = []
        for item in parsed:
            serial = item.get("serial", "")
            status = item.get("status", "")
            devices.append({
                "serial": serial,
                "status": status,
                "model": item.get("model", ""),
                "detail": item.get("detail", ""),
                "online": status == "device",
                "current_flow": "",
                "last_seen": _now_text(),
                "last_failure": "",
                "screenshot_api": f"/api/android/screenshot?serial={serial}" if serial else "",
            })
    ledger = {
        "status": "ok",
        "adb": adb,
        "count": len(devices),
        "online_count": sum(1 for item in devices if item.get("online")),
        "devices": devices,
        "updated_at": _now_text(),
    }
    _write_json_file(_android_ops_dir(workspace) / "device_ledger.json", ledger)
    return ledger


def _write_rpa_result(workspace: Path | str, payload: dict[str, Any]) -> dict[str, Any]:
    result = {
        "id": payload.get("id") or f"result-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}",
        "task_id": str(payload.get("task_id") or payload.get("flow_id") or ""),
        "flow_id": str(payload.get("flow_id") or ""),
        "source": str(payload.get("source") or "android-recorder"),
        "status": str(payload.get("status") or "success"),
        "message": str(payload.get("message") or ""),
        "serial": str(payload.get("serial") or ""),
        "data_row_id": str(payload.get("data_row_id") or ""),
        "screenshot_path": str(payload.get("screenshot_path") or ""),
        "created_at": _now_text(),
    }
    out_dir = _android_ops_dir(workspace) / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = out_dir / "rpa_results.jsonl"
    with jsonl_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(result, ensure_ascii=False) + "\n")
    csv_path = out_dir / "rpa_results.csv"
    import csv
    exists = csv_path.exists()
    with csv_path.open("a", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(result.keys()))
        if not exists:
            writer.writeheader()
        writer.writerow(result)
    return {"status": "ok", "result": result, "jsonl_path": str(jsonl_path), "csv_path": str(csv_path)}


def _archive_failure_pack(workspace: Path | str, payload: dict[str, Any]) -> dict[str, Any]:
    pack_id = payload.get("id") or f"failure-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    safe_id = "".join(ch for ch in str(pack_id) if ch.isalnum() or ch in {"-", "_"}) or uuid.uuid4().hex
    pack_dir = _android_ops_dir(workspace) / "failure_packs" / safe_id
    pack_dir.mkdir(parents=True, exist_ok=True)
    serial = str(payload.get("serial") or "")
    summary = {
        "id": safe_id,
        "serial": serial,
        "flow_id": str(payload.get("flow_id") or ""),
        "task_id": str(payload.get("task_id") or ""),
        "reason": str(payload.get("reason") or "manual archive"),
        "created_at": _now_text(),
        "steps_count": len(payload.get("steps") if isinstance(payload.get("steps"), list) else []),
    }
    _write_json_file(pack_dir / "summary.json", summary)
    _write_json_file(pack_dir / "steps.json", {"steps": payload.get("steps") if isinstance(payload.get("steps"), list) else []})
    (pack_dir / "log.txt").write_text(str(payload.get("log") or ""), encoding="utf-8")
    if serial:
        try:
            shot = _run_adb(["-s", _safe_adb_serial(serial), "exec-out", "screencap", "-p"], timeout=15, binary=True)
            if shot.returncode == 0 and shot.stdout:
                (pack_dir / "screenshot.png").write_bytes(shot.stdout)
        except Exception:
            pass
        try:
            xml = _dump_android_uiautomator_xml(_safe_adb_serial(serial))
            (pack_dir / "window_dump.xml").write_text(xml, encoding="utf-8")
        except Exception:
            pass
    return {"status": "ok", "pack_id": safe_id, "pack_dir": str(pack_dir), "summary": summary}


def _ops_dir(workspace: Path | str) -> Path:
    return Path(workspace).expanduser().resolve() / "ops_state"


def _ops_state_path(workspace: Path | str) -> Path:
    return _ops_dir(workspace) / "state.json"


def _ops_logs_dir(workspace: Path | str) -> Path:
    return _ops_dir(workspace) / "logs"


def _ops_remote_checks_dir(workspace: Path | str) -> Path:
    return _ops_dir(workspace) / "remote_checks"


def _safe_state_id(value: Any) -> str:
    text = unquote(str(value or "")).strip()
    safe = "".join(char if char.isalnum() or char in {"-", "_"} else "-" for char in text)
    return safe[:120] or hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]


def _ops_remote_check_path(workspace: Path | str, flow_id: Any) -> Path:
    return _ops_remote_checks_dir(workspace) / f"{_safe_state_id(flow_id)}.json"


def _trusted_log_roots(workspace: Path | str) -> list[Path]:
    workspace_path = Path(workspace).expanduser().resolve()
    return [
        _ops_logs_dir(workspace_path).resolve(),
        (workspace_path / "logs").resolve(),
        (workspace_path / "outputs" / "logs").resolve(),
    ]


def _path_is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _resolve_trusted_log_path(workspace: Path | str, value: str) -> tuple[Path | None, str]:
    raw = str(value or "").strip()
    if not raw:
        return None, "not configured"
    if raw.startswith("\\\\"):
        return None, "UNC log paths are not trusted in this local-only console"
    workspace_path = Path(workspace).expanduser().resolve()
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = workspace_path / path
    path = path.resolve()
    roots = _trusted_log_roots(workspace_path)
    if not any(_path_is_within(path, root) for root in roots):
        allowed = "; ".join(str(root) for root in roots)
        return None, f"log path outside trusted roots; allowed: {allowed}"
    return path, str(path)


_SECRET_REDACTIONS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?i)(authorization\s*[:=]\s*bearer\s+)[A-Za-z0-9._~+/=-]+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)((?:token|access_token|refresh_token|secret|app_secret|password|passwd|pwd|cookie)\s*[:=]\s*)[^\s;&]+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)(cookie\s*:\s*)[^\r\n]+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)([?&](?:token|access_token|refresh_token|signature|sign|secret|password|cookie)=)[^&\s]+"), r"\1[REDACTED]"),
]


def _redact_sensitive_text(value: Any) -> str:
    text = str(value or "")
    for pattern, replacement in _SECRET_REDACTIONS:
        text = pattern.sub(replacement, text)
    return text


def _default_ops_state() -> dict[str, Any]:
    return {
        "settings": {
            "retry_limit": 0,
            "feishu_webhook_url": "",
            "feishu_app_id": "",
            "feishu_app_secret": "",
            "feishu_base_app_token": "",
        },
        "flows": [],
        "tickets": [],
        "runs": [],
        "queue": [],
        "versions": [],
        "version_restores": [],
        "accounts": [],
    }


def _read_json_file(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    if not path.exists():
        return default
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default
    return data if isinstance(data, dict) else default


def _write_json_file(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(dumps_json(payload), encoding="utf-8")
    tmp_path.replace(path)


def _normalize_ops_state(payload: dict[str, Any]) -> dict[str, Any]:
    base = _default_ops_state()
    if isinstance(payload.get("settings"), dict):
        base["settings"].update(payload["settings"])
    for key in ("flows", "tickets", "runs", "queue", "versions", "version_restores", "accounts"):
        value = payload.get(key)
        if isinstance(value, list):
            base[key] = value
    return base


def _strip_client_remote_readiness(state: dict[str, Any]) -> dict[str, Any]:
    for flow in state.get("flows", []):
        if isinstance(flow, dict):
            flow.pop("remote_ready", None)
            flow.pop("remote_checked_at", None)
            flow.pop("remote_check_hash", None)
            flow.pop("remote_check_nonce", None)
    return state


def _read_remote_check(workspace: Path | str, flow: dict[str, Any]) -> dict[str, Any] | None:
    flow_id = flow.get("id") or flow.get("name")
    if not flow_id:
        return None
    record = _read_json_file(_ops_remote_check_path(workspace, flow_id), {})
    if not record:
        return None
    expected_hash = _flow_remote_check_hash(flow)
    if record.get("config_hash") != expected_hash:
        return None
    return record


def _attach_private_remote_readiness(workspace: Path | str, state: dict[str, Any]) -> dict[str, Any]:
    for flow in state.get("flows", []):
        if not isinstance(flow, dict) or not str(flow.get("remote_host") or "").strip():
            continue
        record = _read_remote_check(workspace, flow)
        flow["remote_ready"] = bool(record and record.get("ready"))
        flow["remote_checked_at"] = str((record or {}).get("checked_at") or "")
        flow["remote_check_hash"] = str((record or {}).get("config_hash") or "")
    return state


def _write_remote_check(workspace: Path | str, flow: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    flow_id = flow.get("id") or flow.get("name")
    if not flow_id:
        raise ValueError("Remote check requires a saved flow id")
    record = {
        "flow_id": str(flow_id),
        "config_hash": _flow_remote_check_hash(flow),
        "checked_at": _now_text(),
        "checks": result.get("checks") if isinstance(result.get("checks"), list) else [],
        "ready": bool(result.get("ready") or result.get("remote_ready")),
        "server_nonce": uuid.uuid4().hex,
    }
    _write_json_file(_ops_remote_check_path(workspace, flow_id), record)
    return record


def load_ops_state(workspace: Path | str) -> dict[str, Any]:
    state = _normalize_ops_state(_read_json_file(_ops_state_path(workspace), _default_ops_state()))
    return _attach_private_remote_readiness(workspace, state)


def save_ops_state(workspace: Path | str, payload: dict[str, Any]) -> dict[str, Any]:
    state = _strip_client_remote_readiness(_normalize_ops_state(payload))
    _write_json_file(_ops_state_path(workspace), state)
    return _attach_private_remote_readiness(workspace, state)


def save_web_recording_flow(workspace: Path | str, payload: dict[str, Any]) -> dict[str, Any]:
    """Persist a recorder draft as an operational Web RPA flow with its SOP contract."""
    workspace_path = Path(workspace).expanduser().resolve()
    steps = payload.get("steps") if isinstance(payload.get("steps"), list) else []
    normalized_steps = [normalize_console_step(step) for step in steps if isinstance(step, dict)]
    flow_id = str(payload.get("flow_id") or f"web-flow-{uuid.uuid4().hex[:10]}").strip()
    safe_flow_id = "".join(char if char.isalnum() or char in {"-", "_"} else "-" for char in flow_id)[:80] or f"web-flow-{uuid.uuid4().hex[:10]}"
    target_url = str(payload.get("target_url") or "").strip()
    account_id = str(payload.get("account_id") or "").strip()
    data_binding = payload.get("data_binding") if isinstance(payload.get("data_binding"), dict) else {}
    result_table = payload.get("result_table") if isinstance(payload.get("result_table"), list) else []
    row = payload.get("row") if isinstance(payload.get("row"), dict) else {}
    if not row and result_table and isinstance(result_table[0], dict):
        row = result_table[0]
    plan = payload.get("sop_plan") if isinstance(payload.get("sop_plan"), dict) else SopPlanner().build_plan(
        flow_id=safe_flow_id,
        target_url=target_url,
        steps=normalized_steps,
        account_id=account_id,
    )
    state = load_ops_state(workspace_path)
    now = _now_text()
    flow = {
        "id": safe_flow_id,
        "name": str(payload.get("name") or "网页录制流程").strip() or "网页录制流程",
        "system": str(payload.get("system") or "网页 RPA").strip() or "网页 RPA",
        "type": "WEB",
        "owner": str(payload.get("owner") or "本机用户").strip() or "本机用户",
        "freq": str(payload.get("freq") or "手动").strip() or "手动",
        "status": "待试跑" if normalized_steps else "草稿",
        "execution_kind": "web_recording",
        "command": "platform://web-recording-replay",
        "cwd": str(workspace_path),
        "evidence_root": str(workspace_path / "reports" / "ops_web_rpa"),
        "target_url": target_url,
        "account_id": account_id,
        "data_binding": data_binding,
        "result_table": result_table,
        "row": row,
        "steps": normalized_steps,
        "sop_plan": plan,
        "current_step_index": 0,
        "current_step_name": (plan.get("steps") or [{}])[0].get("name", "") if normalized_steps else "",
        "failures": 0,
        "autofix": True,
        "feishu": False,
        "created_at": now,
        "updated_at": now,
        "time": now,
        "manual_intervention": None,
    }
    try:
        index, previous = _find_flow(state, safe_flow_id)
        flow["created_at"] = previous.get("created_at") or now
        flow["failures"] = _safe_int(previous.get("failures"), 0)
        state["flows"][index] = flow
    except ValueError:
        state["flows"].insert(0, flow)
    save_ops_state(workspace_path, state)
    return flow


def _find_flow(state: dict[str, Any], flow_id: str) -> tuple[int, dict[str, Any]]:
    flow_id = unquote(str(flow_id or ""))
    for idx, flow in enumerate(state["flows"]):
        if str(flow.get("id") or flow.get("name")) == flow_id:
            return idx, flow
    raise ValueError(f"Flow not found: {flow_id}")


def _flow_is_disabled(flow: dict[str, Any]) -> bool:
    return str(flow.get("status") or "").strip() == "已停用"


def _ensure_flow_can_execute(flow: dict[str, Any]) -> None:
    if _flow_is_disabled(flow):
        raise ValueError("Flow is disabled; enable it before running or enqueueing")
    if str(flow.get("remote_host") or "").strip():
        if not bool(flow.get("remote_ready")):
            raise ValueError("Remote flow is not ready; run and save a successful entry check before running or enqueueing")
        expected_hash = _flow_remote_check_hash(flow)
        saved_hash = str(flow.get("remote_check_hash") or "").strip()
        if not saved_hash or saved_hash != expected_hash:
            raise ValueError("Remote flow readiness is stale; re-run entry check after changing host, cwd, or command")


def _flow_uses_raw_command(flow: dict[str, Any]) -> bool:
    if flow.get("execution_kind") == "web_recording":
        return False
    return bool(flow.get("command") or flow.get("remote_host"))


def _flow_remote_check_hash(flow: dict[str, Any]) -> str:
    payload = {
        "remote_host": str(flow.get("remote_host") or "").strip(),
        "remote_mode": str(flow.get("remote_mode") or "").strip(),
        "cwd": str(flow.get("cwd") or "").strip(),
        "command": flow.get("command") if isinstance(flow.get("command"), list) else str(flow.get("command") or "").strip(),
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _extract_row_variable_fields(steps: list[dict[str, Any]]) -> list[str]:
    fields: set[str] = set()
    for step in steps:
        if not isinstance(step, dict):
            continue
        for key in ("target", "value", "val", "note", "dataField"):
            value = step.get(key)
            if isinstance(value, dict):
                value = json.dumps(value, ensure_ascii=False)
            for match in re.findall(r"\{\{\s*row\.([^}\s]+)\s*\}\}", str(value or "")):
                fields.add(match.strip())
    return sorted(fields)


_RECORDED_FLOW_ACTIONS = {
    "open",
    "navigate",
    "goto",
    "click",
    "input",
    "fill",
    "type",
    "select",
    "upload_file",
    "wait",
    "press",
    "scroll",
    "hover",
    "check",
    "uncheck",
    "android_click",
    "android_input",
    "android_swipe",
    "android_long_press",
    "android_back",
}


def _ensure_recorded_flow_row_ready(flow: dict[str, Any]) -> dict[str, Any]:
    row = flow.get("row") if isinstance(flow.get("row"), dict) else {}
    steps = flow.get("steps") if isinstance(flow.get("steps"), list) else []
    if not steps:
        raise ValueError("Recorded flow has no executable steps")
    executable_steps: list[dict[str, Any]] = []
    unknown_actions: list[str] = []
    for step in steps:
        if not isinstance(step, dict) or step.get("disabled") is True:
            continue
        action = str(step.get("type") or step.get("action") or "").strip()
        if not action:
            continue
        if action not in _RECORDED_FLOW_ACTIONS:
            unknown_actions.append(action)
            continue
        executable_steps.append(step)
    if unknown_actions:
        raise ValueError("Recorded flow contains unsupported actions: " + ", ".join(sorted(set(unknown_actions))))
    if not executable_steps:
        raise ValueError("Recorded flow has no executable steps")
    required = _extract_row_variable_fields(steps)
    missing = [field for field in required if row.get(field) in {None, ""}]
    if missing:
        raise ValueError("Recorded flow is missing test data row fields: " + ", ".join(missing))
    return row


def _invalidate_remote_ready_on_config_change(previous: dict[str, Any], next_state: dict[str, Any]) -> None:
    previous_by_id = {
        str(flow.get("id") or flow.get("name") or ""): flow
        for flow in previous.get("flows", [])
        if isinstance(flow, dict)
    }
    for flow in next_state.get("flows", []):
        if not isinstance(flow, dict) or not str(flow.get("remote_host") or "").strip():
            continue
        current_hash = _flow_remote_check_hash(flow)
        previous_flow = previous_by_id.get(str(flow.get("id") or flow.get("name") or ""))
        previous_hash = str((previous_flow or {}).get("remote_check_hash") or "").strip()
        if previous_flow and previous_hash and previous_hash != current_hash:
            flow["remote_ready"] = False
            flow["remote_checked_at"] = ""
            flow["remote_check_hash"] = ""
            flow["current_step_name"] = "远端配置已变更，需重新检测"


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


def _parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(str(value), fmt)
        except ValueError:
            continue
    return None


def _time_text(value: datetime) -> str:
    return value.strftime("%Y-%m-%d %H:%M:%S")


def _next_schedule_time(schedule: dict[str, Any], current: datetime) -> datetime:
    minutes = _safe_int(schedule.get("interval_minutes"), 0)
    if minutes:
        return current + timedelta(minutes=minutes)
    freq = str(schedule.get("freq") or schedule.get("frequency") or "").lower()
    if freq in {"hourly", "每小时"}:
        return current + timedelta(hours=1)
    if freq in {"weekly", "每周"}:
        return current + timedelta(days=7)
    return current + timedelta(days=1)


def _run_command(command: Any, cwd: Path, timeout: int) -> subprocess.CompletedProcess[str]:
    if isinstance(command, list):
        return subprocess.run(command, cwd=str(cwd), timeout=timeout, text=True, capture_output=True, shell=False)
    if isinstance(command, str) and command.strip():
        return subprocess.run(command, cwd=str(cwd), timeout=timeout, text=True, capture_output=True, shell=True)
    raise ValueError("未配置运行命令")



def _ps_single_quote(value: Any) -> str:
    return "'" + str(value or "").replace("'", "''") + "'"


def _run_remote_command(flow: dict[str, Any], timeout: int) -> subprocess.CompletedProcess[str]:
    host = str(flow.get("remote_host") or "").strip()
    command = flow.get("command")
    if not host:
        raise ValueError("remote_host missing")
    if not isinstance(command, str) or not command.strip():
        raise ValueError("remote command missing")
    cwd = str(flow.get("cwd") or "").strip()
    script = (
        "$ErrorActionPreference = 'Stop';"
        f"$remoteHost = {_ps_single_quote(host)};"
        f"$remoteCwd = {_ps_single_quote(cwd)};"
        f"$remoteCommand = {_ps_single_quote(command)};"
        "Invoke-Command -ComputerName $remoteHost -ScriptBlock {"
        " param($cwd, $cmd)"
        " if ($cwd) { Set-Location -LiteralPath $cwd }"
        " cmd.exe /c $cmd"
        "} -ArgumentList $remoteCwd, $remoteCommand"
    )
    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    return subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
        timeout=timeout,
        text=True,
        capture_output=True,
        shell=False,
    )

def _tail_text_file(path: Path, max_lines: int = 80) -> str:
    if not path.exists() or not path.is_file():
        return ""
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return _redact_sensitive_text("\n".join(lines[-max(1, max_lines):]))


def check_ops_remote_target(workspace: Path | str, payload: dict[str, Any]) -> dict[str, Any]:
    workspace_path = Path(workspace).expanduser().resolve()
    flow = payload.get("flow") if isinstance(payload.get("flow"), dict) else payload
    remote_host = str(flow.get("remote_host") or "").strip()
    remote_mode = str(flow.get("remote_mode") or ("powershell_remoting" if remote_host else "local")).strip() or "local"
    command = flow.get("command")
    command_ready = isinstance(command, str) and bool(command.strip()) or isinstance(command, list) and bool(command)
    cwd_value = str(flow.get("cwd") or ".").strip() or "."
    cwd = Path(cwd_value).expanduser()
    if not cwd.is_absolute():
        cwd = workspace_path / cwd
    log_path_value = str(flow.get("external_log_path") or flow.get("log_path") or "").strip()
    log_path, log_path_detail = _resolve_trusted_log_path(workspace_path, log_path_value)

    checks: list[dict[str, Any]] = [
        {"name": "command", "ok": command_ready, "detail": "configured" if command_ready else "missing"},
    ]
    if remote_host:
        checks.append({"name": "remote_host", "ok": True, "detail": remote_host})
        ps_script = (
            "$ErrorActionPreference='SilentlyContinue';"
            f"$hostName={_ps_single_quote(remote_host)};"
            f"$remoteCwd={_ps_single_quote(cwd_value)};"
            "$ping=Test-Connection -ComputerName $hostName -Count 1 -Quiet;"
            "$wsman=$false;"
            "$cwdOk=$false;"
            "try { Test-WSMan -ComputerName $hostName | Out-Null; $wsman=$true } catch { $wsman=$false };"
            "try { if ($wsman -and $remoteCwd) {"
            " $cwdOk = Invoke-Command -ComputerName $hostName -ScriptBlock { param($cwd) Test-Path -LiteralPath $cwd -PathType Container } -ArgumentList $remoteCwd"
            "} } catch { $cwdOk=$false };"
            "[pscustomobject]@{ping=$ping; wsman=$wsman; cwd=$cwdOk} | ConvertTo-Json -Compress"
        )
        try:
            encoded = base64.b64encode(ps_script.encode("utf-16le")).decode("ascii")
            completed = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
                timeout=8,
                text=True,
                capture_output=True,
                shell=False,
            )
            parsed: dict[str, Any] = {}
            if completed.stdout.strip():
                try:
                    parsed = json.loads(completed.stdout.strip())
                except json.JSONDecodeError:
                    parsed = {}
            checks.append({"name": "ping", "ok": bool(parsed.get("ping")), "detail": completed.stderr.strip() or completed.stdout.strip()})
            checks.append({"name": "powershell_remoting", "ok": bool(parsed.get("wsman")), "detail": remote_mode})
            checks.append({"name": "remote_cwd", "ok": bool(parsed.get("cwd")), "detail": cwd_value})
        except Exception as exc:
            checks.append({"name": "remote_probe", "ok": False, "detail": str(exc)})
    else:
        checks.append({"name": "cwd", "ok": cwd.exists(), "detail": str(cwd)})

    log_tail = ""
    if log_path:
        log_exists = log_path.exists()
        log_tail = _tail_text_file(log_path, max_lines=40) if log_exists else ""
        checks.append({"name": "external_log_path", "ok": log_exists, "detail": str(log_path)})
    else:
        checks.append({"name": "external_log_path", "ok": False, "detail": log_path_detail})

    required_names = {"command", "remote_host", "ping", "powershell_remoting", "remote_cwd"} if remote_host else {"command", "cwd"}
    required = [item for item in checks if item["name"] in required_names]
    ready = bool(required) and all(bool(item.get("ok")) for item in required)
    return {
        "status": "ok",
        "ready": ready,
        "remote_ready": ready if remote_host else False,
        "remote_checked_at": _now_text() if remote_host else "",
        "remote_check_hash": _flow_remote_check_hash(flow) if remote_host else "",
        "remote": bool(remote_host),
        "remote_host": remote_host,
        "remote_mode": remote_mode,
        "checks": checks,
        "log_tail": log_tail,
    }

def _send_feishu_webhook(webhook_url: str, text: str) -> dict[str, Any]:
    if not webhook_url:
        return {"sent": False, "reason": "webhook_url_empty"}
    payload = json.dumps({"msg_type": "text", "content": {"text": text}}, ensure_ascii=False).encode("utf-8")
    req = request.Request(webhook_url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    with request.urlopen(req, timeout=8) as response:  # noqa: S310 - user configured local/private webhook target
        return {"sent": True, "status_code": response.status}


def notify_ticket_via_feishu(workspace: Path | str, ticket: dict[str, Any]) -> dict[str, Any]:
    """Send a real ticket status notification through the configured webhook."""
    state = load_ops_state(workspace)
    webhook_url = str(state.get("settings", {}).get("feishu_webhook_url") or "").strip()
    if not webhook_url:
        raise ValueError("Feishu webhook is not configured; no notification was sent")
    name = str(ticket.get("name") or "未命名工单").strip()
    applicant = str(ticket.get("applicant") or "申请人").strip()
    status = str(ticket.get("status") or "待评估").strip()
    result = _send_feishu_webhook(webhook_url, f"RPA 工单状态\n工单：{name}\n申请人：{applicant}\n状态：{status}")
    if not result.get("sent"):
        raise ValueError(str(result.get("reason") or "Feishu webhook did not confirm delivery"))
    return result


def _feishu_long_connection_status(payload: dict[str, Any]) -> dict[str, Any]:
    app_id = str(payload.get("app_id") or payload.get("appId") or "").strip()
    app_secret = str(payload.get("app_secret") or payload.get("appSecret") or "").strip()
    sdk_available = importlib.util.find_spec("lark_oapi") is not None
    return {
        "mode": "long_connection",
        "sdk_available": sdk_available,
        "credential_ready": bool(app_id and app_secret),
        "ready": bool(sdk_available and app_id and app_secret),
    }


def test_feishu_bitable_connection(payload: dict[str, Any]) -> dict[str, Any]:
    app_token = str(payload.get("app_token") or payload.get("defaultBaseToken") or payload.get("base_app_token") or "").strip()
    config = DataSourceConfig.from_dict(
        {
            "source_type": "feishu",
            "app_token": app_token,
            "table_id": str(payload.get("table_id") or payload.get("tableId") or "").strip(),
            "view_id": str(payload.get("view_id") or payload.get("viewId") or "").strip(),
            "app_id": str(payload.get("app_id") or payload.get("appId") or "").strip(),
            "app_secret": str(payload.get("app_secret") or payload.get("appSecret") or "").strip(),
        }
    )
    adapter = create_data_source_adapter(config)
    result = adapter.test_connection()
    result["long_connection"] = _feishu_long_connection_status(payload)
    return result


def run_ops_flow(workspace: Path | str, flow_id: str) -> dict[str, Any]:
    workspace_path = Path(workspace).expanduser().resolve()
    state = load_ops_state(workspace_path)
    flow_idx, flow = _find_flow(state, flow_id)
    _ensure_flow_can_execute(flow)

    retry_limit = _safe_int(flow.get("retry"), _safe_int(state["settings"].get("retry_limit"), 0))
    timeout = max(1, _safe_int(flow.get("timeout"), 120))
    is_remote_flow = bool(str(flow.get("remote_host") or "").strip())
    cwd_value = flow.get("cwd") or str(workspace_path)
    cwd = Path(cwd_value).expanduser()
    if not cwd.is_absolute():
        cwd = workspace_path / cwd
    cwd = cwd.resolve()
    if not is_remote_flow:
        cwd.mkdir(parents=True, exist_ok=True)
    if flow.get("execution_kind") == "web_recording":
        _ensure_recorded_flow_row_ready(flow)

    run_id = f"run-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}"
    log_path = _ops_logs_dir(workspace_path) / f"{run_id}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)

    status = "failed"
    return_code: int | None = None
    attempts = 0
    log_parts = [
        f"[{_now_text()}] RPA 运维试跑开始",
        f"flow_id={flow_id}",
        f"name={flow.get('name', '')}",
        f"cwd={cwd}",
        f"retry_limit={retry_limit}",
        f"account_id={flow.get('account_id', '')}",
        f"env_profile={flow.get('env_profile', '')}",
    ]

    for attempt in range(retry_limit + 1):
        attempts = attempt + 1
        log_parts.append("")
        log_parts.append(f"[{_now_text()}] attempt={attempts}")
        try:
            if flow.get("execution_kind") == "web_recording":
                account_manager = AccountManager(workspace_path)
                account = account_manager.select_account(str(flow.get("account_id") or ""))
                storage_state_path = account_manager.session_paths(str(account.get("account_id") or ""))["storage_state_path"] if account else None
                recorded_row = flow.get("row") if isinstance(flow.get("row"), dict) else {}
                run_result = PlaywrightTemplateRunner().run_real_row(
                    "recorded_flow",
                    recorded_row,
                    steps_override=flow.get("steps") if isinstance(flow.get("steps"), list) else [],
                    evidence_root=workspace_path / "reports" / "ops_web_rpa",
                    base_url=str(flow.get("target_url") or ""),
                    headless=bool(flow.get("headless", True)),
                    allow_business_mutation=bool(flow.get("allow_business_mutation")),
                    allow_final_submit=bool(flow.get("allow_final_submit")),
                    storage_state_path=storage_state_path,
                )
                risk_types = (run_result.get("runtime_risk") or {}).get("types", [])
                timeline = run_result.get("timeline") if isinstance(run_result.get("timeline"), list) else []
                completed_steps = sum(1 for item in timeline if isinstance(item, dict) and item.get("status") == "ok")
                flow["current_step_index"] = min(completed_steps, len(flow.get("steps") or []))
                contract_steps = (flow.get("sop_plan") or {}).get("steps") if isinstance(flow.get("sop_plan"), dict) else []
                flow["current_step_name"] = str(contract_steps[flow["current_step_index"]].get("name") or "") if flow["current_step_index"] < len(contract_steps) else "completed"
                log_parts.append(f"[web_runner] status={run_result.get('status')} evidence={run_result.get('evidence_dir', '')}")
                if any(item in {"login_required", "challenge_or_captcha", "popup_overlay"} for item in risk_types):
                    status = "waiting_manual_intervention"
                    flow["status"] = "等待人工处理"
                    flow["manual_intervention"] = {
                        "types": risk_types,
                        "reason": run_result.get("reason") or "manual action required",
                        "resume_from_step_index": flow["current_step_index"],
                        "updated_at": _now_text(),
                    }
                    break
                if run_result.get("ok"):
                    status = "success"
                    flow["manual_intervention"] = None
                    break
                log_parts.append(f"[web_runner_error] {run_result.get('reason') or 'unknown error'}")
            else:
                if str(flow.get("remote_host") or "").strip():
                    log_parts.append(f"[remote] host={flow.get('remote_host')} mode={flow.get('remote_mode') or 'powershell_remoting'}")
                    completed = _run_remote_command(flow, timeout)
                else:
                    completed = _run_command(flow.get("command"), cwd, timeout)
                return_code = completed.returncode
                if completed.stdout:
                    log_parts.append("[stdout]")
                    log_parts.append(_redact_sensitive_text(completed.stdout.rstrip()))
                if completed.stderr:
                    log_parts.append("[stderr]")
                    log_parts.append(_redact_sensitive_text(completed.stderr.rstrip()))
                if completed.returncode == 0:
                    status = "success"
                    break
                log_parts.append(f"[exit_code] {completed.returncode}")
        except subprocess.TimeoutExpired as exc:
            return_code = None
            log_parts.append(f"[timeout] command exceeded {timeout}s")
            if exc.stdout:
                log_parts.append(_redact_sensitive_text(str(exc.stdout).rstrip()))
            if exc.stderr:
                log_parts.append(_redact_sensitive_text(str(exc.stderr).rstrip()))
        except Exception as exc:  # pragma: no cover - recorded as runtime failure
            return_code = None
            log_parts.append(f"[error] {_redact_sensitive_text(exc)}")

    flow["time"] = _now_text()
    flow["latest_run_id"] = run_id
    flow["latest_log_path"] = str(log_path)
    if status == "waiting_manual_intervention":
        pass
    elif status == "success":
        flow["status"] = "正常" if flow.get("status") != "已修复" else "已修复"
    else:
        flow["status"] = "失败"
        flow["failures"] = _safe_int(flow.get("failures"), 0) + 1
        if flow.get("feishu"):
            try:
                notice = _send_feishu_webhook(
                    str(state["settings"].get("feishu_webhook_url") or ""),
                    f"RPA 流程失败：{flow.get('name', flow_id)}，运行记录：{run_id}",
                )
                log_parts.append(f"[feishu] {notice}")
            except Exception as exc:  # pragma: no cover - best effort notification
                log_parts.append(f"[feishu_error] {exc}")

    run_record = {
        "run_id": run_id,
        "flow_id": flow_id,
        "flow_name": flow.get("name", ""),
        "status": status,
        "attempts": attempts,
        "return_code": return_code,
        "started_at": log_parts[0].strip("[]").replace("] RPA 运维试跑开始", ""),
        "finished_at": _now_text(),
        "log_path": str(log_path),
    }
    log_parts.append("")
    log_parts.append(f"[{_now_text()}] final_status={status}")
    log_path.write_text("\n".join(log_parts) + "\n", encoding="utf-8")

    state["flows"][flow_idx] = flow
    state["runs"].append(run_record)
    state["runs"] = state["runs"][-200:]
    save_ops_state(workspace_path, state)
    return {"status": "ok", "flow": flow, "run": run_record}


def create_flow_version(workspace: Path | str, flow_id: str, *, note: str = "") -> dict[str, Any]:
    state = load_ops_state(workspace)
    _, flow = _find_flow(state, flow_id)
    version = {
        "version_id": f"ver-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}",
        "flow_id": flow_id,
        "flow_name": flow.get("name", ""),
        "created_at": _now_text(),
        "note": note,
        "flow": json.loads(json.dumps(flow, ensure_ascii=False)),
    }
    state["versions"].append(version)
    state["versions"] = state["versions"][-500:]
    save_ops_state(workspace, state)
    return version


def enqueue_ops_flow(
    workspace: Path | str,
    flow_id: str,
    *,
    trigger: str = "manual",
    priority: str = "normal",
) -> dict[str, Any]:
    state = load_ops_state(workspace)
    _, flow = _find_flow(state, flow_id)
    _ensure_flow_can_execute(flow)
    task = {
        "task_id": f"task-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}",
        "flow_id": flow_id,
        "flow_name": flow.get("name", ""),
        "trigger": trigger,
        "priority": priority,
        "status": "queued",
        "created_at": _now_text(),
        "started_at": "",
        "finished_at": "",
        "run_id": "",
        "error": "",
    }
    state["queue"].append(task)
    state["queue"] = state["queue"][-500:]
    save_ops_state(workspace, state)
    return task


def process_ops_queue(workspace: Path | str, *, limit: int = 1) -> dict[str, Any]:
    processed: list[dict[str, Any]] = []
    max_items = max(1, _safe_int(limit, 1))
    while len(processed) < max_items:
        state = load_ops_state(workspace)
        task_idx = next((idx for idx, item in enumerate(state["queue"]) if item.get("status") == "queued"), None)
        if task_idx is None:
            break
        task = state["queue"][task_idx]
        try:
            _, queued_flow = _find_flow(state, str(task.get("flow_id") or ""))
            if _flow_is_disabled(queued_flow):
                task["status"] = "skipped_disabled"
                task["finished_at"] = _now_text()
                task["error"] = "Flow is disabled; skipped by queue processor"
                state["queue"][task_idx] = task
                save_ops_state(workspace, state)
                processed.append(task)
                continue
        except ValueError as exc:
            task["status"] = "failed"
            task["finished_at"] = _now_text()
            task["error"] = str(exc)
            state["queue"][task_idx] = task
            save_ops_state(workspace, state)
            processed.append(task)
            continue
        task["status"] = "running"
        task["started_at"] = _now_text()
        state["queue"][task_idx] = task
        save_ops_state(workspace, state)
        try:
            result = run_ops_flow(workspace, str(task["flow_id"]))
            updated_state = load_ops_state(workspace)
            for idx, item in enumerate(updated_state["queue"]):
                if item.get("task_id") == task["task_id"]:
                    item["status"] = result["run"]["status"]
                    item["finished_at"] = _now_text()
                    item["run_id"] = result["run"]["run_id"]
                    updated_state["queue"][idx] = item
                    task = item
                    break
            save_ops_state(workspace, updated_state)
        except Exception as exc:  # pragma: no cover - queue boundary records failure
            updated_state = load_ops_state(workspace)
            for idx, item in enumerate(updated_state["queue"]):
                if item.get("task_id") == task["task_id"]:
                    item["status"] = "failed"
                    item["finished_at"] = _now_text()
                    item["error"] = str(exc)
                    updated_state["queue"][idx] = item
                    task = item
                    break
            save_ops_state(workspace, updated_state)
        processed.append(task)
    return {"status": "ok", "processed": len(processed), "tasks": processed}


def _update_queue_task(workspace: Path | str, task_id: str, updates: dict[str, Any]) -> dict[str, Any]:
    state = load_ops_state(workspace)
    for idx, task in enumerate(state["queue"]):
        if task.get("task_id") == task_id:
            task.update(updates)
            state["queue"][idx] = task
            save_ops_state(workspace, state)
            return task
    raise ValueError(f"Task not found: {task_id}")


def pause_queue_task(workspace: Path | str, task_id: str) -> dict[str, Any]:
    return _update_queue_task(workspace, task_id, {"status": "paused", "paused_at": _now_text()})


def resume_queue_task(workspace: Path | str, task_id: str) -> dict[str, Any]:
    return _update_queue_task(workspace, task_id, {"status": "queued", "resumed_at": _now_text()})


def cancel_queue_task(workspace: Path | str, task_id: str, *, reason: str = "") -> dict[str, Any]:
    return _update_queue_task(
        workspace,
        task_id,
        {"status": "canceled", "finished_at": _now_text(), "error": reason or "canceled by user"},
    )


def restore_flow_version(workspace: Path | str, version_id: str) -> dict[str, Any]:
    state = load_ops_state(workspace)
    version = next((item for item in state["versions"] if item.get("version_id") == version_id), None)
    if not version:
        raise ValueError(f"Version not found: {version_id}")
    restored_flow = json.loads(json.dumps(version.get("flow", {}), ensure_ascii=False))
    flow_id = str(version.get("flow_id") or restored_flow.get("id") or "")
    if not flow_id:
        raise ValueError("Version has no flow id")
    try:
        flow_idx, _ = _find_flow(state, flow_id)
        state["flows"][flow_idx] = restored_flow
    except ValueError:
        state["flows"].append(restored_flow)
    restore_record = {
        "version_id": version_id,
        "flow_id": flow_id,
        "restored_at": _now_text(),
    }
    state.setdefault("version_restores", []).append(restore_record)
    save_ops_state(workspace, state)
    return {"status": "ok", "flow": restored_flow, "restore": restore_record}


def _worker_loop(worker_id: str, workspace: str, interval_seconds: float, limit_per_tick: int) -> None:
    worker = _OPS_WORKERS[worker_id]
    stop_event: threading.Event = worker["stop_event"]
    while not stop_event.is_set():
        try:
            schedule_due_flows(workspace)
            result = process_ops_queue(workspace, limit=limit_per_tick)
            worker["last_tick_at"] = _now_text()
            worker["last_processed"] = result["processed"]
            worker["error"] = ""
        except Exception as exc:  # pragma: no cover - worker boundary stores errors
            worker["error"] = str(exc)
        stop_event.wait(interval_seconds)
    worker["status"] = "stopped"
    worker["stopped_at"] = _now_text()


def start_ops_worker(
    workspace: Path | str,
    *,
    interval_seconds: float = 5.0,
    limit_per_tick: int = 1,
) -> dict[str, Any]:
    workspace_path = str(Path(workspace).expanduser().resolve())
    worker_id = f"worker-{uuid.uuid4().hex[:8]}"
    stop_event = threading.Event()
    worker: dict[str, Any] = {
        "worker_id": worker_id,
        "workspace": workspace_path,
        "interval_seconds": interval_seconds,
        "limit_per_tick": limit_per_tick,
        "status": "running",
        "started_at": _now_text(),
        "last_tick_at": "",
        "last_processed": 0,
        "error": "",
        "stop_event": stop_event,
    }
    thread = threading.Thread(
        target=_worker_loop,
        args=(worker_id, workspace_path, max(0.05, float(interval_seconds)), max(1, int(limit_per_tick))),
        daemon=True,
    )
    worker["thread"] = thread
    _OPS_WORKERS[worker_id] = worker
    thread.start()
    return {key: value for key, value in worker.items() if key not in {"thread", "stop_event"}}


def stop_ops_worker(worker_id: str) -> dict[str, Any]:
    worker = _OPS_WORKERS.get(worker_id)
    if not worker:
        return {"status": "not_found", "worker_id": worker_id}
    stop_event: threading.Event = worker["stop_event"]
    stop_event.set()
    thread: threading.Thread = worker["thread"]
    thread.join(timeout=3)
    return {key: value for key, value in worker.items() if key not in {"thread", "stop_event"}}


def list_ops_workers() -> list[dict[str, Any]]:
    return [
        {key: value for key, value in worker.items() if key not in {"thread", "stop_event"}}
        for worker in _OPS_WORKERS.values()
    ]


def sync_feishu_base(workspace: Path | str) -> dict[str, Any]:
    workspace_path = Path(workspace).expanduser().resolve()
    state = load_ops_state(workspace_path)
    records = []
    for flow in state["flows"]:
        records.append(
            {
                "record_type": "flow",
                "flow_id": flow.get("id"),
                "name": flow.get("name"),
                "status": flow.get("status"),
                "owner": flow.get("owner"),
                "latest_run_id": flow.get("latest_run_id"),
                "account_id": flow.get("account_id"),
                "env_profile": flow.get("env_profile"),
                "failures": flow.get("failures", 0),
            }
        )
    for task in state["queue"][-100:]:
        records.append(
            {
                "record_type": "task",
                "task_id": task.get("task_id"),
                "flow_id": task.get("flow_id"),
                "status": task.get("status"),
                "trigger": task.get("trigger"),
                "run_id": task.get("run_id"),
            }
        )
    payload = {
        "generated_at": _now_text(),
        "target": "feishu_base",
        "local_only_payload": True,
        "records": records,
    }
    payload_path = _ops_dir(workspace_path) / "feishu_base_sync_payload.json"
    _write_json_file(payload_path, payload)
    return {"status": "ok", "records": len(records), "payload_path": str(payload_path)}


def schedule_due_flows(workspace: Path | str, *, now: str | datetime | None = None) -> dict[str, Any]:
    current = _parse_time(now) if now is not None else datetime.now()
    current = current or datetime.now()
    state = load_ops_state(workspace)
    queued: list[dict[str, Any]] = []
    for idx, flow in enumerate(state["flows"]):
        if _flow_is_disabled(flow):
            continue
        schedule = flow.get("schedule")
        if not isinstance(schedule, dict) or not schedule.get("enabled"):
            continue
        next_run = _parse_time(schedule.get("next_run_at"))
        if not next_run or next_run > current:
            continue
        already_queued = any(
            item.get("flow_id") == flow.get("id") and item.get("status") in {"queued", "running"}
            for item in state["queue"]
        )
        if already_queued:
            continue
        task = {
            "task_id": f"task-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}",
            "flow_id": flow.get("id") or flow.get("name"),
            "flow_name": flow.get("name", ""),
            "trigger": "schedule",
            "priority": schedule.get("priority", "normal"),
            "status": "queued",
            "created_at": _now_text(),
            "started_at": "",
            "finished_at": "",
            "run_id": "",
            "error": "",
        }
        state["queue"].append(task)
        schedule["next_run_at"] = _time_text(_next_schedule_time(schedule, current))
        flow["schedule"] = schedule
        state["flows"][idx] = flow
        queued.append(task)
    state["queue"] = state["queue"][-500:]
    save_ops_state(workspace, state)
    return {"status": "ok", "queued": len(queued), "tasks": queued}


class ConsoleApp:
    def __init__(
        self,
        *,
        workspace: Path | str,
        host: str = "127.0.0.1",
        port: int = 8765,
        readonly: bool = False,
        allow_lan: bool = False,
        kb: Path | str | None = None,
        enable_hybrid_reasoning: bool = False,
        reasoner: str = "mock_reasoner",
        enterprise: bool = False,
        enterprise_workspace: Path | str | None = None,
        auth: str = "local",
        plugins: Path | str | None = None,
        enable_android_ops: bool = False,
        enable_lan_workers: bool = False,
        mode: str = "lite",
    ) -> None:
        assert_host_allowed(host, allow_lan=allow_lan)
        self.workspace = Path(workspace).expanduser().resolve()
        self.host = host
        self.port = port
        self.readonly = readonly
        self.allow_lan = allow_lan
        self.kb = Path(kb).expanduser().resolve() if kb else None
        self.enable_hybrid_reasoning = enable_hybrid_reasoning
        self.reasoner = reasoner
        self.enterprise = enterprise
        self.enterprise_workspace = (
            Path(enterprise_workspace).expanduser().resolve() if enterprise_workspace else None
        )
        self.auth = auth
        self.plugins = Path(plugins).expanduser().resolve() if plugins else None
        self.enable_android_ops = enable_android_ops
        self.enable_lan_workers = enable_lan_workers
        self.mode = mode if mode in {"lite", "diagnose", "bench", "full"} else "lite"
        self.manifest = init_workspace(self.workspace, host=host, port=port, readonly=readonly)
        self.token = self.manifest["token"]
        self.csrf_token = make_local_token()
        self.lan_workers = LanWorkerController(self.workspace)

    def json_response(self, payload: dict[str, Any], status: int = 200) -> tuple[int, dict[str, str], bytes]:
        return (
            status,
            {"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store"},
            dumps_json(payload).encode("utf-8"),
        )

    def text_response(self, text: str, content_type: str = "text/html; charset=utf-8") -> tuple[int, dict[str, str], bytes]:
        return 200, {"Content-Type": content_type, "Cache-Control": "no-store"}, text.encode("utf-8")

    def error_response(self, message: str, status: int = 400) -> tuple[int, dict[str, str], bytes]:
        return self.json_response({"status": "error", "error": message}, status=status)

    def _header_value(self, headers: dict[str, str], name: str) -> str:
        wanted = name.lower()
        for key, value in headers.items():
            if key.lower() == wanted:
                return str(value or "")
        return ""

    def _provided_console_token(self, headers: dict[str, str]) -> str:
        header_token = self._header_value(headers, "X-Console-Token").strip()
        if header_token:
            return header_token
        cookie = self._header_value(headers, "Cookie")
        for part in cookie.split(";"):
            key, sep, value = part.strip().partition("=")
            if sep and key == "failure_doctor_console_token":
                return value.strip()
        return ""

    def _uses_cookie_auth(self, headers: dict[str, str]) -> bool:
        return not self._header_value(headers, "X-Console-Token").strip()

    def _same_origin_expected(self) -> str:
        return f"http://{self.host}:{self.port}"

    def _validate_browser_write_request(self, route: str, headers: dict[str, str], body: bytes) -> None:
        if not route.startswith("/api/") or not self._uses_cookie_auth(headers):
            return
        content_type = self._header_value(headers, "Content-Type").lower()
        if body and "application/json" not in content_type:
            raise ConsoleSecurityError("Browser API writes must use application/json.")
        provided_csrf = self._header_value(headers, "X-CSRF-Token").strip()
        if not provided_csrf or not secrets.compare_digest(provided_csrf, self.csrf_token):
            raise ConsoleSecurityError("A valid CSRF token is required for browser API writes.")
        expected = self._same_origin_expected()
        for header_name in ("Origin", "Referer"):
            value = self._header_value(headers, header_name).strip()
            if value and not value.startswith(expected):
                raise ConsoleSecurityError(f"Cross-origin {header_name} is not allowed for console API writes.")

    def _token_cookie_headers(self) -> dict[str, str]:
        return {
            "Set-Cookie": (
                f"failure_doctor_console_token={self.token}; "
                "Path=/; HttpOnly; SameSite=Strict"
            )
        }

    def _reject_lan_raw_command_flow(self, flow: dict[str, Any]) -> tuple[int, dict[str, str], bytes] | None:
        if self.allow_lan and _flow_uses_raw_command(flow):
            return self.error_response(
                "Raw command execution is disabled when allow_lan is enabled; use localhost or a future worker agent",
                403,
            )
        return None

    def handle(self, method: str, path: str, headers: dict[str, str], body: bytes) -> tuple[int, dict[str, str], bytes]:
        parsed = urlparse(path)
        route = parsed.path
        try:
            if route.startswith("/api/worker/v1/"):
                if not self.enable_lan_workers:
                    return self.error_response("LAN Worker API is disabled", 404)
                if method != "POST":
                    return self.error_response("Method not allowed", 405)
                return self._handle_worker_post(route, headers, body)
            if route.startswith("/api/"):
                validate_local_token(self._provided_console_token(headers), self.token)
            if method == "GET":
                return self._handle_get(route, parsed.query, headers)
            if method == "POST":
                return self._handle_post(route, headers, body)
            return self.error_response("Method not allowed", 405)
        except ConsoleSecurityError as exc:
            return self.error_response(str(exc), 403)
        except WorkerProtocolError as exc:
            return self.error_response(str(exc), exc.status)
        except Exception as exc:  # pragma: no cover - defensive server boundary
            return self.error_response(f"Console request failed: {exc}", 500)

    def _handle_get(
        self,
        route: str,
        query: str,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        headers = headers or {}
        if route == "/":
            query_token = parse_qs(query).get("token", [""])[0]
            has_valid_cookie = False
            try:
                validate_local_token(self._provided_console_token(headers), self.token)
                has_valid_cookie = True
            except ConsoleSecurityError:
                has_valid_cookie = False
            has_valid_query_token = False
            if query_token:
                try:
                    validate_local_token(query_token, self.token)
                    has_valid_query_token = True
                except ConsoleSecurityError:
                    has_valid_query_token = False
            if self.allow_lan and not (has_valid_cookie or has_valid_query_token):
                return self.error_response(
                    "LAN console access requires the local console token. Open with ?token=... or use 127.0.0.1.",
                    403,
                )
            html = (TEMPLATE_DIR / "index.html").read_text(encoding="utf-8")
            html = html.replace(
                "<!-- TOKEN_INJECTION_PLACEHOLDER -->",
                f"<script>window.CONSOLE_TOKEN = ''; window.CONSOLE_CSRF_TOKEN = '{self.csrf_token}'; window.CONSOLE_MODE = '{self.mode}';</script>",
            )
            status, response_headers, payload = self.text_response(html)
            response_headers.update(self._token_cookie_headers())
            return status, response_headers, payload
        if route.startswith("/static/"):
            asset = safe_join(STATIC_DIR, route.removeprefix("/static/"))
            content_type = mimetypes.guess_type(asset.name)[0] or "application/octet-stream"
            if content_type.startswith("text/") or content_type in {"application/javascript", "application/json"}:
                content_type = f"{content_type}; charset=utf-8"
            return 200, {"Content-Type": content_type, "Cache-Control": "no-store"}, asset.read_bytes()
        if route == "/api/status":
            return self.json_response(
                {
                    "status": "ok",
                    "version": "v3.7.0",
                    "local_only": True,
                    "host": self.host,
                    "port": self.port,
                    "workspace": str(self.workspace),
                    "readonly": self.readonly,
                    "mode": self.mode,
                    "telemetry": "disabled",
                    "external_assets": "disabled",
                    "knowledge_base": str(self.kb) if self.kb else None,
                    "hybrid_reasoning": {
                        "enabled": self.enable_hybrid_reasoning,
                        "reasoner": self.reasoner,
                        "local_only": True,
                        "raw_content_excluded": True,
                    },
                    "enterprise": {
                        "enabled": self.enterprise,
                        "workspace": str(self.enterprise_workspace) if self.enterprise_workspace else None,
                        "auth": self.auth,
                        "allow_lan": self.allow_lan,
                        "local_only": True,
                        "external_api_call_count": 0,
                        "telemetry_call_count": 0,
                    },
                    "android_ops": {
                        "enabled": self.enable_android_ops,
                        "local_only": True,
                        "raw_screenshot_default_hidden": True,
                        "final_submit_default_blocked": True,
                        "business_mutation_default_blocked": True,
                    },
                    "plugins": {
                        "enabled": self.plugins is not None,
                        "workspace": str(self.plugins) if self.plugins else None,
                        "disabled_by_default": True,
                        "external_assets": "disabled",
                        "rbac_applies": True,
                    },
                }
            )
        if route == "/api/lite/overview":
            benchmark_root = self.workspace / "benchmarks"
            benchmark_manifests = (
                sorted(
                    benchmark_root.glob("*/benchmark_manifest.json"),
                    key=lambda item: item.stat().st_mtime,
                    reverse=True,
                )
                if benchmark_root.exists()
                else []
            )
            latest_benchmark = None
            if benchmark_manifests:
                latest_benchmark = json.loads(benchmark_manifests[0].read_text(encoding="utf-8"))
                latest_benchmark["report_dir"] = str(benchmark_manifests[0].parent)
            return self.json_response(
                {
                    "status": "ok",
                    "report_count": len(list_report_dirs(self.workspace)),
                    "benchmark_count": len(benchmark_manifests),
                    "latest_benchmark": latest_benchmark,
                    "actions": ["diagnose", "benchmark", "reports"],
                }
            )
        if route == "/api/plugins/status":
            if not self.plugins:
                return self.json_response({"status": "ok", "enabled": False, "plugins": []})
            from failure_doctor.plugin.registry import read_registry

            registry = read_registry(self.plugins)
            return self.json_response(
                {
                    "status": "ok",
                    "enabled": True,
                    "workspace": str(self.plugins),
                    "plugins": [
                        {
                            "plugin_id": item.get("plugin_id"),
                            "type": item.get("type"),
                            "status": item.get("status"),
                            "validation_status": item.get("validation_status"),
                            "risk_level": item.get("risk_level"),
                            "permissions": item.get("permissions", []),
                        }
                        for item in registry.get("plugins", [])
                    ],
                    "local_only": True,
                    "external_api_call_count": 0,
                }
            )
        if route == "/api/reasoning/status":
            return self.json_response(
                {
                    "status": "ok",
                    "enabled": self.enable_hybrid_reasoning,
                    "reasoner": self.reasoner,
                    "local_only": True,
                    "external_api_call_count": 0,
                    "model_download_count": 0,
                    "raw_content_excluded": True,
                }
            )
        if route == "/api/kb/status":
            if not self.kb:
                return self.json_response({"status": "ok", "knowledge_base": None, "enabled": False})
            return self.json_response({"status": "ok", "enabled": True, "health": KnowledgeBase(self.kb).status()})
        if route == "/api/kb/cases":
            if not self.kb:
                return self.json_response({"status": "ok", "cases": []})
            cases = KnowledgeBase(self.kb).list_cases()
            safe_cases = [
                {
                    "case_id": case.get("case_id"),
                    "failure_type": case.get("failure_type"),
                    "subtype": case.get("subtype"),
                    "fix_status": case.get("fix_status"),
                    "safety": case.get("safety"),
                    "evidence_fingerprint": case.get("evidence_fingerprint"),
                }
                for case in cases
            ]
            return self.json_response({"status": "ok", "cases": safe_cases})
        if route == "/api/reports":
            return self.json_response({"status": "ok", "reports": build_report_index(list_report_dirs(self.workspace))})
        if route == "/api/ops/state":
            return self.json_response({"status": "ok", **load_ops_state(self.workspace)})
        if route == "/api/ops/lan-workers":
            if not self.enable_lan_workers:
                return self.error_response("LAN Worker API is disabled", 404)
            return self.json_response({"status": "ok", "workers": self.lan_workers.list_workers()})
        if route == "/api/ops/lan-workers/tasks":
            if not self.enable_lan_workers:
                return self.error_response("LAN Worker API is disabled", 404)
            limit = int(parse_qs(query).get("limit", ["100"])[0])
            return self.json_response({"status": "ok", "tasks": self.lan_workers.list_tasks(limit=limit)})
        if route.startswith("/api/ops/lan-workers/tasks/") and route.endswith("/logs"):
            if not self.enable_lan_workers:
                return self.error_response("LAN Worker API is disabled", 404)
            task_id = route.removeprefix("/api/ops/lan-workers/tasks/").removesuffix("/logs")
            limit = int(parse_qs(query).get("limit", ["1000"])[0])
            return self.json_response({
                "status": "ok",
                "task_id": task_id,
                "logs": self.lan_workers.read_task_logs(task_id, limit=limit),
            })
        if route == "/api/web-rpa/status":
            reports_dir = self.workspace / "reports" / "web_rpa"
            return self.json_response({
                "status": "ok",
                "workspace": str(self.workspace),
                "reports_dir": str(reports_dir),
                "dry_run_default": True,
                "allow_business_mutation": False,
                "allow_final_submit": False,
                "production_runner": "PlaywrightTemplateRunner",
                "draft_runner": "RecordedDraftRunner",
                "message": "录制生成草稿，Playwright 执行受控试跑流程。",
            })
        if route == "/api/web-rpa/browser-backends":
            return self.json_response(browser_backend_status_payload())
        if route == "/api/web-rpa/accounts":
            manager = AccountManager(self.workspace)
            return self.json_response({
                "status": "ok",
                "accounts": manager.list_accounts(),
                "selected": manager.select_account(parse_qs(query).get("preferred_id", [""])[0]),
            })
        if route == "/api/web-rpa/sop/checkpoint":
            run_id = parse_qs(query).get("run_id", [""])[0]
            if not run_id:
                return self.error_response("run_id is required", 400)
            return self.json_response({"status": "ok", "checkpoint": load_run_state(self.workspace, run_id)})
        if route == "/api/web-rpa/templates":
            runner = PlaywrightTemplateRunner()
            return self.json_response({"status": "ok", "templates": runner.list_templates()})
        if route == "/api/evidence-packages/run-summary":
            return self.json_response({"status": "ok", "summary": build_unified_evidence_summary(self.workspace)})
        if route == "/api/web-rpa/task-templates":
            return self.json_response({"status": "ok", "templates": list_task_templates()})
        if route.startswith("/api/web-rpa/task-template/"):
            task_template_id = route.removeprefix("/api/web-rpa/task-template/").strip("/")
            if not task_template_id or "/" in task_template_id:
                return self.error_response("Invalid Web RPA task template id", 400)
            try:
                template = get_task_template(task_template_id)
            except KeyError as exc:
                return self.error_response(str(exc), 404)
            return self.json_response({"status": "ok", "template": template})
        if route.startswith("/api/ops/runs/") and route.endswith("/log"):
            run_id = route.removeprefix("/api/ops/runs/").removesuffix("/log")
            state = load_ops_state(self.workspace)
            run = next((item for item in state["runs"] if item.get("run_id") == run_id), None)
            if not run:
                return self.error_response("Run not found", 404)
            log_path = safe_join(_ops_logs_dir(self.workspace), Path(str(run.get("log_path", ""))).name)
            if not log_path.exists():
                return self.error_response("Run log not found", 404)
            return self.text_response(log_path.read_text(encoding="utf-8"), "text/plain; charset=utf-8")
        if route.startswith("/api/report/"):
            report_id = route.removeprefix("/api/report/").split("/", 1)[0]
            report_dir = safe_join(self.workspace, "reports", report_id)
            payload = read_console_report(report_dir)
            return self.json_response(payload)
        if route == "/api/audit":
            limit = int(parse_qs(query).get("limit", ["100"])[0])
            return self.json_response({"status": "ok", "events": read_audit(self.workspace, limit=limit)})
        if route == "/api/settings":
            manifest = load_manifest(self.workspace)
            return self.json_response(
                {
                    "status": "ok",
                    "settings": {
                        "workspace": manifest.get("workspace"),
                        "local_only": True,
                        "raw_hidden_by_default": True,
                        "post_requires_token": True,
                        "no_external_assets": True,
                    },
                }
            )
        if route == "/api/recording/external/status":
            session_id = parse_qs(query).get("session_id", [""])[0]
            if not session_id:
                return self.error_response("session_id is required", 400)
            session_dir = _recording_session_dir(self.workspace, session_id)
            if not session_dir.exists():
                return self.error_response("Recording session not found", 404)
            state = _read_recording_state(session_dir)
            process = _RECORDING_PROCESSES.get(session_id)
            if process and process.poll() is not None and state.get("status") not in {"failed", "stopped"}:
                state["status"] = "exited"
            events = _read_recording_events(session_dir)
            steps = [_recording_event_to_step(item) for item in events]
            return self.json_response({
                "status": "ok",
                "session_id": session_id,
                "recording": state,
                "events": events,
                "steps": steps,
            })
        if route == "/api/recording/external/screenshot":
            session_id = parse_qs(query).get("session_id", [""])[0]
            if not session_id:
                return self.error_response("session_id is required", 400)
            session_dir = _recording_session_dir(self.workspace, session_id)
            if not session_dir.exists():
                return self.error_response("Recording session not found", 404)
            screenshot = session_dir / "latest_screenshot.png"
            if not screenshot.exists():
                return self.error_response("Latest web screenshot not ready", 404)
            return 200, {"Content-Type": "image/png", "Cache-Control": "no-store"}, screenshot.read_bytes()
        if route == "/api/android/devices":
            adb = _find_adb_executable()
            if not adb:
                return self.json_response({"status": "ok", "adb": "", "devices": [], "error": "ADB executable not found"})
            completed = _run_adb(["devices", "-l"], timeout=8)
            devices = _parse_adb_devices(completed.stdout or "")
            return self.json_response({
                "status": "ok",
                "adb": adb,
                "devices": devices,
                "stderr": completed.stderr or "",
            })
        if route == "/api/android/mirror/check":
            binary = _find_scrcpy_executable()
            if not binary:
                return self.json_response({
                    "status": "missing",
                    "binary": "",
                    "message": "scrcpy not found. Install scrcpy or set RPA_SCRCPY_PATH.",
                })
            try:
                probe = subprocess.run([binary, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=8)
                version = (probe.stdout or probe.stderr or "").splitlines()[0:1]
                return self.json_response({
                    "status": "ready" if probe.returncode == 0 else "warn",
                    "binary": binary,
                    "version": version[0] if version else "",
                    "returncode": probe.returncode,
                })
            except Exception as exc:
                return self.json_response({"status": "failed", "binary": binary, "message": str(exc)})
        if route == "/api/android/device-ledger":
            return self.json_response(_build_android_device_ledger(self.workspace))
        if route == "/api/android/calibration":
            serial = _safe_adb_serial(parse_qs(query).get("serial", [""])[0])
            calibration = _read_android_calibration(self.workspace, serial)
            return self.json_response({
                "status": "ok",
                "serial": serial,
                "configured": bool(calibration),
                "calibration": calibration,
            })
        if route == "/api/android/listener/events":
            params = parse_qs(query)
            session_id = str(params.get("session_id", [""])[0])
            after = _safe_int(params.get("after", ["0"])[0], 0)
            listener = _ANDROID_TOUCH_LISTENERS.get(session_id)
            if not listener:
                return self.json_response({"status": "ok", "session_id": session_id, "active": False, "events": []})
            events = [item for item in (listener.get("events") or []) if int(item.get("seq") or 0) > after]
            return self.json_response({
                "status": "ok",
                "session_id": session_id,
                "active": True,
                "serial": listener.get("serial"),
                "events": events[-20:],
                "event_count": len(listener.get("events") or []),
            })
        if route == "/api/android/screenshot":
            serial = _safe_adb_serial(parse_qs(query).get("serial", [""])[0])
            completed = _run_adb(["-s", serial, "exec-out", "screencap", "-p"], timeout=15, binary=True)
            if completed.returncode != 0:
                err = completed.stderr.decode("utf-8", errors="ignore") if isinstance(completed.stderr, bytes) else str(completed.stderr or "")
                return self.error_response(f"ADB screenshot failed: {err}", 500)
            return 200, {"Content-Type": "image/png", "Cache-Control": "no-store"}, completed.stdout
        if route == "/api/android/uiautomator":
            serial = _safe_adb_serial(parse_qs(query).get("serial", [""])[0])
            try:
                xml = _dump_android_uiautomator_xml(serial)
            except RuntimeError as exc:
                return self.error_response(str(exc), 500)
            import re
            nodes = re.findall(r"<node\b[^>]*>", xml)
            clickable = [n for n in nodes if 'clickable="true"' in n]
            text_nodes = [n for n in nodes if 'text=""' not in n]
            return self.json_response({
                "status": "ok",
                "serial": serial,
                "node_count": len(nodes),
                "clickable_count": len(clickable),
                "text_node_count": len(text_nodes),
                "summary": f"nodes={len(nodes)}, clickable={len(clickable)}, text={len(text_nodes)}",
                "xmlPreview": xml,
            })
        if route == "/api/android/appium/check":
            serial = parse_qs(query).get("serial", [""])[0]
            safe_serial = _safe_adb_serial(serial) if serial else ""
            return self.json_response(_check_appium_environment(safe_serial))
        if route == "/api/android/inspect":
            params = parse_qs(query)
            serial = params.get("serial", [""])[0]
            if serial:
                serial = _safe_adb_serial(serial)
            else:
                try:
                    devices = _parse_adb_devices((_run_adb(["devices", "-l"], timeout=8).stdout or ""))
                except Exception as exc:
                    return self.error_response(f"ADB device list failed: {exc}", 500)
                serial = _first_online_android_serial(devices)
                if not serial:
                    return self.error_response("No online Android device found", 500)
            x = _safe_int(params.get("x", ["0"])[0], 0)
            y = _safe_int(params.get("y", ["0"])[0], 0)
            try:
                xml = _dump_android_uiautomator_xml(serial)
            except RuntimeError as exc:
                return self.error_response(str(exc), 500)
            node = _select_android_node_at_point(xml, x, y)
            locator = _android_locator_for_node(node)
            return self.json_response({
                "status": "ok",
                "serial": serial,
                "x": x,
                "y": y,
                "node": node,
                "locator": locator,
            })
        if route == "/api/ocr-check":
            import importlib.util
            pkg_ok = importlib.util.find_spec("paddleocr") is not None
            engine_ok = importlib.util.find_spec("paddle") is not None
            external_python = _find_ocr_python()
            external_pkg_ok = False
            external_engine_ok = False
            if external_python:
                try:
                    probe = subprocess.run(
                        [
                            external_python,
                            "-c",
                            "import importlib.util, json; print(json.dumps({'paddleocr': importlib.util.find_spec('paddleocr') is not None, 'paddle': importlib.util.find_spec('paddle') is not None}))",
                        ],
                        capture_output=True,
                        text=True,
                        timeout=8,
                    )
                    if probe.returncode == 0:
                        external = json.loads(probe.stdout.strip() or "{}")
                        external_pkg_ok = bool(external.get("paddleocr"))
                        external_engine_ok = bool(external.get("paddle"))
                except Exception:
                    pass
            cache_dirs = [
                Path.home() / ".paddleocr",
                Path.home() / ".paddlex",
                Path.home() / ".cache" / "paddle",
            ]
            model_ok = any(p.exists() and any(p.iterdir()) for p in cache_dirs if p.exists())
            effective_pkg_ok = pkg_ok or external_pkg_ok
            effective_engine_ok = engine_ok or external_engine_ok
            if effective_pkg_ok and effective_engine_ok and model_ok:
                total = "READY"
                desc = "OCR 完整可用，图片截图诊断已启用"
            elif effective_pkg_ok or effective_engine_ok or model_ok:
                total = "WARN"
                parts = []
                if not effective_pkg_ok:
                    parts.append("PaddleOCR 包缺失")
                if not effective_engine_ok:
                    parts.append("PaddlePaddle 引擎缺失")
                if not model_ok:
                    parts.append("模型缓存不存在")
                desc = "可选能力部分就绪：" + "，".join(parts)
            else:
                total = "FAIL"
                desc = "OCR 未安装，图片材料将降级为元数据模式（平台正常运行）"
            return self.json_response({
                "status": "ok",
                "paddleocr_pkg": "ok" if effective_pkg_ok else "missing",
                "paddlepaddle_engine": "ok" if effective_engine_ok else "missing",
                "ocr_model_cache": "ok" if model_ok else "missing",
                "ocr_total": total,
                "ocr_desc": desc,
                "internal_paddleocr_pkg": "ok" if pkg_ok else "missing",
                "internal_paddlepaddle_engine": "ok" if engine_ok else "missing",
                "external_python": external_python or "",
                "external_paddleocr_pkg": "ok" if external_pkg_ok else "missing",
                "external_paddlepaddle_engine": "ok" if external_engine_ok else "missing",
            })
        if route == "/api/env-check":
            import importlib.util

            def _check_item(ok: bool, label: str, detail: str = "") -> dict[str, str]:
                return {"status": "ok" if ok else "missing", "label": label, "detail": detail}

            python_ok = True
            python_detail = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro} ({sys.executable})"

            playwright_internal_ok = importlib.util.find_spec("playwright") is not None
            external_python = shutil.which("python") or shutil.which("py")
            playwright_external_ok = False
            if external_python:
                try:
                    probe = subprocess.run(
                        [external_python, "-c", "import importlib.util; raise SystemExit(0 if importlib.util.find_spec('playwright') else 2)"],
                        capture_output=True,
                        text=True,
                        timeout=8,
                    )
                    playwright_external_ok = probe.returncode == 0
                except Exception:
                    playwright_external_ok = False
            playwright_ok = playwright_internal_ok or playwright_external_ok
            if playwright_internal_ok:
                playwright_detail = "Playwright importable inside current runtime"
            elif playwright_external_ok:
                playwright_detail = f"Playwright importable via external Python: {external_python}"
            else:
                playwright_detail = "Python package not found"

            browser_roots = [
                Path.home() / "AppData" / "Local" / "ms-playwright",
                Path.home() / ".cache" / "ms-playwright",
            ]
            chromium_found = False
            for root in browser_roots:
                if root.exists() and any(root.glob("chromium*")):
                    chromium_found = True
                    break
            browser_detail = "Chromium cache found" if chromium_found else "Chromium cache not found"

            recovery_pack = Path("D:/新电脑环境恢复包")
            recovery_required = [
                recovery_pack / "README_先看我.md",
                recovery_pack / "02_一键检查环境.ps1",
                recovery_pack / "OCR_Runtime",
            ]
            recovery_ok = recovery_pack.exists() and all(path.exists() for path in recovery_required)
            recovery_detail = str(recovery_pack) if recovery_pack.exists() else "D:/新电脑环境恢复包 not found"

            write_ok = False
            write_detail = ""
            try:
                self.workspace.mkdir(parents=True, exist_ok=True)
                probe_path = self.workspace / ".env_write_probe"
                probe_path.write_text(_now_text(), encoding="utf-8")
                probe_path.unlink(missing_ok=True)
                write_ok = True
                write_detail = str(self.workspace)
            except Exception as exc:
                write_detail = str(exc)

            return self.json_response({
                "status": "ok",
                "checks": {
                    "python": _check_item(python_ok, f"已就绪 ({python_detail.split()[0]})", python_detail),
                    "playwright_python": _check_item(playwright_ok, "已安装" if playwright_ok else "未安装", playwright_detail),
                    "playwright_browser": _check_item(chromium_found, "已安装" if chromium_found else "未安装", browser_detail),
                    "workspace_write": _check_item(write_ok, "读写正常" if write_ok else "写入失败", write_detail),
                    "environment_recovery_pack": _check_item(recovery_ok, "已就绪" if recovery_ok else "缺文件", recovery_detail),
                },
            })
        return self.error_response("Not found", 404)

    def _handle_post(self, route: str, headers: dict[str, str], body: bytes) -> tuple[int, dict[str, str], bytes]:
        validate_local_token(self._provided_console_token(headers), self.token)
        self._validate_browser_write_request(route, headers, body)
        payload = json.loads(body.decode("utf-8") or "{}")
        if route == "/api/lite/benchmark/run":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            suite = str(payload.get("suite") or "lite-core")
            if suite != "lite-core":
                return self.error_response("The quick console only runs the built-in lite-core suite", 400)
            run_id = f"lite-core-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
            out_dir = self.workspace / "benchmarks" / run_id
            manifest = run_benchmark(suite, out_dir)
            append_audit(
                self.workspace,
                "lite_benchmark_completed",
                {
                    "run_id": run_id,
                    "suite": suite,
                    "status": manifest.get("status"),
                    "total_cases": manifest.get("total_cases"),
                },
            )
            return self.json_response(
                {
                    "status": "ok" if manifest.get("status") == "pass" else "failed",
                    "run_id": run_id,
                    "report_dir": str(out_dir),
                    "manifest": manifest,
                }
            )
        if route == "/api/ops/lan-workers/pairing-code":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            if not self.enable_lan_workers:
                return self.error_response("LAN Worker API is disabled", 404)
            result = self.lan_workers.create_pairing_code(
                ttl_seconds=int(payload.get("ttl_seconds") or 300),
                label=str(payload.get("label") or ""),
            )
            append_audit(self.workspace, "lan_worker_pairing_code_created", {
                "expires_at": result["expires_at"],
                "label": result["label"],
            })
            return self.json_response({"status": "ok", **result})
        if route == "/api/ops/lan-workers/tasks/enqueue":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            if not self.enable_lan_workers:
                return self.error_response("LAN Worker API is disabled", 404)
            task = self.lan_workers.enqueue_task(payload)
            append_audit(self.workspace, "lan_worker_task_enqueued", {
                "task_id": task["task_id"],
                "task_type": task["task_type"],
                "idempotency_key": task["idempotency_key"],
            })
            return self.json_response({"status": "ok", "task": task})
        if route.startswith("/api/ops/lan-workers/") and route.endswith("/revoke"):
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            if not self.enable_lan_workers:
                return self.error_response("LAN Worker API is disabled", 404)
            worker_id = route.removeprefix("/api/ops/lan-workers/").removesuffix("/revoke")
            worker = self.lan_workers.revoke_worker(worker_id)
            append_audit(self.workspace, "lan_worker_revoked", {"worker_id": worker_id})
            return self.json_response({"status": "ok", "worker": worker})
        if route == "/api/android/calibration/apk":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            return self.json_response(_write_android_apk_calibration(self.workspace, payload))
        if route == "/api/web-rpa/flows/save-recording":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            flow = save_web_recording_flow(self.workspace, payload)
            append_audit(self.workspace, "web_rpa_recording_saved_as_flow", {
                "flow_id": flow.get("id"),
                "step_count": len(flow.get("steps") or []),
                "account_id": flow.get("account_id"),
            })
            return self.json_response({"status": "ok", "flow": flow})
        if route == "/api/web-rpa/accounts/save":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            manager = AccountManager(self.workspace)
            account = manager.save_account(
                account_id=str(payload.get("account_id") or ""),
                label=str(payload.get("label") or ""),
                username=str(payload.get("username") or ""),
                password=str(payload.get("password") or ""),
                login_url=str(payload.get("login_url") or ""),
                session_status=str(payload.get("session_status") or "unknown"),
                profile_dir=str(payload.get("profile_dir") or ""),
                notes=str(payload.get("notes") or ""),
            )
            append_audit(self.workspace, "web_rpa_account_saved", {
                "account_id": account.get("account_id"),
                "session_status": account.get("session_status"),
                "password_status": account.get("password_status"),
            })
            return self.json_response({"status": "ok", "account": account, "accounts": manager.list_accounts()})
        if route == "/api/web-rpa/accounts/session":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            manager = AccountManager(self.workspace)
            try:
                account = manager.update_session(
                    str(payload.get("account_id") or ""),
                    session_status=str(payload.get("session_status") or "unknown"),
                    storage_state_path=str(payload.get("storage_state_path") or ""),
                )
            except KeyError as exc:
                return self.error_response(str(exc), 404)
            append_audit(self.workspace, "web_rpa_account_session_updated", {
                "account_id": account.get("account_id"),
                "session_status": account.get("session_status"),
            })
            return self.json_response({"status": "ok", "account": account, "accounts": manager.list_accounts()})
        if route == "/api/web-rpa/sop/plan":
            steps = payload.get("steps") if isinstance(payload.get("steps"), list) else []
            normalized = [normalize_console_step(step) for step in steps]
            plan = SopPlanner().build_plan(
                flow_id=str(payload.get("flow_id") or "web-recording"),
                target_url=str(payload.get("target_url") or ""),
                steps=normalized,
                account_id=str(payload.get("account_id") or ""),
            )
            append_audit(self.workspace, "web_rpa_sop_plan_built", {
                "flow_id": plan.get("flow_id"),
                "step_count": len(plan.get("steps") or []),
                "account_id": plan.get("account_id"),
            })
            return self.json_response({"status": "ok", "plan": plan})
        if route == "/api/web-rpa/sop/risk-scan":
            recent_events = payload.get("recent_events") if isinstance(payload.get("recent_events"), list) else []
            risk = classify_interruption(
                url=str(payload.get("url") or ""),
                html=str(payload.get("html") or ""),
                recent_events=recent_events,
            )
            return self.json_response({"status": "ok", "risk": risk})
        if route == "/api/web-rpa/sop/checkpoint":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            run_id = str(payload.get("run_id") or f"run-{uuid.uuid4().hex[:8]}")
            flow_id = str(payload.get("flow_id") or "web-recording")
            total_steps = _safe_int(payload.get("total_steps"), 0)
            state = SopRunState.new(run_id, flow_id, total_steps=total_steps)
            if isinstance(payload.get("completed_steps"), list):
                state.completed_steps = [int(item) for item in payload["completed_steps"] if str(item).isdigit()]
                state.current_step_index = state.next_step_index()
            if str(payload.get("state") or ""):
                state.state = str(payload.get("state"))
            checkpoint_path = save_run_state(self.workspace, state)
            append_audit(self.workspace, "web_rpa_sop_checkpoint_saved", {
                "run_id": run_id,
                "flow_id": flow_id,
                "state": state.state,
            })
            return self.json_response({"status": "ok", "checkpoint": state.to_dict(), "path": str(checkpoint_path)})
        if route == "/api/web-rpa/datasource/sample":
            if not WEB_RPA_SAMPLE_DATASOURCE.exists():
                return self.error_response("Built-in Web RPA sample datasource is missing", 404)
            config = {
                "source_type": "table_file",
                "path": str(WEB_RPA_SAMPLE_DATASOURCE),
                "unique_key_field": "商品ID",
                "status_field": "状态",
                "pending_value": "待发布",
                "running_value": "执行中",
                "success_value": "成功",
                "failure_value": "失败",
                "manual_review_value": "待复核",
                "failure_reason_field": "失败原因",
                "screenshot_path_field": "截图路径",
                "log_path_field": "日志路径",
                "evidence_dir_field": "证据目录",
                "executed_at_field": "执行时间",
                "retry_count_field": "重试次数",
                "max_retries": 2,
            }
            data = load_table_file(WEB_RPA_SAMPLE_DATASOURCE)
            append_audit(self.workspace, "web_rpa_datasource_sample", {
                "file": WEB_RPA_SAMPLE_DATASOURCE.name,
                "row_count": data.get("row_count", 0),
            })
            return self.json_response({
                "status": "ok",
                "datasource": config,
                "path": str(WEB_RPA_SAMPLE_DATASOURCE),
                "fields": data.get("fields", []),
                "rows": data.get("rows", []),
                "row_count": data.get("row_count", 0),
            })
        if route == "/api/web-rpa/datasource/upload":
            filename = _safe_upload_name(str(payload.get("name") or "datasource.csv"))
            suffix = Path(filename).suffix.lower()
            if suffix not in {".csv", ".tsv", ".xlsx", ".xlsm"}:
                return self.error_response("Only CSV/TSV/XLSX data sources are supported", 400)
            content = str(payload.get("contentBase64") or "")
            if not content:
                return self.error_response("contentBase64 is required", 400)
            if "," in content and content.lstrip().startswith("data:"):
                content = content.split(",", 1)[1]
            content = "".join(content.split())
            try:
                raw = base64.b64decode(content + ("=" * (-len(content) % 4)))
            except Exception:
                return self.error_response("Invalid base64 content", 400)
            if len(raw) > 15 * 1024 * 1024:
                return self.error_response("Data source file is too large", 413)
            upload_dir = self.workspace / "web_rpa_uploads"
            upload_dir.mkdir(parents=True, exist_ok=True)
            safe_path = upload_dir / f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}_{filename}"
            safe_path.write_bytes(raw)
            try:
                data = load_table_file(safe_path)
            except Exception as exc:
                try:
                    safe_path.unlink(missing_ok=True)
                except Exception:
                    pass
                return self.error_response(f"Data source upload parse failed: {exc}", 400)
            if int(data.get("row_count") or 0) <= 0:
                try:
                    safe_path.unlink(missing_ok=True)
                except Exception:
                    pass
                return self.error_response("Data source upload contains no data rows", 400)
            append_audit(self.workspace, "web_rpa_datasource_upload", {
                "file": safe_path.name,
                "row_count": data.get("row_count"),
                "fields": data.get("fields"),
            })
            return self.json_response({
                "status": "ok",
                "path": str(safe_path),
                "fields": data.get("fields", []),
                "rows": data.get("rows", []),
                "row_count": data.get("row_count", 0),
            })
        if route == "/api/web-rpa/datasource/preview":
            config_payload = payload.get("datasource") if isinstance(payload.get("datasource"), dict) else {}
            if config_payload:
                config = DataSourceConfig.from_dict(config_payload)
                errors = validate_datasource_config(config)
                if errors:
                    return self.error_response("; ".join(errors), 400)
                try:
                    adapter = create_data_source_adapter(config)
                    fields = adapter.preview_fields()  # type: ignore[attr-defined]
                    rows = [record.to_row() for record in adapter.fetch_pending(limit=20)]  # type: ignore[attr-defined]
                    data = {"path": config.path, "fields": fields, "rows": rows, "row_count": len(rows)}
                except Exception as exc:
                    return self.error_response(f"Data source preview failed: {exc}", 400)
                append_audit(self.workspace, "web_rpa_datasource_preview", {
                    "source_type": config.source_type,
                    "row_count": data.get("row_count"),
                    "fields": data.get("fields"),
                })
                return self.json_response({"status": "ok", **data})
            file_path = str(payload.get("file_path") or "").strip()
            if not file_path:
                return self.error_response("file_path or datasource is required", 400)
            try:
                data = load_table_file(file_path)
            except Exception as exc:
                return self.error_response(f"Data source preview failed: {exc}", 400)
            append_audit(self.workspace, "web_rpa_datasource_preview", {
                "file": data.get("path"),
                "row_count": data.get("row_count"),
                "fields": data.get("fields"),
            })
            return self.json_response({"status": "ok", **data})
        if route == "/api/web-rpa/datasource/test":
            config = DataSourceConfig.from_dict(payload.get("datasource") if isinstance(payload.get("datasource"), dict) else payload)
            errors = validate_datasource_config(config)
            if errors:
                return self.error_response("; ".join(errors), 400)
            try:
                adapter = create_data_source_adapter(config)
                result = adapter.test_connection()  # type: ignore[attr-defined]
                fields = adapter.preview_fields()  # type: ignore[attr-defined]
                sample = [record.to_row() for record in adapter.fetch_pending(limit=1)]  # type: ignore[attr-defined]
            except Exception as exc:
                return self.error_response(f"Data source test failed: {exc}", 400)
            append_audit(self.workspace, "web_rpa_datasource_test", {
                "source_type": config.source_type,
                "row_count": result.get("row_count"),
                "field_count": len(fields),
            })
            return self.json_response({"status": "ok", "connection": result, "fields": fields, "sample_rows": sample})
        if route == "/api/web-rpa/variables/suggest":
            steps = payload.get("steps") if isinstance(payload.get("steps"), list) else []
            row = payload.get("row") if isinstance(payload.get("row"), dict) else {}
            return self.json_response({"status": "ok", "suggestions": suggest_variable_bindings(steps, row)})
        if route == "/api/web-rpa/variables/resolve":
            try:
                value = resolve_variables(payload.get("value", ""), row=payload.get("row") or {}, task=payload.get("task") or {})
            except Exception as exc:
                return self.error_response(str(exc), 400)
            return self.json_response({"status": "ok", "value": value})
        if route == "/api/web-rpa/steps/validate":
            steps = payload.get("steps") if isinstance(payload.get("steps"), list) else []
            normalized = [normalize_console_step(step) for step in steps]
            guard = guard_steps(normalized, allow_business_mutation=False, allow_final_submit=False)
            return self.json_response({"status": "ok", "steps": normalized, "safety": guard})
        if route == "/api/web-rpa/template/compile":
            template_id = str(payload.get("template_id") or "web_form_fill")
            overrides = payload.get("steps") if isinstance(payload.get("steps"), list) else None
            try:
                template = PlaywrightTemplateRunner().compile_template(template_id, overrides)
            except KeyError as exc:
                return self.error_response(str(exc), 400)
            return self.json_response({"status": "ok", "template": template})
        if route == "/api/web-rpa/run/single":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            row = payload.get("row") if isinstance(payload.get("row"), dict) else {}
            steps = payload.get("steps") if isinstance(payload.get("steps"), list) else []
            template_id = str(payload.get("template_id") or "").strip()
            if template_id:
                try:
                    result = PlaywrightTemplateRunner().dry_run_row(
                        template_id,
                        row,
                        steps_override=steps or None,
                        key_field=str(payload.get("key_field") or ""),
                        evidence_root=self.workspace / "reports" / "web_rpa",
                        allow_business_mutation=bool(payload.get("allow_business_mutation")),
                    )
                except KeyError as exc:
                    return self.error_response(str(exc), 400)
            else:
                result = RecordedDraftRunner().dry_run(
                    row,
                    steps,
                    key_field=str(payload.get("key_field") or ""),
                    evidence_root=self.workspace / "reports" / "web_rpa",
                )
            append_audit(self.workspace, "web_rpa_run_single", {
                "task_id": result.get("task", {}).get("task_id"),
                "status": result.get("status"),
                "ok": result.get("ok"),
                "runner": result.get("runner"),
                "template_id": result.get("template_id"),
            })
            return self.json_response({"status": "ok", "result": result})
        if route == "/api/web-rpa/run/batch":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
            steps = payload.get("steps") if isinstance(payload.get("steps"), list) else []
            template_id = str(payload.get("template_id") or "").strip()
            if template_id:
                try:
                    result = PlaywrightTemplateRunner().dry_run_batch(
                        template_id,
                        [row for row in rows if isinstance(row, dict)],
                        steps_override=steps or None,
                        key_field=str(payload.get("key_field") or ""),
                        evidence_root=self.workspace / "reports" / "web_rpa",
                    )
                except KeyError as exc:
                    return self.error_response(str(exc), 400)
            else:
                result = batch_dry_run(
                    [row for row in rows if isinstance(row, dict)],
                    steps,
                    source="recorded_draft",
                    key_field=str(payload.get("key_field") or ""),
                    evidence_root=self.workspace / "reports" / "web_rpa",
                )
                result["runner"] = "recorded_draft"
                result["production_recommended"] = False
            append_audit(self.workspace, "web_rpa_run_batch", {
                "total": result.get("total"),
                "success": result.get("success"),
                "manual_review": result.get("manual_review"),
                "runner": result.get("runner"),
                "template_id": result.get("template_id"),
            })
            return self.json_response(result)
        if route == "/api/web-rpa/run/playwright-single":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            row = payload.get("row") if isinstance(payload.get("row"), dict) else {}
            steps = payload.get("steps") if isinstance(payload.get("steps"), list) else []
            template_id = str(payload.get("template_id") or "web_form_fill").strip()
            account_manager = AccountManager(self.workspace)
            account = account_manager.select_account(str(payload.get("account_id") or ""))
            storage_state_path = account_manager.session_paths(str(account.get("account_id") or ""))["storage_state_path"] if account else None
            result = PlaywrightTemplateRunner().run_real_row(
                template_id,
                row,
                steps_override=steps or None,
                key_field=str(payload.get("key_field") or ""),
                evidence_root=self.workspace / "reports" / "web_rpa_real",
                base_url=str(payload.get("base_url") or f"http://{self.host}:{self.port}"),
                headless=bool(payload.get("headless", True)),
                allow_business_mutation=bool(payload.get("allow_business_mutation")),
                allow_final_submit=bool(payload.get("allow_final_submit")),
                storage_state_path=storage_state_path,
            )
            if account and "login_required" in (result.get("runtime_risk") or {}).get("types", []):
                account = account_manager.mark_session_expired(str(account.get("account_id")), reason="login_required")
            append_audit(self.workspace, "web_rpa_playwright_single", {
                "task_id": result.get("task", {}).get("task_id"),
                "status": result.get("status"),
                "runner": result.get("runner"),
                "template_id": result.get("template_id"),
            })
            return self.json_response({"status": "ok", "result": result, "account": account})
        if route == "/api/web-rpa/repair/apply-and-retry":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            row = payload.get("row") if isinstance(payload.get("row"), dict) else {}
            steps = payload.get("steps") if isinstance(payload.get("steps"), list) else []
            proposal = payload.get("proposal") if isinstance(payload.get("proposal"), dict) else {}
            if not proposal:
                return self.error_response("proposal is required", 400)
            template_id = str(payload.get("template_id") or "web_form_fill").strip()
            try:
                result = PlaywrightTemplateRunner().run_real_row_with_repair_proposal(
                    template_id,
                    row,
                    proposal,
                    steps_override=steps or None,
                    key_field=str(payload.get("key_field") or ""),
                    evidence_root=self.workspace / "reports" / "web_rpa_repair",
                    base_url=str(payload.get("base_url") or f"http://{self.host}:{self.port}"),
                    headless=bool(payload.get("headless", True)),
                    allow_business_mutation=bool(payload.get("allow_business_mutation")),
                    allow_final_submit=bool(payload.get("allow_final_submit")),
                )
            except ValueError as exc:
                return self.error_response(str(exc), 400)
            append_audit(self.workspace, "web_rpa_repair_apply_and_retry", {
                "task_id": result.get("task", {}).get("task_id"),
                "status": result.get("status"),
                "runner": result.get("runner"),
                "template_id": result.get("template_id"),
                "repair_proposal_applied": result.get("repair_proposal_applied"),
            })
            return self.json_response({"status": "ok", "result": result})
        if route == "/api/web-rpa/run/playwright-batch":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
            steps = payload.get("steps") if isinstance(payload.get("steps"), list) else []
            template_id = str(payload.get("template_id") or "web_form_fill").strip()
            account_manager = AccountManager(self.workspace)
            account = account_manager.select_account(str(payload.get("account_id") or ""))
            storage_state_path = account_manager.session_paths(str(account.get("account_id") or ""))["storage_state_path"] if account else None
            result = PlaywrightTemplateRunner().run_real_batch(
                template_id,
                [row for row in rows if isinstance(row, dict)],
                steps_override=steps or None,
                key_field=str(payload.get("key_field") or ""),
                evidence_root=self.workspace / "reports" / "web_rpa_real",
                base_url=str(payload.get("base_url") or f"http://{self.host}:{self.port}"),
                headless=bool(payload.get("headless", True)),
                allow_business_mutation=bool(payload.get("allow_business_mutation")),
                allow_final_submit=bool(payload.get("allow_final_submit")),
                result_source_path=str(payload.get("result_source_path") or ""),
                result_output_dir=self.workspace / "web_rpa_results",
                storage_state_path=storage_state_path,
            )
            if account and any("login_required" in (item.get("runtime_risk") or {}).get("types", []) for item in result.get("results", []) if isinstance(item, dict)):
                account = account_manager.mark_session_expired(str(account.get("account_id")), reason="login_required")
            append_audit(self.workspace, "web_rpa_playwright_batch", {
                "total": result.get("total"),
                "success": result.get("success"),
                "manual_review": result.get("manual_review"),
                "runner": result.get("runner"),
                "template_id": result.get("template_id"),
                "result_table": result.get("result_table"),
            })
            result["account"] = account
            return self.json_response(result)
        if route == "/api/web-rpa/run/datasource-queue":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            datasource = payload.get("datasource") if isinstance(payload.get("datasource"), dict) else {}
            if not datasource:
                return self.error_response("datasource is required", 400)
            config = DataSourceConfig.from_dict(datasource)
            errors = validate_datasource_config(config)
            if errors:
                return self.error_response("; ".join(errors), 400)
            steps = payload.get("steps") if isinstance(payload.get("steps"), list) else []
            template_id = str(payload.get("template_id") or "web_form_fill").strip()
            account_manager = AccountManager(self.workspace)
            account = account_manager.select_account(str(payload.get("account_id") or ""))
            storage_state_path = account_manager.session_paths(str(account.get("account_id") or ""))["storage_state_path"] if account else None
            result = PlaywrightTemplateRunner().run_data_source_queue(
                template_id,
                config.__dict__,
                steps_override=steps or None,
                key_field=str(payload.get("key_field") or config.unique_key_field),
                evidence_root=self.workspace / "reports" / "web_rpa_real",
                base_url=str(payload.get("base_url") or f"http://{self.host}:{self.port}"),
                headless=bool(payload.get("headless", True)),
                allow_business_mutation=bool(payload.get("allow_business_mutation")),
                allow_final_submit=bool(payload.get("allow_final_submit")),
                checkpoint_path=self.workspace / "web_rpa_queue" / "checkpoint.json",
                limit=int(payload.get("limit") or 0) or None,
                storage_state_path=storage_state_path,
            )
            if account and any("login_required" in (item.get("runtime_risk") or {}).get("types", []) for item in result.get("results", []) if isinstance(item, dict)):
                account = account_manager.mark_session_expired(str(account.get("account_id")), reason="login_required")
            append_audit(self.workspace, "web_rpa_datasource_queue", {
                "source_type": config.source_type,
                "template_id": template_id,
                "total": result.get("total"),
                "success": result.get("success"),
                "manual_review": result.get("manual_review"),
                "failure": result.get("failure"),
            })
            result["account"] = account
            return self.json_response(result)
        if route == "/api/web-rpa/writeback/test":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
            safe_rows = [row for row in rows if isinstance(row, dict)]
            if not safe_rows:
                return self.error_response("writeback rows are required", 400)
            out_dir = self.workspace / "web_rpa_results"
            out_dir.mkdir(parents=True, exist_ok=True)
            out_path = out_dir / f"writeback_test_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
            out_path.write_text("\ufeff" + rows_to_csv(safe_rows), encoding="utf-8")
            if not out_path.exists() or out_path.stat().st_size <= 3:
                return self.error_response("writeback file was not created", 500)
            append_audit(self.workspace, "web_rpa_writeback_test", {"path": str(out_path), "rows": len(safe_rows)})
            return self.json_response({"status": "ok", "path": str(out_path), "rows": len(safe_rows)})
        if route == "/api/web-rpa/flow/export":
            template_id = str(payload.get("template_id") or "web_form_fill")
            steps = [normalize_console_step(step) for step in (payload.get("steps") if isinstance(payload.get("steps"), list) else [])]
            if not steps:
                try:
                    steps = PlaywrightTemplateRunner().compile_template(template_id)["steps"]
                except KeyError as exc:
                    return self.error_response(str(exc), 400)
            flow = {
                "schema_version": "web_rpa_flow/v1",
                "flow_id": payload.get("flow_id") or f"flow_{uuid.uuid4().hex[:8]}",
                "name": payload.get("name") or "Web RPA Flow",
                "runner": "PlaywrightTemplateRunner",
                "template_id": template_id,
                "dry_run_default": True,
                "allow_final_submit": False,
                "allow_business_mutation": False,
                "data_source": payload.get("data_source") or {},
                "steps": steps,
            }
            return self.json_response({"status": "ok", "flow": flow, "json": dumps_json(flow)})
        if route == "/api/recording/external/start":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            target_url = str(payload.get("url") or "").strip() or "about:blank"
            if target_url.startswith("/"):
                target_url = f"http://{self.host}:{self.port}{target_url}"
            session_id = f"rec-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}"
            session_dir = _recording_session_dir(self.workspace, session_id)
            session_dir.mkdir(parents=True, exist_ok=True)
            manager = AccountManager(self.workspace)
            requested_account_id = str(payload.get("account_id") or "").strip()
            account = manager.select_account(requested_account_id) if requested_account_id else {}
            account_id = str(account.get("account_id") or "")
            session_paths = manager.session_paths(account_id) if account_id else {}
            helper = PACKAGE_DIR / "external_recorder_worker.py"
            worker_cmd = [sys.executable, "--external-recorder-worker"] if getattr(sys, "frozen", False) else [sys.executable, str(helper)]
            _write_json_file(session_dir / "state.json", {
                "status": "starting",
                "url": target_url,
                "title": "",
                "event_count": 0,
                "account_id": account_id,
                "session_saved": False,
                "updated_at": _now_text(),
            })
            worker_args = [
                *worker_cmd,
                "--session-dir",
                str(session_dir),
                "--url",
                target_url,
                "--account-id",
                account_id,
            ]
            if session_paths:
                worker_args.extend(["--profile-dir", str(session_paths["profile_dir"]), "--storage-state", str(session_paths["storage_state_path"])])
            process = subprocess.Popen(
                worker_args,
                cwd=str(PACKAGE_DIR),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                shell=False,
            )
            _RECORDING_PROCESSES[session_id] = process
            append_audit(self.workspace, "external_recording_started", {"session_id": session_id, "url": target_url, "account_id": account_id})
            return self.json_response({
                "status": "ok",
                "session_id": session_id,
                "mode": "external",
                "target_url": target_url,
                "pid": process.pid,
                "account_id": account_id,
                "account": account,
            })
        if route == "/api/recording/external/stop":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            session_id = str(payload.get("session_id") or "")
            if not session_id:
                return self.error_response("session_id is required", 400)
            session_dir = _recording_session_dir(self.workspace, session_id)
            if not session_dir.exists():
                return self.error_response("Recording session not found", 404)
            (session_dir / "stop").write_text(_now_text(), encoding="utf-8")
            process = _RECORDING_PROCESSES.get(session_id)
            if process and process.poll() is None:
                try:
                    process.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)
            _RECORDING_PROCESSES.pop(session_id, None)
            state = _read_recording_state(session_dir)
            if state.get("status") not in {"failed", "stopped"}:
                state["status"] = "stopped"
                _write_json_file(session_dir / "state.json", state)
            account_id = str(state.get("account_id") or "")
            if account_id:
                manager = AccountManager(self.workspace)
                paths = manager.session_paths(account_id)
                if bool(state.get("session_saved")) or paths["storage_state_path"].exists():
                    account = manager.update_session(account_id, session_status="ready", storage_state_path=str(paths["storage_state_path"]))
                else:
                    account = manager.update_session(account_id, session_status="unknown")
            else:
                account = {}
            append_audit(self.workspace, "external_recording_stopped", {"session_id": session_id})
            return self.json_response({
                "status": "ok",
                "session_id": session_id,
                "recording": state,
                "events": _read_recording_events(session_dir),
                "account": account,
            })
        if route == "/api/android/connect":
            target = str(payload.get("target") or "").strip()
            if not target:
                return self.error_response("target is required", 400)
            _safe_adb_serial(target)
            completed = _run_adb(["connect", target], timeout=10)
            devices = _parse_adb_devices((_run_adb(["devices", "-l"], timeout=8).stdout or ""))
            return self.json_response({
                "status": "ok",
                "target": target,
                "stdout": completed.stdout or "",
                "stderr": completed.stderr or "",
                "devices": devices,
            })
        if route == "/api/android/calibration/auto":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            serial = _safe_adb_serial(str(payload.get("serial") or ""))
            return self.json_response(_build_android_auto_calibration(self.workspace, serial))
        if route == "/api/android/calibration/save":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            serial = _safe_adb_serial(str(payload.get("serial") or ""))
            calibration = payload.get("calibration") if isinstance(payload.get("calibration"), dict) else {}
            return self.json_response(_write_android_calibration(self.workspace, serial, calibration))
        if route == "/api/android/listener/start":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            serial = _safe_adb_serial(str(payload.get("serial") or ""))
            return self.json_response(_start_android_touch_listener(self.workspace, serial))
        if route == "/api/android/listener/stop":
            session_id = str(payload.get("session_id") or "")
            return self.json_response(_stop_android_touch_listener(session_id))
        if route == "/api/android/mirror/start":
            serial = _safe_adb_serial(str(payload.get("serial") or ""))
            try:
                return self.json_response(_start_android_mirror_process(self.workspace, serial, record=False))
            except Exception as exc:
                return self.error_response(f"Android live mirror failed: {exc}", 500)
        if route == "/api/android/mirror/record/start":
            serial = _safe_adb_serial(str(payload.get("serial") or ""))
            try:
                return self.json_response(_start_android_mirror_process(self.workspace, serial, record=True))
            except Exception as exc:
                return self.error_response(f"Android screen recording failed: {exc}", 500)
        if route == "/api/android/mirror/stop":
            session_id = str(payload.get("session_id") or "all")
            return self.json_response(_stop_android_mirror_process(session_id))
        if route == "/api/android/mirror/record/stop":
            session_id = str(payload.get("session_id") or "")
            return self.json_response(_stop_android_mirror_process(session_id))
        if route == "/api/android/point-step":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            serial = _safe_adb_serial(str(payload.get("serial") or ""))
            x = _safe_int(payload.get("x"), 0)
            y = _safe_int(payload.get("y"), 0)
            raw = payload.get("raw") if isinstance(payload.get("raw"), dict) else {}
            ui_xml = str(payload.get("ui_xml") or "")
            step = _build_android_point_step(serial, x, y, source="android-device-touch", raw=raw, ui_xml=ui_xml)
            return self.json_response({"status": "ok", "serial": serial, "x": x, "y": y, "step": step})
        if route == "/api/android/appium/dry-run":
            serial = _safe_adb_serial(str(payload.get("serial") or ""))
            steps = payload.get("steps") if isinstance(payload.get("steps"), list) else []
            return self.json_response(_run_appium_dry_run(serial, steps))
        if route == "/api/android/replay":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            serial = _safe_adb_serial(str(payload.get("serial") or ""))
            steps = payload.get("steps") if isinstance(payload.get("steps"), list) else []
            return self.json_response(_replay_android_steps(serial, steps))
        if route == "/api/rpa/results/writeback":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            return self.json_response(_write_rpa_result(self.workspace, payload))
        if route == "/api/failure-packs/archive":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            return self.json_response(_archive_failure_pack(self.workspace, payload))
        if route == "/api/android/action":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            serial = _safe_adb_serial(str(payload.get("serial") or ""))
            action = str(payload.get("action") or "tap")
            if action == "tap":
                x = _safe_int(payload.get("x"), 0)
                y = _safe_int(payload.get("y"), 0)
                node = None
                locator = None
                try:
                    xml = _dump_android_uiautomator_xml(serial)
                    node = _select_android_node_at_point(xml, x, y)
                    locator = _android_locator_for_node(node)
                except RuntimeError:
                    node = None
                    locator = None
                completed = _run_adb(["-s", serial, "shell", "input", "tap", str(x), str(y)], timeout=8)
                step = {
                    "id": f"android-{uuid.uuid4().hex[:8]}",
                    "type": "android_tap",
                    "target": f"{x},{y}",
                    "val": "",
                    "dataField": "",
                    "note": f"ADB tap {x},{y}" + (f" · {locator['label']}" if locator else ""),
                    "locator": locator,
                    "node": node,
                }
            elif action == "text":
                text = str(payload.get("text") or "")
                safe_text = text.replace(" ", "%s")
                completed = _run_adb(["-s", serial, "shell", "input", "text", safe_text], timeout=8)
                step = {
                    "id": f"android-{uuid.uuid4().hex[:8]}",
                    "type": "android_text",
                    "target": "focused",
                    "val": text,
                    "dataField": "",
                    "note": "ADB input text",
                }
            elif action == "back":
                completed = _run_adb(["-s", serial, "shell", "input", "keyevent", "4"], timeout=8)
                step = {
                    "id": f"android-{uuid.uuid4().hex[:8]}",
                    "type": "android_back",
                    "target": "KEYCODE_BACK",
                    "val": "",
                    "dataField": "",
                    "note": "ADB back",
                }
            elif action == "swipe":
                x1 = _safe_int(payload.get("x1"), 540)
                y1 = _safe_int(payload.get("y1"), 1500)
                x2 = _safe_int(payload.get("x2"), 540)
                y2 = _safe_int(payload.get("y2"), 500)
                duration = _safe_int(payload.get("duration"), 500)
                completed = _run_adb(["-s", serial, "shell", "input", "swipe", str(x1), str(y1), str(x2), str(y2), str(duration)], timeout=8)
                step = {
                    "id": f"android-{uuid.uuid4().hex[:8]}",
                    "type": "android_swipe",
                    "target": f"{x1},{y1},{x2},{y2}",
                    "val": str(duration),
                    "dataField": "",
                    "note": f"ADB swipe {x1},{y1}->{x2},{y2}",
                }
            elif action == "long_press":
                x = _safe_int(payload.get("x"), 540)
                y = _safe_int(payload.get("y"), 960)
                duration = _safe_int(payload.get("duration"), 900)
                completed = _run_adb(["-s", serial, "shell", "input", "swipe", str(x), str(y), str(x), str(y), str(duration)], timeout=8)
                step = {
                    "id": f"android-{uuid.uuid4().hex[:8]}",
                    "type": "android_long_press",
                    "target": f"{x},{y}",
                    "val": str(duration),
                    "dataField": "",
                    "note": f"ADB long press {x},{y}",
                }
            else:
                return self.error_response("Unsupported Android action", 400)
            if completed.returncode != 0:
                return self.error_response(f"ADB action failed: {completed.stderr}", 500)
            return self.json_response({
                "status": "ok",
                "serial": serial,
                "action": action,
                "step": step,
                "stdout": completed.stdout or "",
                "stderr": completed.stderr or "",
            })
        if route == "/api/import-report":
            result = import_report(self.workspace, payload.get("path", ""), readonly=self.readonly)
            return self.json_response({"status": "ok", **result})
        if route == "/api/ops/state":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            current_state = load_ops_state(self.workspace)
            current_state["settings"].update(payload.get("settings") if isinstance(payload.get("settings"), dict) else {})
            if isinstance(payload.get("flows"), list):
                current_state["flows"] = payload["flows"]
                _invalidate_remote_ready_on_config_change(load_ops_state(self.workspace), current_state)
            if isinstance(payload.get("tickets"), list):
                current_state["tickets"] = payload["tickets"]
            if isinstance(payload.get("runs"), list):
                current_state["runs"] = payload["runs"]
            if isinstance(payload.get("queue"), list):
                current_state["queue"] = payload["queue"]
            if isinstance(payload.get("versions"), list):
                current_state["versions"] = payload["versions"]
            if isinstance(payload.get("version_restores"), list):
                current_state["version_restores"] = payload["version_restores"]
            if isinstance(payload.get("accounts"), list):
                current_state["accounts"] = payload["accounts"]
            state = save_ops_state(self.workspace, current_state)
            append_audit(self.workspace, "ops_state_saved", {"flows": len(state["flows"]), "tickets": len(state["tickets"])})
            return self.json_response({"status": "ok", **state})
        if route == "/api/ops/remote/check":
            result = check_ops_remote_target(self.workspace, payload)
            flow_payload = payload.get("flow") if isinstance(payload.get("flow"), dict) else payload
            if result.get("remote"):
                record = _write_remote_check(self.workspace, flow_payload, result)
                result["remote_ready"] = bool(record.get("ready"))
                result["remote_checked_at"] = record.get("checked_at", "")
                result["remote_check_hash"] = record.get("config_hash", "")
            append_audit(self.workspace, "ops_remote_check", {
                "remote": result.get("remote"),
                "remote_host": result.get("remote_host"),
                "ready": result.get("ready"),
            })
            return self.json_response(result)
        if route.startswith("/api/ops/flows/") and route.endswith("/enqueue"):
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            flow_id = route.removeprefix("/api/ops/flows/").removesuffix("/enqueue")
            state_for_guard = load_ops_state(self.workspace)
            _, flow_for_guard = _find_flow(state_for_guard, flow_id)
            lan_reject = self._reject_lan_raw_command_flow(flow_for_guard)
            if lan_reject:
                return lan_reject
            try:
                task = enqueue_ops_flow(
                    self.workspace,
                    flow_id,
                    trigger=str(payload.get("trigger") or "manual"),
                    priority=str(payload.get("priority") or "normal"),
                )
            except ValueError as exc:
                return self.error_response(str(exc), 409)
            append_audit(self.workspace, "ops_flow_enqueued", {"flow_id": flow_id, "task_id": task["task_id"]})
            return self.json_response({"status": "ok", "task": task})
        if route.startswith("/api/ops/flows/") and route.endswith("/version"):
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            flow_id = route.removeprefix("/api/ops/flows/").removesuffix("/version")
            version = create_flow_version(self.workspace, flow_id, note=str(payload.get("note") or "manual snapshot"))
            append_audit(self.workspace, "ops_flow_version_created", {"flow_id": flow_id, "version_id": version["version_id"]})
            return self.json_response({"status": "ok", "version": version})
        if route.startswith("/api/ops/flows/") and route.endswith("/run"):
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            flow_id = route.removeprefix("/api/ops/flows/").removesuffix("/run")
            state_for_guard = load_ops_state(self.workspace)
            _, flow_for_guard = _find_flow(state_for_guard, flow_id)
            lan_reject = self._reject_lan_raw_command_flow(flow_for_guard)
            if lan_reject:
                return lan_reject
            try:
                result = run_ops_flow(self.workspace, flow_id)
            except ValueError as exc:
                return self.error_response(str(exc), 409)
            append_audit(self.workspace, "ops_flow_run", {"flow_id": flow_id, "run_id": result["run"]["run_id"], "status": result["run"]["status"]})
            return self.json_response(result)
        if route == "/api/ops/queue/process":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            if self.allow_lan:
                state_for_guard = load_ops_state(self.workspace)
                queued_flow_ids = {str(item.get("flow_id") or "") for item in state_for_guard["queue"] if item.get("status") == "queued"}
                for flow in state_for_guard["flows"]:
                    if str(flow.get("id") or flow.get("name")) in queued_flow_ids:
                        lan_reject = self._reject_lan_raw_command_flow(flow)
                        if lan_reject:
                            return lan_reject
            result = process_ops_queue(self.workspace, limit=_safe_int(payload.get("limit"), 1))
            append_audit(self.workspace, "ops_queue_processed", {"processed": result["processed"]})
            return self.json_response(result)
        if route.startswith("/api/ops/queue/") and route.endswith("/pause"):
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            task_id = route.removeprefix("/api/ops/queue/").removesuffix("/pause")
            task = pause_queue_task(self.workspace, task_id)
            return self.json_response({"status": "ok", "task": task})
        if route.startswith("/api/ops/queue/") and route.endswith("/resume"):
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            task_id = route.removeprefix("/api/ops/queue/").removesuffix("/resume")
            task = resume_queue_task(self.workspace, task_id)
            return self.json_response({"status": "ok", "task": task})
        if route.startswith("/api/ops/queue/") and route.endswith("/cancel"):
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            task_id = route.removeprefix("/api/ops/queue/").removesuffix("/cancel")
            task = cancel_queue_task(self.workspace, task_id, reason=str(payload.get("reason") or "canceled by user"))
            return self.json_response({"status": "ok", "task": task})
        if route == "/api/ops/schedule/tick":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            if self.allow_lan:
                state_for_guard = load_ops_state(self.workspace)
                if any(_flow_uses_raw_command(flow) for flow in state_for_guard["flows"]):
                    return self.error_response("Scheduled raw command execution is disabled when allow_lan is enabled", 403)
            result = schedule_due_flows(self.workspace, now=payload.get("now"))
            append_audit(self.workspace, "ops_schedule_tick", {"queued": result["queued"]})
            return self.json_response(result)
        if route.startswith("/api/ops/versions/") and route.endswith("/restore"):
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            version_id = route.removeprefix("/api/ops/versions/").removesuffix("/restore")
            result = restore_flow_version(self.workspace, version_id)
            append_audit(self.workspace, "ops_flow_version_restored", {"version_id": version_id, "flow_id": result["restore"]["flow_id"]})
            return self.json_response(result)
        if route == "/api/ops/worker/start":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            if self.allow_lan:
                state_for_guard = load_ops_state(self.workspace)
                if any(_flow_uses_raw_command(flow) for flow in state_for_guard["flows"]):
                    return self.error_response("Worker raw command execution is disabled when allow_lan is enabled", 403)
            worker = start_ops_worker(
                self.workspace,
                interval_seconds=float(payload.get("interval_seconds") or 5),
                limit_per_tick=_safe_int(payload.get("limit_per_tick"), 1),
            )
            return self.json_response({"status": "ok", "worker": worker, "workers": list_ops_workers()})
        if route == "/api/ops/worker/stop":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            worker = stop_ops_worker(str(payload.get("worker_id") or ""))
            return self.json_response({"status": "ok", "worker": worker, "workers": list_ops_workers()})
        if route == "/api/ops/feishu-base/sync":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            result = sync_feishu_base(self.workspace)
            append_audit(self.workspace, "ops_feishu_base_sync_payload", {"records": result["records"]})
            return self.json_response(result)
        if route == "/api/ops/feishu/test":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            webhook_url = str(payload.get("webhook_url") or "")
            result = _send_feishu_webhook(webhook_url, "RPA 受控运维平台飞书通知测试")
            if not result.get("sent"):
                return self.error_response(str(result.get("reason") or "Webhook did not confirm delivery"), 409)
            return self.json_response({"status": "ok", "result": result})
        if route == "/api/ops/tickets/notify":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            ticket = payload.get("ticket") if isinstance(payload.get("ticket"), dict) else {}
            try:
                result = notify_ticket_via_feishu(self.workspace, ticket)
            except ValueError as exc:
                return self.error_response(str(exc), 409)
            append_audit(self.workspace, "ops_ticket_notified", {"ticket_id": ticket.get("id"), "status": ticket.get("status")})
            return self.json_response({"status": "ok", "result": result})
        if route == "/api/ops/feishu/connection-test":
            if self.readonly:
                return self.error_response("Console is read-only", 409)
            result = test_feishu_bitable_connection(payload)
            return self.json_response({"status": "ok", "result": result})
        if route == "/api/materials/parse":
            import io
            import zipfile as _zipfile

            _SAFE_TEXT_EXTS = {".log", ".txt", ".json", ".har", ".py", ".js", ".ts", ".csv", ".trace"}
            _MAX_FILES = 20
            _MAX_EACH = 51200   # 50 KB per file
            _MAX_TOTAL = 204800  # 200 KB total text

            def _parse_zip(decoded_bytes: bytes) -> str:
                try:
                    with _zipfile.ZipFile(io.BytesIO(decoded_bytes)) as zf:
                        namelist = zf.namelist()
                        # Path traversal protection
                        for n in namelist:
                            if ".." in n or n.startswith("/") or n.startswith("\\"):
                                return f"ZIP 安全检查失败：包含危险路径 '{n}'，已拒绝解析。"
                        text_entries = [
                            n for n in namelist
                            if Path(n).suffix.lower() in _SAFE_TEXT_EXTS
                            and n.count("/") + n.count("\\") <= 3
                        ][:_MAX_FILES]
                        out = f"ZIP 包含 {len(namelist)} 个文件，提取 {len(text_entries)} 个文本文件：\n"
                        for fn in namelist[:15]:
                            out += f"  - {fn}\n"
                        if len(namelist) > 15:
                            out += f"  ... 以及其他 {len(namelist) - 15} 个文件\n"
                        total = 0
                        if text_entries:
                            out += "\n[提取内部日志证据]:\n"
                            for log_name in text_entries:
                                if total >= _MAX_TOTAL:
                                    break
                                try:
                                    with zf.open(log_name) as lf:
                                        chunk = lf.read(min(_MAX_EACH, _MAX_TOTAL - total))
                                        text = chunk.decode("utf-8", errors="ignore")
                                        total += len(text)
                                        out += f"--- {log_name} ---\n{text}\n"
                                except Exception:
                                    pass
                        return out
                except _zipfile.BadZipFile:
                    return "ZIP 文件损坏，无法解析。"

            def _parse_xlsx(decoded_bytes: bytes) -> str:
                try:
                    import openpyxl
                    wb = openpyxl.load_workbook(io.BytesIO(decoded_bytes), read_only=True)
                    sheets = wb.sheetnames
                    out = f"Excel 包含 {len(sheets)} 个 Sheet：\n"
                    for sheet_name in sheets:
                        ws = wb[sheet_name]
                        rows = []
                        for row in ws.iter_rows(max_row=5, values_only=True):
                            rows.append([str(v) if v is not None else "" for v in row])
                        if rows:
                            header = ", ".join(c for c in rows[0] if c)
                            out += f"- {sheet_name}：{header}\n"
                            if len(rows) > 1:
                                for r in rows[1:]:
                                    if any(c for c in r):
                                        out += f"    样例行：{', '.join(r)}\n"
                    return out
                except Exception as e:
                    return f"Excel 解析失败: {e}"

            def _parse_image(decoded_bytes: bytes, name: str) -> tuple[str, str]:
                """Returns (parser_name, preview). Uses PaddleOCR if available, else PIL metadata."""
                import importlib.util

                def _extract_ocr_texts(obj: Any) -> list[str]:
                    texts: list[str] = []
                    if obj is None:
                        return texts
                    if isinstance(obj, dict):
                        for key in ("rec_text", "text"):
                            value = obj.get(key)
                            if isinstance(value, str) and value.strip():
                                texts.append(value.strip())
                        value = obj.get("rec_texts")
                        if isinstance(value, list):
                            texts.extend(str(item).strip() for item in value if str(item).strip())
                        for value in obj.values():
                            if isinstance(value, (dict, list, tuple)):
                                texts.extend(_extract_ocr_texts(value))
                        return texts
                    if isinstance(obj, (list, tuple)):
                        if len(obj) >= 2 and isinstance(obj[1], (list, tuple)) and obj[1] and isinstance(obj[1][0], str):
                            texts.append(obj[1][0].strip())
                        for item in obj:
                            if isinstance(item, (dict, list, tuple)):
                                texts.extend(_extract_ocr_texts(item))
                        return texts
                    return texts

                def _create_paddleocr(PaddleOCR: Any) -> Any:
                    for kwargs in (
                        {"use_textline_orientation": True, "lang": "ch"},
                        {"use_angle_cls": True, "lang": "ch"},
                        {"lang": "ch"},
                    ):
                        try:
                            return PaddleOCR(**kwargs)
                        except Exception:
                            continue
                    return PaddleOCR()

                img_info = ""
                try:
                    from PIL import Image
                    img = Image.open(io.BytesIO(decoded_bytes))
                    img_info = f"图片属性: {img.format} 格式, 分辨率 {img.width}x{img.height}。\n"
                except Exception as e:
                    img_info = f"图片元数据解析失败: {e}\n"

                internal_ocr_error = ""
                if importlib.util.find_spec("paddleocr") and importlib.util.find_spec("paddle"):
                    try:
                        np = importlib.import_module("numpy")
                        _PILImage = importlib.import_module("PIL.Image")
                        PaddleOCR = importlib.import_module("paddleocr").PaddleOCR
                        _img = _PILImage.open(io.BytesIO(decoded_bytes)).convert("RGB")
                        img_array = np.array(_img)
                        ocr = _create_paddleocr(PaddleOCR)
                        try:
                            result = ocr.ocr(img_array)
                        except TypeError:
                            result = ocr.ocr(img_array, cls=True)
                        texts = _extract_ocr_texts(result)
                        ocr_text = "\n".join(texts) if texts else "(图片中未识别到文字)"
                        return "paddleocr", img_info + f"OCR 识别文字（PaddleOCR）：\n{ocr_text}"
                    except Exception as ocr_err:
                        internal_ocr_error = f"内置/当前 Python PaddleOCR 运行异常: {ocr_err}"

                external_python = _find_ocr_python()
                if external_python:
                    tmp_dir = self.workspace / "tmp_material_ocr"
                    tmp_dir.mkdir(parents=True, exist_ok=True)
                    tmp_image = tmp_dir / f"{uuid.uuid4().hex}{Path(name).suffix.lower() or '.png'}"
                    tmp_image.write_bytes(decoded_bytes)
                    external_code = r"""
import json
import sys
from pathlib import Path

def extract_texts(obj):
    texts = []
    if obj is None:
        return texts
    if isinstance(obj, dict):
        for key in ("rec_text", "text"):
            value = obj.get(key)
            if isinstance(value, str) and value.strip():
                texts.append(value.strip())
        value = obj.get("rec_texts")
        if isinstance(value, list):
            texts.extend(str(item).strip() for item in value if str(item).strip())
        for value in obj.values():
            if isinstance(value, (dict, list, tuple)):
                texts.extend(extract_texts(value))
        return texts
    if isinstance(obj, (list, tuple)):
        if len(obj) >= 2 and isinstance(obj[1], (list, tuple)) and obj[1] and isinstance(obj[1][0], str):
            texts.append(obj[1][0].strip())
        for item in obj:
            if isinstance(item, (dict, list, tuple)):
                texts.extend(extract_texts(item))
        return texts
    return texts

def create_ocr(PaddleOCR):
    for kwargs in (
        {"use_textline_orientation": True, "lang": "ch"},
        {"use_angle_cls": True, "lang": "ch"},
        {"lang": "ch"},
    ):
        try:
            return PaddleOCR(**kwargs)
        except Exception:
            pass
    return PaddleOCR()

path = Path(sys.argv[1])
try:
    import numpy as np
    from PIL import Image
    from paddleocr import PaddleOCR

    img = Image.open(path).convert("RGB")
    ocr = create_ocr(PaddleOCR)
    try:
        result = ocr.ocr(np.array(img))
    except TypeError:
        result = ocr.ocr(np.array(img), cls=True)
    texts = extract_texts(result)
    print(json.dumps({"ok": True, "texts": texts}, ensure_ascii=False))
except Exception as exc:
    print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
    sys.exit(2)
"""
                    try:
                        proc = subprocess.run(
                            [external_python, "-c", external_code, str(tmp_image)],
                            capture_output=True,
                            text=True,
                            timeout=45,
                        )
                        if proc.stdout.strip():
                            external_result = json.loads(proc.stdout.strip().splitlines()[-1])
                            if external_result.get("ok"):
                                texts = external_result.get("texts") or []
                                ocr_text = "\n".join(texts) if texts else "(图片中未识别到文字)"
                                return "paddleocr-external", img_info + f"OCR 识别文字（系统 Python PaddleOCR）：\n{ocr_text}"
                            if external_result.get("error"):
                                external_error = f"系统 Python PaddleOCR 运行异常: {external_result.get('error')}"
                                combined_error = "\n".join(x for x in (internal_ocr_error, external_error) if x)
                                return "ocr-error", img_info + f"{combined_error}（已降级为元数据模式）"
                    except Exception as external_err:
                        external_error = f"系统 Python OCR 调用异常: {external_err}"
                        combined_error = "\n".join(x for x in (internal_ocr_error, external_error) if x)
                        return "ocr-error", img_info + f"{combined_error}（已降级为元数据模式）"
                    finally:
                        tmp_image.unlink(missing_ok=True)

                # Graceful fallback: filename-keyword simulated OCR hint
                name_lower = name.lower()
                hint = "（OCR 未安装，图片降级为元数据模式）"
                if internal_ocr_error:
                    hint = internal_ocr_error + "\n" + hint
                if "captcha" in name_lower or "verify" in name_lower:
                    hint += "\n文件名提示：疑似验证码截图"
                elif "timeout" in name_lower or "error" in name_lower:
                    hint += "\n文件名提示：疑似报错截图"
                return "ocr-unavailable", img_info + hint

            materials = payload.get("materials", [])
            parsed_materials = []
            for mat in materials:
                name = mat.get("name", "")
                ext = mat.get("ext", "").lower()
                content_base64 = mat.get("contentBase64", "")
                try:
                    decoded = base64.b64decode(content_base64)
                except Exception as e:
                    parsed_materials.append({
                        "name": name, "ext": ext, "type": "unknown",
                        "parser": "error", "contentPreview": f"解码失败: {e}"
                    })
                    continue
                mtype, parser_name, preview = "document", "binary", ""
                try:
                    if ext in _SAFE_TEXT_EXTS:
                        mtype, parser_name = "log", "text"
                        preview = decoded[:_MAX_EACH].decode("utf-8", errors="ignore")
                    elif ext in (".png", ".jpg", ".jpeg"):
                        mtype = "image"
                        parser_name, preview = _parse_image(decoded, name)
                    elif ext == ".zip":
                        mtype, parser_name = "archive", "zip"
                        preview = _parse_zip(decoded)
                    elif ext == ".xlsx":
                        mtype, parser_name = "spreadsheet", "xlsx"
                        preview = _parse_xlsx(decoded)
                    else:
                        preview = f"不支持解析的文件类型 ({ext})，已记录元数据。字节大小: {len(decoded)}"
                except Exception as parse_err:
                    preview = f"解析器异常: {parse_err}"
                parsed_materials.append({
                    "name": name, "ext": ext, "type": mtype,
                    "parser": parser_name, "contentPreview": preview
                })
            return self.json_response({"status": "ok", "materials": parsed_materials})

        if route == "/api/select-folder":
            import tkinter as tk
            from tkinter import filedialog
            try:
                root = tk.Tk()
                root.withdraw()
                root.attributes("-topmost", True)
                folder_path = filedialog.askdirectory(title="选择诊断报告文件夹")
                root.destroy()
                return self.json_response({"status": "ok", "path": folder_path})
            except Exception as e:
                return self.error_response(f"打开文件夹选择器失败: {e}", 500)
        if route.startswith("/api/report/") and route.endswith("/delete"):
            report_id = route.removeprefix("/api/report/").removesuffix("/delete")
            report_dir = safe_join(self.workspace, "reports", report_id)
            if report_dir.exists() and report_dir.is_dir():
                shutil.rmtree(report_dir)
                return self.json_response({"status": "ok"})
            return self.error_response("Report not found", 404)
        if route == "/api/export/share-pack":
            report_id = payload.get("report_id", "")
            report_dir = safe_join(self.workspace, "reports", report_id)
            report = read_console_report(report_dir)
            append_audit(self.workspace, "export_share_pack_preview", {"report_id": report_id})
            return self.json_response(
                {
                    "status": "ok",
                    "shareable": True,
                    "raw_hidden_by_default": True,
                    "report": report,
                }
            )
        if route.startswith("/api/actions/"):
            return self.json_response(
                {
                    "status": "blocked",
                    "reason": "The v3.7 console exposes read-only action previews by default. Run CLI commands explicitly in your terminal.",
                },
                status=409,
            )
        return self.error_response("Not found", 404)

    def _worker_token(self, headers: dict[str, str]) -> str:
        authorization = self._header_value(headers, "Authorization").strip()
        scheme, separator, token = authorization.partition(" ")
        if not separator or scheme.lower() != "bearer" or not token.strip():
            raise WorkerProtocolError("A Worker bearer token is required", status=403)
        return token.strip()

    def _handle_worker_post(
        self,
        route: str,
        headers: dict[str, str],
        body: bytes,
    ) -> tuple[int, dict[str, str], bytes]:
        if len(body) > 2 * 1024 * 1024:
            raise WorkerProtocolError("Worker request body exceeds 2 MiB", status=413)
        content_type = self._header_value(headers, "Content-Type").lower()
        if body and "application/json" not in content_type:
            raise WorkerProtocolError("Worker API writes must use application/json", status=415)
        try:
            payload = json.loads(body.decode("utf-8") or "{}")
        except json.JSONDecodeError as exc:
            raise WorkerProtocolError("Worker request body is not valid JSON") from exc
        if route == "/api/worker/v1/register":
            result = self.lan_workers.register_worker(str(payload.get("pairing_code") or ""), payload)
            append_audit(self.workspace, "lan_worker_registered", {
                "worker_id": result["worker_id"],
                "name": str(payload.get("name") or "")[:120],
            })
            return self.json_response({"status": "ok", **result})
        token = self._worker_token(headers)
        if route == "/api/worker/v1/heartbeat":
            return self.json_response({"status": "ok", "worker": self.lan_workers.heartbeat(token, payload)})
        if route == "/api/worker/v1/leases/acquire":
            result = self.lan_workers.acquire_lease(token, ttl_seconds=int(payload.get("ttl_seconds") or 30))
            return self.json_response({"status": "ok", **result})
        prefix = "/api/worker/v1/leases/"
        if not route.startswith(prefix):
            return self.error_response("Not found", 404)
        suffixes = ("/renew", "/logs", "/checkpoint", "/evidence/manifest", "/evidence/chunk", "/complete")
        suffix = next((item for item in suffixes if route.endswith(item)), "")
        if not suffix:
            return self.error_response("Not found", 404)
        lease_id = route.removeprefix(prefix).removesuffix(suffix)
        fence_token = int(payload.get("fence_token") or 0)
        if suffix == "/renew":
            result = self.lan_workers.renew_lease(
                token,
                lease_id,
                fence_token,
                ttl_seconds=int(payload.get("ttl_seconds") or 30),
            )
            return self.json_response({"status": "ok", "lease": result})
        if suffix == "/logs":
            entries = payload.get("entries") if isinstance(payload.get("entries"), list) else []
            return self.json_response({"status": "ok", **self.lan_workers.append_logs(token, lease_id, fence_token, entries)})
        if suffix == "/checkpoint":
            checkpoint = payload.get("checkpoint") if isinstance(payload.get("checkpoint"), dict) else {}
            result = self.lan_workers.save_checkpoint(token, lease_id, fence_token, checkpoint)
            return self.json_response({"status": "ok", "checkpoint": result})
        if suffix == "/evidence/manifest":
            files = payload.get("files") if isinstance(payload.get("files"), list) else []
            return self.json_response({
                "status": "ok",
                **self.lan_workers.declare_evidence(token, lease_id, fence_token, files),
            })
        if suffix == "/evidence/chunk":
            result = self.lan_workers.upload_evidence_chunk(
                token,
                lease_id,
                fence_token,
                name=str(payload.get("name") or ""),
                chunk_index=int(payload.get("chunk_index") or 0),
                data_base64=str(payload.get("data_base64") or ""),
                chunk_sha256=str(payload.get("chunk_sha256") or ""),
            )
            return self.json_response({"status": "ok", "evidence": result})
        task = self.lan_workers.complete_lease(token, lease_id, fence_token, payload)
        append_audit(self.workspace, "lan_worker_task_completed", {
            "worker_id": task.get("last_worker_id", ""),
            "task_id": task["task_id"],
            "task_status": task["status"],
        })
        return self.json_response({"status": "ok", "task": task})


def create_console_app(
    *,
    workspace: Path | str,
    host: str = "127.0.0.1",
    port: int = 8765,
    readonly: bool = False,
    allow_lan: bool = False,
    kb: Path | str | None = None,
    enable_hybrid_reasoning: bool = False,
    reasoner: str = "mock_reasoner",
    enterprise: bool = False,
    enterprise_workspace: Path | str | None = None,
    auth: str = "local",
    plugins: Path | str | None = None,
    enable_android_ops: bool = False,
    enable_lan_workers: bool = False,
    mode: str = "lite",
) -> ConsoleApp:
    return ConsoleApp(
        workspace=workspace,
        host=host,
        port=port,
        readonly=readonly,
        allow_lan=allow_lan,
        kb=kb,
        enable_hybrid_reasoning=enable_hybrid_reasoning,
        reasoner=reasoner,
        enterprise=enterprise,
        enterprise_workspace=enterprise_workspace,
        auth=auth,
        plugins=plugins,
        enable_android_ops=enable_android_ops,
        enable_lan_workers=enable_lan_workers,
        mode=mode,
    )


class _ConsoleRequestHandler(BaseHTTPRequestHandler):
    app: ConsoleApp

    def do_GET(self) -> None:  # noqa: N802
        self._dispatch("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._dispatch("POST")

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _dispatch(self, method: str) -> None:
        length = int(self.headers.get("Content-Length", "0") or "0")
        body = self.rfile.read(length) if length else b""
        status, headers, payload = self.app.handle(method, self.path, dict(self.headers), body)
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(payload)


def serve_console(app: ConsoleApp, *, open_browser: bool = False) -> int:
    handler = type("ConsoleRequestHandler", (_ConsoleRequestHandler,), {"app": app})
    server = ThreadingHTTPServer((app.host, app.port), handler)
    url = f"http://{app.host}:{app.port}/"
    print(f"Agent Failure Doctor Console: {url}")
    print(f"Workspace: {app.workspace}")
    print(f"Local token for POST actions: {app.token}")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Console stopped.")
    finally:
        server.server_close()
    return 0
