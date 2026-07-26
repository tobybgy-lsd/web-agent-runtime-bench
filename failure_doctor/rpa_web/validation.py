from __future__ import annotations

from pathlib import Path
from typing import Any


def _first_value(row: dict[str, Any], keys: list[str]) -> str:
    for key in keys:
        if key in row and row.get(key) is not None:
            return str(row.get(key) or "").strip()
    return ""


def _validate_required_fields(row: dict[str, Any], required_fields: list[str]) -> list[str]:
    errors: list[str] = []
    for field in required_fields:
        if not str(row.get(field) or "").strip():
            errors.append(f"{field}不能为空")
    return errors


def validate_row(row: dict[str, Any], template: dict[str, Any] | None = None) -> list[str]:
    """Validate one data-source row.

    Without a template we keep the historical generic title/SKU gate. With a
    production template, only that template's required fields are mandatory so
    flows such as table export are not blocked by unrelated product fields.
    """

    errors: list[str] = []
    has_template = isinstance(template, dict)
    required_fields = list(template.get("required_fields", [])) if has_template else []

    title = _first_value(row, ["title", "鏍囬", "标题"])
    sku = _first_value(row, ["sku", "SKU"])
    price = _first_value(row, ["price", "浠锋牸", "价格"])
    inventory = _first_value(row, ["inventory", "搴撳瓨", "库存"])
    image_path = _first_value(row, ["image_path", "鍥剧墖璺緞", "灏侀潰璺緞", "图片路径", "封面路径"])

    if has_template:
        errors.extend(_validate_required_fields(row, required_fields))
    else:
        if not title:
            errors.append("标题不能为空")
        if not sku:
            errors.append("SKU不能为空")

    if title and len(title) > 80:
        errors.append("标题过长")

    if price:
        try:
            parsed = float(price)
            if parsed < 0 or parsed > 999999:
                errors.append("价格超出范围")
        except ValueError:
            errors.append("价格必须是数字")

    if inventory:
        try:
            parsed_inv = int(float(inventory))
            if parsed_inv < 0 or parsed_inv > 999999:
                errors.append("库存超出范围")
        except ValueError:
            errors.append("库存必须是整数")

    if image_path and not image_path.startswith(("http://", "https://")):
        suffix = Path(image_path).suffix.lower()
        if suffix not in {".jpg", ".jpeg", ".png", ".webp"}:
            errors.append("图片路径扩展名不合法")

    return errors
