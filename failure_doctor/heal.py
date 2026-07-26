from __future__ import annotations

import difflib
import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from failure_doctor.run_capture import capture_run


ALLOWED_FAILURE_TYPES = {
    "selector_drift",
    "playwright_strict_mode_violation",
    "selector_syntax_error",
}
SOURCE_SUFFIXES = {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}
SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "node_modules",
    "dist",
    "build",
    "coverage",
    "test-results",
    "playwright-report",
}


class HealBlocked(ValueError):
    """Raised when the repair contract is unsafe or ambiguous."""


def execute_verified_locator_repair(
    *,
    project: Path,
    diagnosis: Mapping[str, Any],
    old_locator: str,
    new_locator: str,
    test_command: Sequence[str],
    out_dir: Path,
    target: Path | None = None,
    dry_run: bool = False,
    allow_dirty_target: bool = False,
    keep_failed_patch: bool = False,
) -> dict[str, Any]:
    project = project.expanduser().resolve()
    out_dir = out_dir.expanduser().resolve()
    command = _normalized_command(test_command)
    diagnosis_types = [
        str(diagnosis.get(key) or "")
        for key in ("failure_type", "technical_category", "subtype")
    ]
    failure_type = next(
        (value for value in diagnosis_types if value in ALLOWED_FAILURE_TYPES),
        next((value for value in diagnosis_types if value), "unknown"),
    )
    if not project.is_dir():
        raise HealBlocked(f"project directory not found: {project}")
    if failure_type not in ALLOWED_FAILURE_TYPES:
        raise HealBlocked(
            f"diagnosis {failure_type!r} is not eligible for automatic locator repair"
        )
    _validate_locator_pair(old_locator, new_locator)
    source = _resolve_single_source(project, old_locator, target)
    if not allow_dirty_target and _git_target_is_dirty(project, source):
        raise HealBlocked(
            "target has uncommitted changes; commit/stash it or pass --allow-dirty-target"
        )

    original = _read_source(source)
    occurrences = original.count(old_locator)
    if occurrences != 1:
        raise HealBlocked(
            f"expected exactly one locator occurrence in {source}, found {occurrences}"
        )
    patched = original.replace(old_locator, new_locator, 1)
    relative_source = source.relative_to(project)
    backup = out_dir / "backup" / relative_source
    diff_path = out_dir / "locator.patch"
    report_path = out_dir / "heal_report.json"
    out_dir.mkdir(parents=True, exist_ok=True)
    backup.parent.mkdir(parents=True, exist_ok=True)
    backup.write_bytes(original.encode("utf-8"))
    diff_path.write_text(
        "".join(
            difflib.unified_diff(
                original.splitlines(keepends=True),
                patched.splitlines(keepends=True),
                fromfile=f"a/{relative_source.as_posix()}",
                tofile=f"b/{relative_source.as_posix()}",
            )
        ),
        encoding="utf-8",
    )

    report: dict[str, Any] = {
        "schema_version": "failure-doctor-heal/v1",
        "status": "planned" if dry_run else "running",
        "verified": False,
        "failure_type": failure_type,
        "project": str(project),
        "target": relative_source.as_posix(),
        "change": {
            "kind": "exact_locator_replacement",
            "old_locator": old_locator,
            "new_locator": new_locator,
            "replacement_count": 1,
            "before_sha256": _sha256_text(original),
            "proposed_sha256": _sha256_text(patched),
        },
        "safety": {
            "single_file": True,
            "single_occurrence": True,
            "backup": str(backup),
            "automatic_rollback_on_failure": not keep_failed_patch,
            "dirty_target_allowed": allow_dirty_target,
        },
        "test": {
            "configured": True,
            "exit_code": None,
            "evidence_dir": None,
        },
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    _write_json(report_path, report)
    if dry_run:
        return report

    _atomic_write(source, patched)
    try:
        run_result = capture_run(
            command,
            workspace=out_dir,
            run_id="after-rerun",
            cwd=project,
        )
    except OSError as exc:
        current = _read_source(source)
        source_unchanged_by_test = _sha256_text(current) == _sha256_text(patched)
        report["test"] = {
            "configured": True,
            "exit_code": None,
            "evidence_dir": None,
            "source_unchanged_by_test": source_unchanged_by_test,
            "launch_error": type(exc).__name__,
        }
        if not source_unchanged_by_test:
            report["status"] = "manual_restore_required"
            report["message"] = (
                "The target changed while the verification command was starting. "
                "Restore from the recorded backup manually."
            )
        elif keep_failed_patch:
            report["status"] = "failed_patch_retained"
            report["message"] = (
                "The verification command could not start and the patch was retained by request."
            )
        else:
            _atomic_write(source, original)
            report["status"] = "failed_rolled_back"
            report["message"] = (
                "The verification command could not start; the original source was restored."
            )
        report["completed_at"] = datetime.now(timezone.utc).isoformat()
        _write_json(report_path, report)
        _write_markdown(out_dir / "heal_report.md", report)
        return report
    current = _read_source(source)
    source_unchanged_by_test = _sha256_text(current) == _sha256_text(patched)
    exit_code = int(run_result["exit_code"])
    report["test"] = {
        "configured": True,
        "exit_code": exit_code,
        "evidence_dir": run_result["run_dir"],
        "source_unchanged_by_test": source_unchanged_by_test,
    }

    if exit_code == 0 and source_unchanged_by_test:
        report["status"] = "verified"
        report["verified"] = True
        report["verification_contract"] = {
            "diagnosis_supported": True,
            "patch_applied": True,
            "test_command_passed": True,
            "source_unchanged_by_test": True,
        }
    elif not source_unchanged_by_test:
        report["status"] = "manual_restore_required"
        report["verification_contract"] = {
            "diagnosis_supported": True,
            "patch_applied": True,
            "test_command_passed": exit_code == 0,
            "source_unchanged_by_test": False,
        }
        report["message"] = (
            "The test command changed the target source. Automatic rollback was skipped "
            "to avoid overwriting concurrent work; restore from the recorded backup manually."
        )
    elif keep_failed_patch:
        report["status"] = "failed_patch_retained"
        report["message"] = "The verification command failed and the patch was retained by request."
    else:
        _atomic_write(source, original)
        report["status"] = "failed_rolled_back"
        report["message"] = "The verification command failed; the original source was restored."

    report["completed_at"] = datetime.now(timezone.utc).isoformat()
    _write_json(report_path, report)
    _write_markdown(out_dir / "heal_report.md", report)
    return report


def _normalized_command(command: Sequence[str]) -> list[str]:
    normalized = [str(part) for part in command]
    if normalized and normalized[0] == "--":
        normalized = normalized[1:]
    if not normalized:
        raise HealBlocked("a real verification command is required after --test-command")
    return normalized


def _validate_locator_pair(old_locator: str, new_locator: str) -> None:
    if not old_locator or not new_locator:
        raise HealBlocked("old and new locators must be non-empty")
    if old_locator == new_locator:
        raise HealBlocked("old and new locators are identical")
    if "\x00" in old_locator or "\x00" in new_locator:
        raise HealBlocked("locators may not contain NUL bytes")
    if len(old_locator) > 500 or len(new_locator) > 500:
        raise HealBlocked("locator values are unexpectedly long")


def _resolve_single_source(project: Path, old_locator: str, target: Path | None) -> Path:
    if target is not None:
        requested = target if target.is_absolute() else project / target
        _reject_symlink_path(requested, project)
        candidate = requested.resolve()
        _require_within(candidate, project)
        if not candidate.is_file():
            raise HealBlocked(f"target source not found: {candidate}")
        if candidate.suffix.lower() not in SOURCE_SUFFIXES:
            raise HealBlocked(f"unsupported source type: {candidate.suffix}")
        return candidate

    matches: list[Path] = []
    for path in project.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in SOURCE_SUFFIXES:
            continue
        try:
            _reject_symlink_path(path, project)
        except HealBlocked:
            continue
        relative = path.relative_to(project)
        if any(part in SKIP_DIRS for part in relative.parts[:-1]):
            continue
        try:
            text = _read_source(path)
        except (OSError, UnicodeError):
            continue
        if old_locator in text:
            matches.append(path)
            if len(matches) > 1:
                break
    if not matches:
        raise HealBlocked("old locator was not found in supported project source files")
    if len(matches) > 1:
        raise HealBlocked("old locator is ambiguous across multiple source files; pass --target")
    return matches[0]


def _reject_symlink_path(path: Path, root: Path) -> None:
    absolute = path.absolute()
    _require_within(absolute, root)
    relative = absolute.relative_to(root)
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise HealBlocked("symbolic-link targets are not modified")


def _require_within(path: Path, root: Path) -> None:
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise HealBlocked("target must stay inside the authorized project directory") from exc


def _git_target_is_dirty(project: Path, source: Path) -> bool:
    try:
        result = subprocess.run(
            ["git", "status", "--porcelain", "--", str(source)],
            cwd=project,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            check=False,
        )
    except OSError:
        return False
    return result.returncode == 0 and bool(result.stdout.strip())


def _atomic_write(path: Path, text: str) -> None:
    temporary = path.with_name(f".{path.name}.failure-doctor-{os.getpid()}.tmp")
    temporary.write_bytes(text.encode("utf-8"))
    temporary.replace(path)


def _read_source(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _write_markdown(path: Path, report: Mapping[str, Any]) -> None:
    test = report.get("test", {})
    lines = [
        "# Verified Playwright Repair",
        "",
        f"- Status: `{report.get('status')}`",
        f"- Verified: `{str(bool(report.get('verified'))).lower()}`",
        f"- Failure type: `{report.get('failure_type')}`",
        f"- Target: `{report.get('target')}`",
        f"- Verification exit code: `{test.get('exit_code')}`",
        f"- Evidence: `{test.get('evidence_dir')}`",
        "",
        "A successful command exit is necessary but not sufficient: the target must also remain "
        "equal to the proposed patch after the test command finishes.",
    ]
    if report.get("message"):
        lines.extend(["", f"> {report.get('message')}"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
