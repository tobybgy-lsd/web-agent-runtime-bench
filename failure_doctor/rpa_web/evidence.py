from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any


def create_evidence_dir(base_dir: str | Path, task_id: str) -> Path:
    safe = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in str(task_id))[:80] or "task"
    path = Path(base_dir).expanduser().resolve() / safe
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_evidence(path: Path, *, manifest: dict[str, Any], timeline: list[dict[str, Any]], diagnosis: dict[str, Any] | None = None) -> dict[str, str]:
    manifest = dict(manifest)
    manifest.setdefault("created_at", datetime.now().isoformat(timespec="seconds"))
    (path / "task_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (path / "step_timeline.jsonl").write_text("\n".join(json.dumps(item, ensure_ascii=False) for item in timeline), encoding="utf-8")
    (path / "diagnosis.json").write_text(json.dumps(diagnosis or {}, ensure_ascii=False, indent=2), encoding="utf-8")
    (path / "open_this_first.md").write_text(
        "# RPA Task Evidence\n\n"
        f"- task_id: {manifest.get('task_id')}\n"
        f"- status: {manifest.get('status')}\n"
        f"- reason: {manifest.get('reason', '')}\n",
        encoding="utf-8",
    )
    return {
        "manifest": str(path / "task_manifest.json"),
        "timeline": str(path / "step_timeline.jsonl"),
        "diagnosis": str(path / "diagnosis.json"),
        "readme": str(path / "open_this_first.md"),
    }
