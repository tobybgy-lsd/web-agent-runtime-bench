from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _safe_read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return value if isinstance(value, dict) else {}


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _file_entry(path: Path) -> dict[str, Any]:
    return {
        "path": str(path),
        "size": path.stat().st_size if path.exists() else 0,
        "updated_at": datetime.fromtimestamp(_mtime(path)).isoformat(timespec="seconds") if path.exists() else "",
    }


def _recent_files(root: Path, patterns: list[str], limit: int) -> list[dict[str, Any]]:
    files: list[Path] = []
    for pattern in patterns:
        files.extend(path for path in root.glob(pattern) if path.is_file())
    return [_file_entry(path) for path in sorted(files, key=_mtime, reverse=True)[:limit]]


def _collect_web_runs(workspace: Path, limit: int) -> list[dict[str, Any]]:
    roots = [
        workspace / "reports" / "web_rpa_real",
        workspace / "reports" / "web_rpa",
    ]
    runs: list[dict[str, Any]] = []
    for root in roots:
        if not root.exists():
            continue
        for evidence_dir in root.iterdir():
            if not evidence_dir.is_dir():
                continue
            manifest_path = evidence_dir / "task_manifest.json"
            screenshot_path = evidence_dir / "screenshot.png"
            trace_path = evidence_dir / "trace.zip"
            diagnosis_path = evidence_dir / "diagnosis.json"
            timeline_path = evidence_dir / "step_timeline.jsonl"
            if not any(path.exists() for path in [manifest_path, screenshot_path, trace_path, diagnosis_path, timeline_path]):
                continue
            manifest = _safe_read_json(manifest_path)
            files = {
                "manifest": str(manifest_path) if manifest_path.exists() else "",
                "screenshot": str(screenshot_path) if screenshot_path.exists() else "",
                "trace": str(trace_path) if trace_path.exists() else "",
                "diagnosis": str(diagnosis_path) if diagnosis_path.exists() else "",
                "timeline": str(timeline_path) if timeline_path.exists() else "",
                "dom": str(evidence_dir / "dom_snapshot.html") if (evidence_dir / "dom_snapshot.html").exists() else "",
            }
            runs.append({
                "run_id": str(manifest.get("task_id") or evidence_dir.name),
                "status": str(manifest.get("status") or manifest.get("task_status") or ""),
                "evidence_dir": str(evidence_dir),
                "files": files,
                "updated_at": datetime.fromtimestamp(max(_mtime(evidence_dir), *[_mtime(evidence_dir / name) for name in [
                    "task_manifest.json",
                    "screenshot.png",
                    "trace.zip",
                    "diagnosis.json",
                    "step_timeline.jsonl",
                ]])).isoformat(timespec="seconds"),
            })
    return sorted(runs, key=lambda item: item.get("updated_at", ""), reverse=True)[:limit]


def _collect_web_visual_sessions(workspace: Path, limit: int) -> list[dict[str, Any]]:
    root = workspace / "recording_sessions"
    if not root.exists():
        return []
    sessions: list[dict[str, Any]] = []
    for session_dir in root.iterdir():
        if not session_dir.is_dir():
            continue
        state = _safe_read_json(session_dir / "state.json")
        screenshot = session_dir / "latest_screenshot.png"
        videos = _recent_files(session_dir / "videos", ["*.webm"], limit=5) if (session_dir / "videos").exists() else []
        if not screenshot.exists() and not videos:
            continue
        sessions.append({
            "session_id": session_dir.name,
            "status": str(state.get("status") or ""),
            "url": str(state.get("url") or ""),
            "latest_screenshot": str(screenshot) if screenshot.exists() else "",
            "videos": videos,
            "updated_at": datetime.fromtimestamp(max(_mtime(session_dir / "state.json"), _mtime(screenshot), *[_mtime(Path(item["path"])) for item in videos])).isoformat(timespec="seconds"),
        })
    return sorted(sessions, key=lambda item: item.get("updated_at", ""), reverse=True)[:limit]


def _collect_android_recordings(workspace: Path, limit: int, extra_roots: list[Path] | None = None) -> list[dict[str, Any]]:
    roots = [workspace / "outputs" / "mirror"]
    for root in extra_roots or []:
        resolved = Path(root).expanduser().resolve()
        if resolved not in roots:
            roots.append(resolved)
    by_path: dict[str, dict[str, Any]] = {}
    for root in roots:
        if not root.exists():
            continue
        for item in _recent_files(root, ["*.mp4", "*.mkv", "*.webm"], limit):
            by_path[item["path"]] = item
    return sorted(by_path.values(), key=lambda item: item.get("updated_at", ""), reverse=True)[:limit]


def build_unified_evidence_summary(
    workspace: str | Path,
    *,
    limit: int = 10,
    extra_android_roots: list[str | Path] | None = None,
    include_project_root_android: bool = True,
) -> dict[str, Any]:
    root = Path(workspace).expanduser().resolve()
    web_runs = _collect_web_runs(root, limit)
    writebacks = _recent_files(root, ["web_rpa_results/*.csv", "web_rpa_queue/*.csv"], limit)
    visual_sessions = _collect_web_visual_sessions(root, limit)
    default_android_roots = [PROJECT_ROOT / "outputs" / "mirror"] if include_project_root_android else []
    android_recordings = _collect_android_recordings(
        root,
        limit,
        [Path(item) for item in [*default_android_roots, *(extra_android_roots or [])]],
    )
    totals = {
        "web_run_count": len(web_runs),
        "web_writeback_count": len(writebacks),
        "web_visual_session_count": len(visual_sessions),
        "android_recording_count": len(android_recordings),
    }
    totals["evidence_item_count"] = sum(totals.values())
    return {
        "schema_version": "rpa_unified_evidence_summary/v1",
        "generated_at": _utc_now(),
        "workspace": str(root),
        "totals": totals,
        "web": {
            "runs": web_runs,
            "writebacks": writebacks,
            "visual_sessions": visual_sessions,
        },
        "android": {
            "recordings": android_recordings,
        },
    }
