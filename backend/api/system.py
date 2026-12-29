"""系统级接口：版本、接口清单与自检，用于快速定位问题。"""
from __future__ import annotations

import platform
from datetime import datetime
from pathlib import Path

from flask import Blueprint, current_app, jsonify
from sqlalchemy import text

from oilfield_core import ai_config, monitoring_store

bp = Blueprint("system_api", __name__, url_prefix="/api")

BACKEND_ROOT = Path(__file__).resolve().parents[1]
_COUNT_TABLES = ("sensor_readings", "alerts", "analysis_reports", "worker_vitals")


def _ai_view() -> dict:
    ai_config.reload_dotenv()
    return ai_config.public_config()


def _source_label(source: str) -> str:
    return {"saved": "界面配置", "env": "环境变量", "none": "未配置"}.get(source, source or "未配置")


def _engine():
    return current_app.extensions.get("engine")


def _count(table: str) -> int | None:
    engine = _engine()
    if engine is None:
        return None
    try:
        with engine.begin() as conn:
            return int(conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar() or 0)
    except Exception:
        return None


@bp.get("/meta")
def api_meta():
    """服务版本、运行环境、AI 模型与数据量概览。"""
    started = current_app.extensions.get("started_at")
    counts = {name: _count(name) for name in _COUNT_TABLES}
    ai = _ai_view()
    effective = ai.get("effective") or {}
    return jsonify(
        {
            "version": current_app.extensions.get("version", "1.0.0"),
            "python": platform.python_version(),
            "platform": platform.platform(),
            "database": current_app.extensions.get("database", ""),
            "started_at": started.isoformat(timespec="seconds") if started else "",
            "llm_provider": effective.get("provider"),
            "llm_provider_label": effective.get("provider_label"),
            "llm_model": effective.get("model"),
            "llm_source": _source_label(effective.get("source")),
            "llm_profiles": len(ai.get("profiles") or []),
            "counts": {
                "sensor_readings": counts["sensor_readings"],
                "alerts": counts["alerts"],
                "analysis_reports": counts["analysis_reports"],
                "worker_vitals": counts["worker_vitals"],
            },
        }
    )


@bp.get("/routes")
def api_routes():
    """列出所有可用接口，便于排查路径与参数。"""
    items = []
    for rule in current_app.url_map.iter_rules():
        if rule.endpoint == "static":
            continue
        methods = sorted(m for m in rule.methods if m not in ("HEAD", "OPTIONS"))
        if not methods:
            continue
        func = current_app.view_functions.get(rule.endpoint)
        doc = (func.__doc__ or "").strip().splitlines()[0] if func and func.__doc__ else ""
        items.append(
            {
                "rule": rule.rule,
                "methods": methods,
                "endpoint": rule.endpoint,
                "summary": doc,
            }
        )
    items.sort(key=lambda item: (item["rule"], ",".join(item["methods"])))
    return jsonify({"count": len(items), "routes": items})


def _check(name: str, ok: bool, detail: str) -> dict:
    return {"name": name, "ok": bool(ok), "detail": detail}


@bp.get("/diagnostics")
def api_diagnostics():
    """自检：数据库、站点配置、监测存储、大模型配置与前端产物。"""
    checks = []

    engine = _engine()
    try:
        with engine.begin() as conn:
            conn.execute(text("SELECT COUNT(*) FROM sensor_readings")).scalar()
        checks.append(_check("数据库连接", True, current_app.extensions.get("database", "")))
    except Exception as exc:  # noqa: BLE001 - 诊断需要返回具体原因
        checks.append(_check("数据库连接", False, str(exc)))

    sites_path = BACKEND_ROOT / "data" / "oilfield_sites.json"
    try:
        import json

        sites = json.loads(sites_path.read_text(encoding="utf-8")).get("sites", [])
        checks.append(_check("站点配置", bool(sites), f"{sites_path.name} · {len(sites)} 个站点"))
    except Exception as exc:  # noqa: BLE001
        checks.append(_check("站点配置", False, str(exc)))

    try:
        state = monitoring_store.load()
        checks.append(
            _check(
                "监测存储",
                True,
                f"点位 {len(state.get('sites', []))} · 报警 {len(state.get('alarms', []))}",
            )
        )
    except Exception as exc:  # noqa: BLE001
        checks.append(_check("监测存储", False, str(exc)))

    try:
        ai = _ai_view()
        effective = ai.get("effective") or {}
        if effective.get("available"):
            detail = (
                f"{effective.get('provider_label')} · {effective.get('model')} · "
                f"来源 {_source_label(effective.get('source'))} · 档案 {len(ai.get('profiles') or [])} 份"
            )
            checks.append(_check("大模型配置", True, detail))
        else:
            checks.append(_check("大模型配置", True, "未配置可用模型，将使用规则引擎（可在 AI 配置窗口添加）"))
    except Exception as exc:  # noqa: BLE001 - 诊断需要返回具体原因
        checks.append(_check("大模型配置", False, f"读取 AI 配置失败：{exc}"))

    index = BACKEND_ROOT / "web" / "app" / "index.html"
    checks.append(_check("前端产物", index.is_file(), str(index.relative_to(BACKEND_ROOT))))

    return jsonify(
        {
            "ok": all(check["ok"] for check in checks),
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "checks": checks,
        }
    )
