from __future__ import annotations

from pathlib import Path
from typing import Any

from .base import DataSourceConfig


SUPPORTED_SOURCE_TYPES = {"excel", "csv", "xlsx", "table_file", "file", "jsonl", "json_lines", "feishu", "feishu_bitable", "bitable", "sqlite"}


def validate_datasource_config(config: DataSourceConfig) -> list[str]:
    errors: list[str] = []
    source_type = config.source_type.lower()
    if source_type not in SUPPORTED_SOURCE_TYPES:
        errors.append(f"不支持的数据源类型: {config.source_type}")
    if source_type not in {"feishu", "feishu_bitable", "bitable"}:
        if not config.path:
            errors.append("本地数据源必须提供 path")
        else:
            path = Path(config.path).expanduser()
            if ".." in path.parts:
                errors.append("数据源路径不能包含 ..")
            if not path.exists():
                errors.append(f"数据源文件不存在: {path}")
    if not config.unique_key_field:
        errors.append("必须配置唯一键字段")
    if not config.status_field:
        errors.append("必须配置状态字段")
    if not config.pending_value:
        errors.append("必须配置待处理值")
    return errors
