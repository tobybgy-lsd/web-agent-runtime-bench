from __future__ import annotations

from copy import deepcopy
from typing import Any


WEB_TEMPLATE_DEFINITIONS: dict[str, dict[str, Any]] = {
    "recorded_flow": {
        "name": "录制流程回放",
        "description": "按录制步骤原样回放；仅当步骤中使用 {{row.xxx}} 变量时才要求对应测试数据。",
        "required_fields": [],
        "steps": [],
    },
    "web_product_price_update": {
        "name": "商品价格更新",
        "description": "读取数据源中的商品ID/SKU/价格，进入商品编辑页，填写价格并优先保存草稿。",
        "required_fields": ["商品ID", "价格"],
        "steps": [
            {"id": "open_product", "type": "open", "target": "{{row.编辑页URL}}", "value": ""},
            {"id": "fill_product_id", "type": "input", "target": "input[name='product_id']", "value": "{{row.商品ID}}", "dataField": "商品ID"},
            {"id": "fill_title", "type": "input", "target": "input[name='title']", "value": "{{row.标题}}", "dataField": "标题"},
            {"id": "fill_sku", "type": "input", "target": "input[name='sku']", "value": "{{row.SKU}}", "dataField": "SKU"},
            {"id": "fill_price", "type": "input", "target": "input[name='price']", "value": "{{row.价格}}", "dataField": "价格"},
            {"id": "save_draft", "type": "click", "target": "[data-testid='btn-save-draft']", "note": "保存草稿"},
            {"id": "verify_price", "type": "verify", "target": "input[name='price']", "value": "{{row.价格}}"},
            {"id": "verify_draft_saved", "type": "verify", "target": ".save-result", "value": "草稿已保存"},
        ],
    },
    "web_sku_update": {
        "name": "SKU 更新",
        "description": "按数据源行填写 SKU，默认只保存草稿。",
        "required_fields": ["商品ID", "SKU"],
        "steps": [
            {"id": "open_product", "type": "open", "target": "{{row.编辑页URL}}", "value": ""},
            {"id": "fill_product_id", "type": "input", "target": "input[name='product_id']", "value": "{{row.商品ID}}", "dataField": "商品ID"},
            {"id": "fill_title", "type": "input", "target": "input[name='title']", "value": "{{row.标题}}", "dataField": "标题"},
            {"id": "fill_sku", "type": "input", "target": "input[name='sku']", "value": "{{row.SKU}}", "dataField": "SKU"},
            {"id": "save_draft", "type": "click", "target": "[data-testid='btn-save-draft']", "note": "保存草稿"},
            {"id": "verify_sku", "type": "verify", "target": "input[name='sku']", "value": "{{row.SKU}}"},
        ],
    },
    "web_inventory_update": {
        "name": "库存更新",
        "description": "按数据源行填写库存，默认只保存草稿。",
        "required_fields": ["商品ID", "库存"],
        "steps": [
            {"id": "open_product", "type": "open", "target": "{{row.编辑页URL}}", "value": ""},
            {"id": "fill_product_id", "type": "input", "target": "input[name='product_id']", "value": "{{row.商品ID}}", "dataField": "商品ID"},
            {"id": "fill_title", "type": "input", "target": "input[name='title']", "value": "{{row.标题}}", "dataField": "标题"},
            {"id": "fill_sku", "type": "input", "target": "input[name='sku']", "value": "{{row.SKU}}", "dataField": "SKU"},
            {"id": "fill_inventory", "type": "input", "target": "input[name='inventory']", "value": "{{row.库存}}", "dataField": "库存"},
            {"id": "save_draft", "type": "click", "target": "[data-testid='btn-save-draft']", "note": "保存草稿"},
            {"id": "verify_inventory", "type": "verify", "target": "input[name='inventory']", "value": "{{row.库存}}"},
        ],
    },
    "web_image_upload": {
        "name": "商品图片上传",
        "description": "按数据源行上传图片，并校验上传结果。",
        "required_fields": ["商品ID", "图片路径"],
        "steps": [
            {"id": "open_product", "type": "open", "target": "{{row.编辑页URL}}", "value": ""},
            {"id": "fill_product_id", "type": "input", "target": "input[name='product_id']", "value": "{{row.商品ID}}", "dataField": "商品ID"},
            {"id": "fill_title", "type": "input", "target": "input[name='title']", "value": "{{row.标题}}", "dataField": "标题"},
            {"id": "fill_sku", "type": "input", "target": "input[name='sku']", "value": "{{row.SKU}}", "dataField": "SKU"},
            {"id": "upload_image", "type": "upload", "target": "[data-testid='image-file']", "value": "{{row.图片路径}}", "dataField": "图片路径"},
            {"id": "verify_upload", "type": "verify", "target": ".upload-status", "value": "上传完成"},
            {"id": "save_draft", "type": "click", "target": "[data-testid='btn-save-draft']", "note": "保存草稿"},
        ],
    },
    "web_save_draft": {
        "name": "保存草稿",
        "description": "只执行保存草稿，用于安全验证和中间态保存。",
        "required_fields": ["商品ID"],
        "steps": [
            {"id": "open_product", "type": "open", "target": "{{row.编辑页URL}}", "value": ""},
            {"id": "fill_product_id", "type": "input", "target": "input[name='product_id']", "value": "{{row.商品ID}}", "dataField": "商品ID"},
            {"id": "fill_title", "type": "input", "target": "input[name='title']", "value": "{{row.标题}}", "dataField": "标题"},
            {"id": "fill_sku", "type": "input", "target": "input[name='sku']", "value": "{{row.SKU}}", "dataField": "SKU"},
            {"id": "save_draft", "type": "click", "target": "[data-testid='btn-save-draft']", "note": "保存草稿"},
            {"id": "verify_draft", "type": "verify", "target": ".save-result", "value": "草稿"},
        ],
    },
    "web_form_fill": {
        "name": "通用表单填写",
        "description": "按字段映射填写标题、正文、价格、库存等常见表单字段。",
        "required_fields": ["商品ID", "标题"],
        "steps": [
            {"id": "open_form", "type": "open", "target": "{{row.编辑页URL}}", "value": ""},
            {"id": "fill_product_id", "type": "input", "target": "input[name='product_id']", "value": "{{row.商品ID}}", "dataField": "商品ID"},
            {"id": "fill_sku", "type": "input", "target": "input[name='sku']", "value": "{{row.SKU}}", "dataField": "SKU"},
            {"id": "fill_title", "type": "input", "target": "input[name='title']", "value": "{{row.标题}}", "dataField": "标题"},
            {"id": "fill_body", "type": "input", "target": "textarea[name='description']", "value": "{{row.正文}}", "dataField": "正文"},
            {"id": "save_draft", "type": "click", "target": "[data-testid='btn-save-draft']", "note": "保存草稿"},
            {"id": "verify_draft", "type": "verify", "target": ".save-result", "value": "草稿"},
        ],
    },
    "web_table_export": {
        "name": "表格导出",
        "description": "打开表格页，点击导出并校验导出入口可用。",
        "required_fields": ["导出页URL"],
        "steps": [
            {"id": "open_table", "type": "open", "target": "{{row.导出页URL}}", "value": ""},
            {"id": "click_export", "type": "click", "target": "[data-testid='btn-export-table']", "note": "导出表格"},
            {"id": "verify_export", "type": "verify", "target": ".export-status", "value": "已开始导出"},
        ],
    },
}


DEFAULT_WAIT_BEFORE = {"type": "element_visible", "timeout_ms": 15000, "poll_interval_ms": 500}
DEFAULT_NAV_WAIT_BEFORE = {"type": "dom_ready", "timeout_ms": 15000, "poll_interval_ms": 500}
DEFAULT_ON_FAIL = {
    "screenshot": True,
    "save_dom": True,
    "save_trace": True,
    "write_back_status": "manual_review",
    "stop_flow": False,
}


def _enrich_step_contract(step: dict[str, Any]) -> dict[str, Any]:
    enriched = dict(step)
    action = str(enriched.get("type") or enriched.get("action") or "")
    if not enriched.get("wait_before"):
        enriched["wait_before"] = DEFAULT_NAV_WAIT_BEFORE if action in {"open", "navigate"} else DEFAULT_WAIT_BEFORE
    if not enriched.get("on_fail"):
        enriched["on_fail"] = dict(DEFAULT_ON_FAIL)
    if action in {"input", "upload", "select", "fill", "upload_file"} and not enriched.get("verify_after"):
        enriched["verify_after"] = {"target": enriched.get("target", "")}
        if action in {"input", "fill", "select"}:
            enriched["verify_after"].update({"value": enriched.get("value", ""), "type": "field_value_equals"})
        else:
            enriched["verify_after"].update({"type": "visible"})
    return enriched


def list_web_templates() -> list[dict[str, Any]]:
    return [
        {
            "template_id": template_id,
            "name": template["name"],
            "description": template["description"],
            "required_fields": template.get("required_fields", []),
            "step_count": len(template.get("steps", [])),
            "dry_run_default": True,
            "business_mutation_default": "blocked",
            "final_submit_default": "blocked",
        }
        for template_id, template in WEB_TEMPLATE_DEFINITIONS.items()
    ]


def get_web_template(template_id: str) -> dict[str, Any]:
    if template_id not in WEB_TEMPLATE_DEFINITIONS:
        raise KeyError(f"unknown web template: {template_id}")
    template = deepcopy(WEB_TEMPLATE_DEFINITIONS[template_id])
    template["template_id"] = template_id
    template.setdefault("dry_run_default", True)
    template.setdefault("business_mutation_default", "blocked")
    template.setdefault("final_submit_default", "blocked")
    template.setdefault("preferred_result", "save_draft")
    template.setdefault("writeback", {
        "success": "成功",
        "failure": "失败",
        "manual_review": "待复核",
    })
    template.setdefault("failure_evidence", {
        "screenshot": True,
        "dom": True,
        "trace": True,
        "console_error": True,
        "network_summary": True,
    })
    template["steps"] = [_enrich_step_contract(step) for step in template.get("steps", [])]
    return template
