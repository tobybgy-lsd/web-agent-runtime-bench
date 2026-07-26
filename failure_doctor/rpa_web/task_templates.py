from __future__ import annotations

from copy import deepcopy
from typing import Any

def _datasource_contract() -> dict[str, Any]:
    return {
        "source_type": "table_file",
        "path": "",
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


_EVIDENCE_CONTRACT = {
    "screenshot": True,
    "video": True,
    "trace": True,
    "steps_jsonl": True,
    "diagnosis": True,
    "writeback": True,
}


_SAFETY_DEFAULTS = {
    "dry_run_default": True,
    "allow_business_mutation": False,
    "allow_final_submit": False,
    "preferred_result": "save_draft",
}


WEB_RPA_TASK_TEMPLATES: dict[str, dict[str, Any]] = {
    "product_price_update": {
        "task_template_id": "product_price_update",
        "name": "商品改价",
        "description": "读取商品表格，打开商品编辑页，填写价格并保存草稿，回写执行结果。",
        "template_id": "web_product_price_update",
        "datasource": _datasource_contract(),
        "safety": dict(_SAFETY_DEFAULTS),
        "evidence_contract": dict(_EVIDENCE_CONTRACT),
        "requires_data_source": True,
        "ui_hint": "适合 ERP、电商后台、价格维护表。",
    },
    "image_upload": {
        "task_template_id": "image_upload",
        "name": "图片上传",
        "description": "读取商品图片路径，执行上传控件校验，并保存草稿证据。",
        "template_id": "web_image_upload",
        "datasource": _datasource_contract(),
        "safety": dict(_SAFETY_DEFAULTS),
        "evidence_contract": dict(_EVIDENCE_CONTRACT),
        "requires_data_source": True,
        "ui_hint": "适合封面图、素材图、附件上传类流程。",
    },
    "status_writeback": {
        "task_template_id": "status_writeback",
        "name": "状态回填",
        "description": "跑一条安全模板任务，重点验证状态、失败原因、截图路径和证据目录回写。",
        "template_id": "web_form_fill",
        "datasource": _datasource_contract(),
        "safety": dict(_SAFETY_DEFAULTS),
        "evidence_contract": dict(_EVIDENCE_CONTRACT),
        "requires_data_source": True,
        "ui_hint": "适合把平台跑通结果同步回 Excel/CSV/飞书表。",
    },
}


def list_task_templates() -> list[dict[str, Any]]:
    return [
        {
            "task_template_id": template["task_template_id"],
            "name": template["name"],
            "description": template["description"],
            "template_id": template["template_id"],
            "datasource": deepcopy(template["datasource"]),
            "safety": deepcopy(template["safety"]),
            "evidence_contract": deepcopy(template["evidence_contract"]),
            "requires_data_source": bool(template["requires_data_source"]),
            "ui_hint": template["ui_hint"],
        }
        for template in WEB_RPA_TASK_TEMPLATES.values()
    ]


def get_task_template(task_template_id: str) -> dict[str, Any]:
    if task_template_id not in WEB_RPA_TASK_TEMPLATES:
        raise KeyError(f"unknown web task template: {task_template_id}")
    return deepcopy(WEB_RPA_TASK_TEMPLATES[task_template_id])
