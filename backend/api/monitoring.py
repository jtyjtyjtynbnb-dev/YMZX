"""生产监控接口：点位、报警、计量配置（读写 backend/data/monitoring.json）。"""
from __future__ import annotations

import json
import threading

from flask import Blueprint, Response, jsonify, request

from oilfield_core import monitoring_store

bp = Blueprint("monitoring_api", __name__, url_prefix="/api/monitoring")

_lock = threading.Lock()


def _mutate(mutator):
    with _lock:
        state = monitoring_store.load()
        result = mutator(state)
        monitoring_store.save(state)
        return result, monitoring_store.page(state)


def _bad(exc: monitoring_store.MonitoringError):
    return jsonify({"ok": False, "error": str(exc)}), 400


@bp.get("/state")
def api_state():
    """监测状态：点位、报警与聚合指标。"""
    try:
        state = monitoring_store.load()
    except monitoring_store.MonitoringError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500
    return jsonify(monitoring_store.page(state))


@bp.get("/sites/<site_id>")
def api_get_site(site_id: str):
    """读取单个点位。"""
    try:
        state = monitoring_store.load()
        return jsonify({"ok": True, "site": monitoring_store.get_site(state, site_id)})
    except monitoring_store.MonitoringError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404


@bp.post("/sites")
def api_upsert_site():
    """新增或更新点位（无 id 视为新增）。"""
    payload = request.get_json(silent=True) or {}
    try:
        site, snapshot = _mutate(lambda state: monitoring_store.upsert_site(state, payload))
    except monitoring_store.MonitoringError as exc:
        return _bad(exc)
    return jsonify({"ok": True, "site": site, "state": snapshot})


@bp.delete("/sites/<site_id>")
def api_delete_site(site_id: str):
    """删除点位。"""
    try:
        site, snapshot = _mutate(lambda state: monitoring_store.delete_site(state, site_id))
    except monitoring_store.MonitoringError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404
    return jsonify({"ok": True, "deleted": site, "state": snapshot})


@bp.post("/sites/<site_id>/status")
def api_site_status(site_id: str):
    """切换点位状态（运行 / 检修 / 报警 / 停机）。"""
    payload = request.get_json(silent=True) or {}
    status = str(payload.get("status") or "").strip()
    try:
        site, snapshot = _mutate(lambda state: monitoring_store.set_status(state, site_id, status))
    except monitoring_store.MonitoringError as exc:
        return _bad(exc)
    return jsonify({"ok": True, "site": site, "state": snapshot})


@bp.post("/sites/enable_all")
def api_enable_all():
    """批量启用所有非运行点位。"""

    def _enable(state):
        count = 0
        for site in state.get("sites", []):
            if site.get("status") != "运行":
                site["status"] = "运行"
                count += 1
        return count

    try:
        count, snapshot = _mutate(_enable)
    except monitoring_store.MonitoringError as exc:
        return _bad(exc)
    return jsonify({"ok": True, "enabled": count, "state": snapshot})


@bp.post("/alarms")
def api_add_alarm():
    """新增报警（演示 / 联调用）。"""
    payload = request.get_json(silent=True) or {}
    try:
        alarm, snapshot = _mutate(lambda state: monitoring_store.add_alarm(state, payload))
    except monitoring_store.MonitoringError as exc:
        return _bad(exc)
    return jsonify({"ok": True, "alarm": alarm, "state": snapshot})


@bp.post("/alarms/<alarm_id>/ack")
def api_ack_alarm(alarm_id: str):
    """确认报警。"""
    try:
        alarm, snapshot = _mutate(lambda state: monitoring_store.acknowledge(state, alarm_id))
    except monitoring_store.MonitoringError as exc:
        return _bad(exc)
    return jsonify({"ok": True, "alarm": alarm, "state": snapshot})


@bp.get("/export")
def api_export():
    """导出 monitoring.json。"""
    try:
        state = monitoring_store.load()
    except monitoring_store.MonitoringError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500
    return Response(
        json.dumps(state, ensure_ascii=False, indent=2),
        mimetype="application/json",
        headers={"Content-Disposition": 'attachment; filename="monitoring.json"'},
    )


@bp.post("/import")
def api_import():
    """导入配置：请求体 {"json": "..."} 或原始 JSON 文本，整体替换。"""
    payload = request.get_json(silent=True)
    raw = payload["json"] if isinstance(payload, dict) and isinstance(payload.get("json"), str) else ""
    if not raw:
        raw = request.get_data(as_text=True) or ""
    try:
        imported = monitoring_store.import_json(raw)
        snapshot = monitoring_store.page(imported)
        monitoring_store.save(imported)
    except monitoring_store.MonitoringError as exc:
        return _bad(exc)
    return jsonify({"ok": True, "imported": len(imported["sites"]), "state": snapshot})
