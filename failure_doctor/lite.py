from __future__ import annotations

import importlib.util
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


LITE_COMMANDS = (
    ("diagnose", "Diagnose a trace, log, screenshot, or failure directory"),
    ("heal", "Patch one Playwright locator and keep it only after a passing rerun"),
    ("bench", "Run the built-in evidence-based Web Agent benchmark"),
    ("console", "Open the local Web console"),
    ("doctor", "Check which optional capability profiles are ready"),
)


def default_benchmark_output() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return Path("outputs") / "benchmarks" / f"lite-core-{stamp}"


def capability_report(workspace: Path | str = ".failure-doctor") -> dict[str, Any]:
    root = Path(workspace).expanduser().resolve()
    write_error = ""
    writable = False
    try:
        root.mkdir(parents=True, exist_ok=True)
        probe = root / ".doctor-write-probe"
        probe.write_text("ok\n", encoding="utf-8")
        probe.unlink()
        writable = True
    except OSError as exc:
        write_error = str(exc)

    modules = {
        "playwright": _module_available("playwright"),
        "openpyxl": _module_available("openpyxl"),
        "appium": _module_available("appium"),
        "paddleocr": _module_available("paddleocr"),
        "paddle": _module_available("paddle"),
    }
    binaries = {
        "adb": shutil.which("adb") or "",
        "appium": shutil.which("appium") or "",
        "scrcpy": shutil.which("scrcpy") or "",
    }
    profiles = {
        "core": {
            "ready": writable,
            "install": "pip install agent-failure-doctor",
            "missing": [] if writable else ["writable workspace"],
        },
        "web": {
            "ready": bool(modules["playwright"] and modules["openpyxl"]),
            "install": "pip install agent-failure-doctor[web]",
            "missing": [name for name in ("playwright", "openpyxl") if not modules[name]],
        },
        "android": {
            "ready": bool(binaries["adb"] and binaries["appium"] and modules["appium"]),
            "install": "pip install agent-failure-doctor[android]",
            "missing": [
                name
                for name, available in (
                    ("adb", bool(binaries["adb"])),
                    ("appium server", bool(binaries["appium"])),
                    ("appium client", modules["appium"]),
                )
                if not available
            ],
        },
        "ocr": {
            "ready": bool(modules["paddleocr"] and modules["paddle"]),
            "install": "pip install agent-failure-doctor[ocr-paddle]",
            "missing": [name for name in ("paddleocr", "paddle") if not modules[name]],
        },
        "enterprise": {
            "ready": False,
            "install": "pip install agent-failure-doctor[enterprise]",
            "missing": ["integration configuration"],
        },
    }
    return {
        "schema_version": "failure_doctor_capability_report/v1",
        "status": "ready" if profiles["core"]["ready"] else "failed",
        "python": {
            "version": ".".join(str(part) for part in sys.version_info[:3]),
            "executable": sys.executable,
            "supported": sys.version_info >= (3, 10),
        },
        "workspace": {"path": str(root), "writable": writable, "error": write_error},
        "profiles": profiles,
        "modules": modules,
        "binaries": binaries,
        "telemetry": "disabled",
        "external_requests": 0,
    }


def print_capability_report(report: dict[str, Any], *, as_json: bool = False) -> None:
    if as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return
    print("Failure Doctor capability profiles")
    for name, profile in report["profiles"].items():
        marker = "READY" if profile["ready"] else "OPTIONAL"
        missing = ", ".join(profile["missing"])
        suffix = f" (missing: {missing})" if missing else ""
        print(f"- {name:10} {marker}{suffix}")
    print(f"Workspace: {report['workspace']['path']}")
    print("No network request was made.")


def _module_available(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False
