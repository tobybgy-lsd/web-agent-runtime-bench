from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol


SECRET_HINTS = ("token", "secret", "cookie", "password", "authorization", "app_secret", "webhook_secret")


SUCCESS_STATUS = "成功"
FAILURE_STATUS = "失败"
MANUAL_REVIEW_STATUS = "待复核"
RUNNING_STATUS = "执行中"


@dataclass
class DataSourceConfig:
    """Runtime-neutral datasource settings for Web RPA task queues."""

    source_type: str = "excel"
    path: str = ""
    app_token: str = ""
    table_id: str = ""
    view_id: str = ""
    unique_key_field: str = "商品ID"
    status_field: str = "状态"
    pending_value: str = "待发布"
    running_value: str = RUNNING_STATUS
    success_value: str = SUCCESS_STATUS
    failure_value: str = FAILURE_STATUS
    manual_review_value: str = MANUAL_REVIEW_STATUS
    failure_reason_field: str = "失败原因"
    screenshot_path_field: str = "截图路径"
    log_path_field: str = "日志路径"
    evidence_dir_field: str = "证据目录"
    executed_at_field: str = "执行时间"
    retry_count_field: str = "重试次数"
    max_retries: int = 2
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, payload: dict[str, Any] | None) -> "DataSourceConfig":
        payload = dict(payload or {})
        allowed = set(cls.__dataclass_fields__)  # type: ignore[attr-defined]
        known = {key: value for key, value in payload.items() if key in allowed}
        extra = {key: value for key, value in payload.items() if key not in allowed}
        config = cls(**known)
        config.extra.update(extra)
        return config

    def safe_dict(self) -> dict[str, Any]:
        def mask_value(key: str, value: Any) -> Any:
            if isinstance(value, dict):
                return {str(child_key): mask_value(str(child_key), child_value) for child_key, child_value in value.items()}
            if isinstance(value, list):
                return [mask_value(key, item) for item in value]
            if any(hint in key.lower() for hint in SECRET_HINTS) and value:
                text = str(value)
                if key.lower() == "app_token" and len(text) > 12:
                    return text[:6] + "***" + text[-3:]
                return "***"
            return value

        return {str(key): mask_value(str(key), value) for key, value in self.__dict__.items()}


@dataclass
class DataSourceRecord:
    record_id: str
    fields: dict[str, Any]

    def to_row(self) -> dict[str, Any]:
        row = dict(self.fields)
        row.setdefault("record_id", self.record_id)
        return row


class DataSourceAdapter(Protocol):
    config: DataSourceConfig

    def test_connection(self) -> dict[str, Any]:
        ...

    def preview_fields(self) -> list[str]:
        ...

    def fetch_pending(self, limit: int | None = None) -> list[DataSourceRecord]:
        ...

    def writeback(self, record_id: str, fields: dict[str, Any]) -> None:
        ...


def coerce_status(value: Any) -> str:
    return str(value if value is not None else "").strip()


def resolve_source_path(path: str | Path) -> Path:
    return Path(path).expanduser().resolve()
