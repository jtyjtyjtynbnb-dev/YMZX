from __future__ import annotations

from typing import Any


def demo_local_parse_only(rows: list[dict[str, Any]], terrain: str) -> dict[str, Any]:
    hazards: list[dict[str, Any]] = []
    for r in rows:
        n = r.get("_normalized") or {}
        h2s = n.get("hydrogen_sulfide_ppm")
        ch4 = n.get("methane_ppm")
        loc = f"{r.get('region', '?')} / {r.get('sensor_id', '?')}"
        if h2s is not None and h2s > 10:
            hazards.append(
                {
                    "location": loc,
                    "root_cause": "硫化氢浓度显著升高，可能存在泄漏或通风不足",
                    "severity": "critical",
                    "description": f"H2S 读数约 {h2s} ppm，超过常见职业接触限值参考，需紧急处置",
                }
            )
        elif ch4 is not None and ch4 > 3:
            hazards.append(
                {
                    "location": loc,
                    "root_cause": "甲烷浓度偏高，存在燃爆风险窗口",
                    "severity": "high",
                    "description": f"CH4 约 {ch4} ppm，需排查泄漏与点火源管理",
                }
            )
    if not hazards:
        hazards.append(
            {
                "location": "全区域综合",
                "root_cause": "样本内未见 deterministic 阈值超标（演示模式）",
                "severity": "low",
                "description": "接入真实 API 后由大模型做趋势与关联分析",
            }
        )
    return {
        "terrain_special_assessment": f"【演示模式】已应用地形标签「{terrain}」。未调用云端模型。",
        "hazards": hazards,
        "recommended_evacuation": [],
        "evacuation_route_hint": "演示模式：请配置 DEEPSEEK_API_KEY 后获取模型生成的路线提示。",
    }
