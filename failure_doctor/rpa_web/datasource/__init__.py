from .base import (
    DataSourceConfig,
    DataSourceRecord,
    FAILURE_STATUS,
    MANUAL_REVIEW_STATUS,
    RUNNING_STATUS,
    SUCCESS_STATUS,
)
from .excel_csv import TableFileDataSourceAdapter, load_table_file, rows_to_csv, write_result_table
from .feishu_bitable import FeishuBitableAdapter, build_feishu_bitable_url
from .field_mapping import recommend_step_variables, suggest_field_mapping
from .jsonl_source import JsonlDataSourceAdapter
from .sqlite_source import SqliteDataSourceAdapter
from .status_writer import result_to_writeback_fields
from .validation import validate_datasource_config


def create_data_source_adapter(config: DataSourceConfig | dict) -> object:
    config = config if isinstance(config, DataSourceConfig) else DataSourceConfig.from_dict(config)
    source_type = config.source_type.lower()
    if source_type in {"excel", "csv", "xlsx", "table_file", "file"}:
        return TableFileDataSourceAdapter(config)
    if source_type in {"jsonl", "json_lines"}:
        return JsonlDataSourceAdapter(config)
    if source_type in {"feishu", "feishu_bitable", "bitable"}:
        return FeishuBitableAdapter(config)
    if source_type == "sqlite":
        return SqliteDataSourceAdapter(config)
    raise ValueError(f"unsupported datasource type: {config.source_type}")


__all__ = [
    "DataSourceConfig",
    "DataSourceRecord",
    "FAILURE_STATUS",
    "MANUAL_REVIEW_STATUS",
    "RUNNING_STATUS",
    "SUCCESS_STATUS",
    "FeishuBitableAdapter",
    "JsonlDataSourceAdapter",
    "SqliteDataSourceAdapter",
    "TableFileDataSourceAdapter",
    "build_feishu_bitable_url",
    "create_data_source_adapter",
    "load_table_file",
    "recommend_step_variables",
    "result_to_writeback_fields",
    "rows_to_csv",
    "suggest_field_mapping",
    "validate_datasource_config",
    "write_result_table",
]
