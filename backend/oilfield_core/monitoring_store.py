"""监测状态存储（原 Java 桌面看板的数据源）——JSON 文件 + 校验 + 聚合。

被 Web 端 `backend/web/monitor/` 复用：设备点位、报警、计量配置都读写这里的
`backend/data/monitoring.json`，字段语义与桌面看板一致：
    site  = {id, name, type, status, pressure, flow, temperature}
    alarm = {id, site, level, message, time, acknowledged}
"""
from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import datetime
from pathlib import Path

STATUSES = ("运行", "检修", "报警", "停机")
LEVELS = ("高", "中", "低")
SITE_TYPES = (
    "单井",
    "水源井",
    "注水井",
    "集输站",
    "锅炉设备",
    "联合站",
    "计量点",
)

_LOCK = threading.RLock()


class MonitoringError(ValueError):
    """请求参数或状态文件不合法。"""


def default_path() -> Path:
    backend_root = Path(__file__).resolve().parents[1]
    return backend_root / "data" / "monitoring.json"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def load(path: Path | None = None) -> dict:
    path = path or default_path()
    with _LOCK:
        if not path.is_file():
            return {"sites": [], "alarms": []}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise MonitoringError(f"无法读取监测状态：{exc}") from exc
    if not isinstance(data, dict):
        raise MonitoringError("监测状态必须是 JSON 对象")
    data.setdefault("sites", [])
    data.setdefault("alarms", [])
    if not isinstance(data["sites"], list) or not isinstance(data["alarms"], list):
        raise MonitoringError("sites / alarms 必须是数组")
    return data


def save(state: dict, path: Path | None = None) -> None:
    path = path or default_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(state, ensure_ascii=False, indent=2)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with _LOCK:
        tmp.write_text(payload, encoding="utf-8")
        os.replace(tmp, path)


def _number(value, field: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise MonitoringError(f"{field} 必须是数字") from exc
    if number < 0:
        raise MonitoringError(f"{field} 不能为负数")
    return round(number, 2)


def normalize_site(payload: dict, existing: dict | None = None) -> dict:
    if not isinstance(payload, dict):
        raise MonitoringError("站点数据必须是对象")
    base = dict(existing or {})
    name = str(payload.get("name", base.get("name", ""))).strip()
    if not name:
        raise MonitoringError("站点名称不能为空")
    site_type = str(payload.get("type", base.get("type", "计量点"))).strip()
    if site_type not in SITE_TYPES:
        raise MonitoringError(f"未知站点类型：{site_type}")
    status = str(payload.get("status", base.get("status", "运行"))).strip()
    if status not in STATUSES:
        raise MonitoringError(f"未知状态：{status}")
    return {
        "id": str(base.get("id") or payload.get("id") or f"meter-{uuid.uuid4().hex[:8]}"),
        "name": name,
        "type": site_type,
        "status": status,
        "pressure": _number(payload.get("pressure", base.get("pressure", 0)), "压力"),
        "flow": _number(payload.get("flow", base.get("flow", 0)), "流量"),
        "temperature": _number(payload.get("temperature", base.get("temperature", 0)), "温度"),
    }


def upsert_site(state: dict, payload: dict) -> dict:
    sites = state.setdefault("sites", [])
    site_id = str(payload.get("id") or "").strip()
    existing = next((s for s in sites if str(s.get("id")) == site_id), None)
    if existing is None:
        site = normalize_site(payload)
        sites.append(site)
        return site
    site = normalize_site(payload, existing)
    sites[sites.index(existing)] = site
    return site


def set_status(state: dict, site_id: str, status: str) -> dict:
    if status not in STATUSES:
        raise MonitoringError(f"未知状态：{status}")
    for site in state.get("sites", []):
        if str(site.get("id")) == str(site_id):
            site["status"] = status
            return site
    raise MonitoringError(f"未找到点位：{site_id}")


def get_site(state: dict, site_id: str) -> dict:
    for site in state.get("sites", []):
        if str(site.get("id")) == str(site_id):
            return site
    raise MonitoringError(f"未找到点位：{site_id}")


def delete_site(state: dict, site_id: str) -> dict:
    sites = state.get("sites", [])
    for site in sites:
        if str(site.get("id")) == str(site_id):
            sites.remove(site)
            return site
    raise MonitoringError(f"未找到点位：{site_id}")


def acknowledge(state: dict, alarm_id: str) -> dict:
    for alarm in state.get("alarms", []):
        if str(alarm.get("id")) == str(alarm_id):
            alarm["acknowledged"] = True
            return alarm
    raise MonitoringError(f"未找到报警：{alarm_id}")


def add_alarm(state: dict, payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise MonitoringError("报警数据必须是对象")
    level = str(payload.get("level", "中")).strip()
    if level not in LEVELS:
        raise MonitoringError(f"未知报警级别：{level}")
    message = str(payload.get("message", "")).strip()
    if not message:
        raise MonitoringError("报警内容不能为空")
    alarm = {
        "id": f"alarm-{uuid.uuid4().hex[:8]}",
        "site": str(payload.get("site", "")).strip() or "未知点位",
        "level": level,
        "message": message,
        "time": _now(),
        "acknowledged": False,
    }
    state.setdefault("alarms", []).insert(0, alarm)
    return alarm


def import_json(text: str) -> dict:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise MonitoringError(f"JSON 解析失败：{exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("sites"), list):
        raise MonitoringError("导入内容需要包含 sites 数组")
    sites = []
    for index, row in enumerate(data["sites"]):
        if not isinstance(row, dict):
            raise MonitoringError(f"第 {index + 1} 个站点不是对象")
        try:
            sites.append(normalize_site(row, row))
        except MonitoringError as exc:
            raise MonitoringError(f"第 {index + 1} 个站点：{exc}") from exc
    alarms = []
    for index, row in enumerate(data.get("alarms") or []):
        if not isinstance(row, dict):
            raise MonitoringError(f"第 {index + 1} 条报警不是对象")
        level = str(row.get("level", "中"))
        if level not in LEVELS:
            raise MonitoringError(f"第 {index + 1} 条报警级别不合法")
        alarms.append(
            {
                "id": str(row.get("id") or f"alarm-{uuid.uuid4().hex[:8]}"),
                "site": str(row.get("site", "")),
                "level": level,
                "message": str(row.get("message", "")),
                "time": str(row.get("time") or _now()),
                "acknowledged": bool(row.get("acknowledged", False)),
            }
        )
    return {"sites": sites, "alarms": alarms}


def summary(state: dict) -> dict:
    sites = state.get("sites", [])
    alarms = state.get("alarms", [])
    running = sum(1 for s in sites if s.get("status") == "运行")
    return {
        "sites": len(sites),
        "running": running,
        "maintenance": sum(1 for s in sites if s.get("status") == "检修"),
        "unacknowledged": sum(1 for a in alarms if not a.get("acknowledged")),
        "total_flow": round(sum(float(s.get("flow") or 0) for s in sites), 2),
        "total_pressure": round(sum(float(s.get("pressure") or 0) for s in sites), 2),
        "updated_at": _now(),
    }


def page(state: dict) -> dict:
    """数据 + 聚合，供 GET /api/monitoring/state 直接返回。"""
    return {"sites": state.get("sites", []), "alarms": state.get("alarms", []), "summary": summary(state)}
