from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy import text


def map_severity_from_hazards(hazards: list[dict[str, Any]]) -> str:
    """地图标记颜色：critical / warning / ok（与 hazards_from_thresholds 的 severity 对齐）。"""
    if not hazards:
        return "ok"
    worst = 0
    for h in hazards:
        if not isinstance(h, dict):
            continue
        s = (h.get("severity") or "").lower()
        if s == "critical":
            worst = max(worst, 4)
        elif s == "high":
            worst = max(worst, 3)
        elif s == "medium":
            worst = max(worst, 2)
        else:
            worst = max(worst, 1)
    if worst >= 4:
        return "critical"
    if worst >= 3:
        return "warning"
    return "ok"


def hazards_from_thresholds(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """与 demo 逻辑一致的阈值隐患列表（用于入库 ingest 规则，不调用 LLM）。"""
    hazards: list[dict[str, Any]] = []
    seen_loc: set[str] = set()
    for r in rows:
        n = r.get("_normalized") or {}
        h2s = n.get("hydrogen_sulfide_ppm")
        ch4 = n.get("methane_ppm")
        loc = f"{r.get('region', '?')} / {r.get('sensor_id', '?')}"
        if h2s is not None and h2s > 10 and loc not in seen_loc:
            seen_loc.add(loc)
            hazards.append(
                {
                    "location": loc,
                    "root_cause": "硫化氢浓度显著升高，可能存在泄漏或通风不足",
                    "severity": "critical",
                    "description": f"H2S 读数约 {h2s} ppm（规则引擎）",
                }
            )
        elif ch4 is not None and ch4 > 3 and loc not in seen_loc:
            seen_loc.add(loc)
            hazards.append(
                {
                    "location": loc,
                    "root_cause": "甲烷浓度偏高，存在燃爆风险窗口",
                    "severity": "high",
                    "description": f"CH4 约 {ch4} ppm（规则引擎）",
                }
            )
    return hazards


def hazards_from_latest_per_sensor(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """仅按各 sensor_id 最新一条读数做阈值判断，用于地图「当前态势」着色，避免历史尖峰把整站标为危险。"""
    if not rows:
        return []
    by_sid: dict[str, dict[str, Any]] = {}
    for r in rows:
        sid = (r.get("sensor_id") or "").strip() or "__default__"
        by_sid[sid] = r
    return hazards_from_thresholds(list(by_sid.values()))


def insert_hazard_alerts(conn: Any, hazards: list[dict[str, Any]], source: str) -> int:
    """将 hazards 写入 alerts 表；返回插入条数。"""
    n = 0
    for h in hazards:
        if not isinstance(h, dict):
            continue
        payload_sql = (
            ":payload"
            if conn.engine.dialect.name == "sqlite"
            else "CAST(:payload AS JSONB)"
        )
        conn.execute(
            text(
                f"""
                INSERT INTO alerts (alert_id, severity, parameter, value, recommendation, payload)
                VALUES (:alert_id, :severity, :parameter, :value, :recommendation, {payload_sql})
                """
            ),
            {
                "alert_id": f"{source}-{uuid.uuid4().hex[:12]}",
                "severity": h.get("severity"),
                "parameter": "hazard",
                "value": None,
                "recommendation": (h.get("description") or "")[:4000],
                "payload": json.dumps({**h, "_source": source}, ensure_ascii=False),
            },
        )
        n += 1
    return n
