from __future__ import annotations

from typing import Any


MUTATION_WORDS = (
    "发布",
    "提交",
    "确认",
    "付款",
    "下单",
    "交易",
    "发货",
    "改价",
    "修改价格",
    "保存价格",
    "库存",
    "上架",
    "下架",
    "立即发布",
    "确认修改",
    "删除",
    "批量删除",
)


def inspect_mutation_risk(step: dict[str, Any]) -> dict[str, Any]:
    # Values often contain data variables such as {{row.库存}} or {{row.价格}}. Filling those
    # fields into a draft form is allowed; the guard should focus on submit-like controls.
    haystack = " ".join(str(step.get(key, "")) for key in ("name", "action", "target", "note"))
    hits = [word for word in MUTATION_WORDS if word in haystack]
    final_submit = any(word in haystack for word in ("发布", "提交", "确认", "删除", "下架", "上架"))
    return {
        "business_mutation": bool(hits),
        "final_submit": final_submit,
        "requires_review": bool(hits),
        "hits": hits,
    }


def guard_steps(steps: list[dict[str, Any]], *, allow_business_mutation: bool = False, allow_final_submit: bool = False) -> dict[str, Any]:
    blocked: list[dict[str, Any]] = []
    for index, step in enumerate(steps):
        risk = inspect_mutation_risk(step)
        if (risk["business_mutation"] and not allow_business_mutation) or (risk["final_submit"] and not allow_final_submit):
            blocked.append({"step_index": index, "step": step, "risk": risk})
    return {"ok": not blocked, "blocked": blocked}
