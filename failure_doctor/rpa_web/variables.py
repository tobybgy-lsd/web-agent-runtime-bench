from __future__ import annotations

import re
from datetime import datetime
from typing import Any


VARIABLE_RE = re.compile(r"\{\{\s*([^}]+?)\s*\}\}")
SECRET_HINTS = ("token", "secret", "cookie", "password", "authorization", "app_secret")


def _lookup_variable(name: str, row: dict[str, Any], env: dict[str, Any], task: dict[str, Any]) -> Any:
    key = name.strip()
    if key == "now":
        return datetime.now().isoformat(timespec="seconds")
    if key.startswith("row."):
        return row[key[4:]]
    if key.startswith("env."):
        env_key = key[4:]
        if any(hint in env_key.lower() for hint in SECRET_HINTS):
            return "***"
        return env[env_key]
    if key.startswith("task."):
        return task[key[5:]]
    return row[key]


def resolve_variables(template: Any, row: dict[str, Any] | None = None, env: dict[str, Any] | None = None, task: dict[str, Any] | None = None) -> str:
    row = row or {}
    env = env or {}
    task = task or {}
    text = str(template if template is not None else "")
    missing: list[str] = []

    def replace(match: re.Match[str]) -> str:
        name = match.group(1).strip()
        try:
            value = _lookup_variable(name, row, env, task)
        except KeyError:
            missing.append(name)
            return match.group(0)
        if value is None:
            missing.append(name)
            return match.group(0)
        return str(value)

    resolved = VARIABLE_RE.sub(replace, text)
    if missing:
        raise ValueError("unresolved variables: " + ", ".join(sorted(set(missing))))
    return resolved


def mask_sensitive(name: str, value: Any) -> str:
    if any(hint in str(name).lower() for hint in SECRET_HINTS):
        return "***"
    text = str(value if value is not None else "")
    if len(text) > 80:
        return text[:77] + "..."
    return text


def suggest_variable_bindings(steps: list[dict[str, Any]], sample_row: dict[str, Any]) -> list[dict[str, Any]]:
    suggestions: list[dict[str, Any]] = []
    row_items = [(str(k), str(v)) for k, v in sample_row.items() if k != "record_id" and v not in (None, "")]
    for index, step in enumerate(steps):
        value = str(step.get("value") or step.get("val") or "")
        if not value or "{{" in value:
            continue
        for field, field_value in row_items:
            if value.strip() == field_value.strip():
                suggestions.append({
                    "step_index": index,
                    "field": field,
                    "from": value,
                    "to": "{{row." + field + "}}",
                    "confidence": "exact",
                })
                break
    return suggestions
