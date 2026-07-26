from __future__ import annotations

import time
from typing import Any, Callable


def wait_until(check: Callable[[], bool], *, condition_type: str = "custom", timeout_ms: int = 15000, poll_interval_ms: int = 500) -> dict[str, Any]:
    started = time.time()
    attempts = 0
    last_error = ""
    timeout_s = max(0.1, timeout_ms / 1000)
    poll_s = max(0.05, poll_interval_ms / 1000)
    while time.time() - started <= timeout_s:
        attempts += 1
        try:
            if check():
                return {
                    "ok": True,
                    "type": condition_type,
                    "attempts": attempts,
                    "elapsed_ms": round((time.time() - started) * 1000),
                    "timeout_ms": timeout_ms,
                }
        except Exception as exc:  # noqa: BLE001 - report only
            last_error = str(exc)
        time.sleep(poll_s)
    return {
        "ok": False,
        "type": condition_type,
        "attempts": attempts,
        "elapsed_ms": round((time.time() - started) * 1000),
        "timeout_ms": timeout_ms,
        "last_error": last_error,
    }
