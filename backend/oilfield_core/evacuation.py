from __future__ import annotations

import re
from typing import Any

EVAC_FALLBACK_BY_KEYWORD: list[tuple[str, list[str]]] = [
    (
        "沙漠|荒漠|塔克拉玛干|干燥",
        [
            "立即向上风向或侧上风向撤离，避免低洼与背风死角。",
            "佩戴正压式呼吸器，禁止摘除直至到达安全集合点。",
            "避开沙质地表车辆辙印与管沟，防止绊倒与二次泄漏聚集。",
        ],
    ),
    (
        "山地|高湿|西南",
        [
            "沿主逃生廊道向标高较高、通风良好平台撤离。",
            "注意湿滑平台与梯道，扶稳护栏，避免单人抄近道穿越设备区。",
            "到达集合点后清点人数，报告风向与可见泄漏点位置。",
        ],
    ),
    (
        "黄土|丘陵",
        [
            "沿硬化道路撤离，远离陡坎与冲沟，防止坍塌与滑坠。",
            "若见黄色扬尘或能见度下降，低姿快速通过并报告中控。",
        ],
    ),
    (
        "滨海|盐雾",
        [
            "向陆侧上风向集合点撤离，注意电气设备凝露导致的滑倒风险。",
        ],
    ),
]


def severity_rank(s: str) -> int:
    return {"low": 1, "medium": 2, "high": 3, "critical": 4}.get(
        (s or "").lower().strip(), 0
    )


def merge_evacuation_plans(
    parsed: dict[str, Any], terrain: str
) -> tuple[list[str], list[str], list[str]]:
    model_steps: list[str] = []
    raw = parsed.get("recommended_evacuation")
    if isinstance(raw, list):
        model_steps = [str(x).strip() for x in raw if str(x).strip()]
    elif isinstance(raw, str) and raw.strip():
        model_steps = [raw.strip()]

    max_sev = 0
    for h in parsed.get("hazards") or []:
        if isinstance(h, dict):
            max_sev = max(max_sev, severity_rank(str(h.get("severity", ""))))

    fallback: list[str] = []
    if max_sev >= 3 or not model_steps:
        for pattern, steps in EVAC_FALLBACK_BY_KEYWORD:
            if re.search(pattern, terrain):
                fallback = list(steps)
                break
        if not fallback:
            fallback = [
                "沿上风向撤离至最近集合点，途中禁止使用非防爆通信设备。",
                "到达安全区后向值班长报告区域、人数与传感器读数。",
            ]

    seen: set[str] = set()
    merged: list[str] = []
    sources: list[str] = []
    for s in model_steps:
        if s and s not in seen:
            seen.add(s)
            merged.append(s)
            sources.append("model")
    for s in fallback:
        if s and s not in seen:
            seen.add(s)
            merged.append(s)
            sources.append("preset")
    return model_steps, merged, sources
