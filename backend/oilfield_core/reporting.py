from __future__ import annotations

from typing import Any


def format_report_text(
    parsed: dict[str, Any], merged: list[str], sources: list[str]
) -> str:
    lines = [
        "========== 地形专项评估 ==========",
        str(parsed.get("terrain_special_assessment", "")),
        "",
        "========== 发现的隐患 / 漏洞 ==========",
    ]
    for i, h in enumerate(parsed.get("hazards") or [], 1):
        if not isinstance(h, dict):
            continue
        lines.append(f"--- 隐患 {i} ---")
        lines.append(f"位置: {h.get('location', '')}")
        lines.append(f"严重度: {h.get('severity', '')}")
        lines.append(f"描述: {h.get('description', '')}")
        lines.append(f"根因: {h.get('root_cause', '')}")
        lines.append("")
    hint = parsed.get("evacuation_route_hint")
    if hint:
        lines.append("========== 疏散路线提示 ==========")
        lines.append(str(hint))
        lines.append("")
    lines.append("========== 推荐的逃生预案（合并模型与预置） ==========")
    for j, (step, src) in enumerate(zip(merged, sources), 1):
        tag = " [模型]" if src == "model" else " [预置]"
        lines.append(f"{j}. {step}{tag}")
    return "\n".join(lines)
