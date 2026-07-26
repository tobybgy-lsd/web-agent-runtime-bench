from __future__ import annotations

from typing import Any


CANONICAL_FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "product_id": ("商品ID", "商品编号", "货号", "product_id", "productId", "spu", "SPU"),
    "sku": ("SKU", "sku", "规格编码", "商家编码"),
    "title": ("标题", "商品标题", "笔记标题", "title", "name"),
    "body": ("正文", "描述", "商品描述", "内容", "body", "description"),
    "price": ("价格", "售价", "销售价", "price"),
    "inventory": ("库存", "数量", "stock", "inventory"),
    "image_path": ("图片路径", "封面路径", "主图路径", "图片", "image_path", "cover_path"),
    "edit_url": ("编辑页URL", "商品链接", "后台链接", "URL", "url", "edit_url"),
    "status": ("状态", "发布状态", "执行状态", "status"),
}


def suggest_field_mapping(fields: list[str] | tuple[str, ...]) -> dict[str, str]:
    available = {str(field).strip(): str(field).strip() for field in fields if str(field).strip()}
    lower_lookup = {field.lower(): field for field in available}
    mapping: dict[str, str] = {}
    for canonical, aliases in CANONICAL_FIELD_ALIASES.items():
        for alias in aliases:
            if alias in available:
                mapping[canonical] = alias
                break
            if alias.lower() in lower_lookup:
                mapping[canonical] = lower_lookup[alias.lower()]
                break
    return mapping


def recommend_step_variables(steps: list[dict[str, Any]], sample_row: dict[str, Any]) -> list[dict[str, Any]]:
    recommendations: list[dict[str, Any]] = []
    row_pairs = [(str(k), str(v)) for k, v in sample_row.items() if k != "record_id" and v not in (None, "")]
    for index, step in enumerate(steps):
        fixed_value = str(step.get("value") if step.get("value") is not None else step.get("val") or "")
        if not fixed_value or "{{" in fixed_value:
            continue
        for field, field_value in row_pairs:
            if fixed_value.strip() == field_value.strip():
                recommendations.append({
                    "step_index": index,
                    "field": field,
                    "from": fixed_value,
                    "to": "{{row." + field + "}}",
                    "confidence": "exact",
                })
                break
    return recommendations
