"""Flask backend for YMZX — 传感器入库、规则告警、DeepSeek 分析与报告落库（不依赖外部业务系统）。"""
from __future__ import annotations

import io
import csv
import json
import logging
import logging.handlers
import os
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import requests
from flask import Flask, Response, g, jsonify, redirect, request, send_from_directory
from prometheus_flask_exporter import PrometheusMetrics
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from oilfield_core import monitoring_store
from oilfield_core import (
    DASHBOARD_OVERVIEW_SYSTEM_PROMPT,
    DEFAULT_MODEL,
    ai_config,
    build_user_content,
    call_profiles_with_fallback,
    demo_local_parse_only,
    format_report_text,
    hazards_from_latest_per_sensor,
    hazards_from_thresholds,
    insert_hazard_alerts,
    map_severity_from_hazards,
    merge_evacuation_plans,
    normalize_rows_from_payload,
    normalize_sensor_row,
    h2s_from_row_dict,
)
from oilfield_core.demo_mine_oilfield import (
    build_mine_oilfield_sensor_rows,
    build_mine_oilfield_worker_vitals,
)
from api import register_api

LOG = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

BACKEND_ROOT = Path(__file__).resolve().parent

# 结构化日志：控制台 + 轮转文件，便于事后按 request_id 定位问题
LOG_DIR = BACKEND_ROOT / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
_file_handler = logging.handlers.RotatingFileHandler(
    LOG_DIR / "app.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8"
)
_file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s"))
LOG.addHandler(_file_handler)

try:
    from dotenv import load_dotenv

    # 根目录 .env 先加载；backend/.env 后加载且 override=True，避免系统里「空字符串」占位导致读不到本地密钥
    _root_env = BACKEND_ROOT.parent / ".env"
    if _root_env.is_file():
        load_dotenv(_root_env, override=False, encoding="utf-8-sig")
    _be_env = BACKEND_ROOT / ".env"
    if _be_env.is_file():
        load_dotenv(_be_env, override=True, encoding="utf-8-sig")
except ImportError:
    LOG.warning(
        "未安装 python-dotenv，已跳过 .env 加载；请 pip install python-dotenv 或在环境中导出 XFYUN_MAAS_API_KEY / DEEPSEEK_API_KEY"
    )

DEEPSEEK_API_ENDPOINT = os.environ.get("DEEPSEEK_API_ENDPOINT", "")
DEEPSEEK_API_KEY = os.environ.get("DEEPSEEK_API_KEY", "")


def _reload_dotenv_llm() -> None:
    """请求时再次合并 .env，避免启动瞬间未读到密钥、或改 .env 后未重启。"""
    ai_config.reload_dotenv()


def _llm_chain() -> list[dict]:
    """当前生效的 AI 调用链：优先档案在前，其余启用档案依次回退。"""
    _reload_dotenv_llm()
    return ai_config.effective_chain()


def _resolve_llm_provider() -> str | None:
    """返回当前首选 AI 的 preset 标识（如 deepseek / xfyun_maas）；未配置时为 None。"""
    chain = _llm_chain()
    return chain[0]["preset"] if chain else None


_raw_db = os.environ.get("DATABASE_URL", "").strip()
if not _raw_db:
    # 无 Docker / 无 PostgreSQL 时：本地 SQLite 单文件，无需 psycopg2
    _sqlite_path = (BACKEND_ROOT / "data" / "oilfield_local.db").resolve()
    _sqlite_path.parent.mkdir(parents=True, exist_ok=True)

    def _sqlite_creator():
        return sqlite3.connect(str(_sqlite_path), check_same_thread=False)

    DB_URL = f"sqlite:///{_sqlite_path.as_posix()}"
    IS_SQLITE = True
    # NullPool：每次请求独立连接并正确关闭，避免 Flask 多线程 + 默认池与 SQLite 组合出现「closed database」
    engine = create_engine(
        "sqlite://", creator=_sqlite_creator, future=True, poolclass=NullPool
    )
elif _raw_db.startswith("sqlite"):
    DB_URL = _raw_db
    IS_SQLITE = True
    engine = create_engine(
        DB_URL,
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=NullPool,
    )
else:
    DB_URL = _raw_db
    IS_SQLITE = False
    engine = create_engine(DB_URL, future=True)


def _json_sql_param(name: str) -> str:
    return f":{name}" if IS_SQLITE else f"CAST(:{name} AS JSONB)"


app = Flask(__name__)
metrics = PrometheusMetrics(app, path="/metrics")

# 供 API 蓝图与诊断页使用的运行时信息
app.extensions["engine"] = engine
app.extensions["version"] = "1.0.0"
app.extensions["started_at"] = datetime.now()
app.extensions["database"] = ("SQLite · " + DB_URL.rsplit("/", 1)[-1]) if IS_SQLITE else "PostgreSQL"
register_api(app)

APP_WEB_DIR = BACKEND_ROOT / "web" / "app"

EVAC_GEO_PATH = BACKEND_ROOT / "data" / "evac_routes.geojson"

_evac_routes_cache: dict | None = None


def _load_evac_routes() -> dict:
    global _evac_routes_cache
    if _evac_routes_cache is not None:
        return _evac_routes_cache
    if not EVAC_GEO_PATH.is_file():
        _evac_routes_cache = {"type": "FeatureCollection", "features": []}
        return _evac_routes_cache
    with open(EVAC_GEO_PATH, encoding="utf-8") as f:
        _evac_routes_cache = json.load(f)
    return _evac_routes_cache


def _oilfield_sites_path() -> Path:
    return BACKEND_ROOT / "data" / "oilfield_sites.json"


def _load_sites_config() -> dict:
    path = _oilfield_sites_path()
    if not path.is_file():
        LOG.warning("oilfield_sites.json not found at %s", path)
        return {"sites": [], "synthetic": True}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _reading_row_to_normalized(d: dict, terrain_fb: str = "") -> dict:
    ts = d.get("ts")
    ts_s = (
        ts.isoformat()
        if ts is not None and hasattr(ts, "isoformat")
        else (str(ts) if ts is not None else "")
    )

    def sf(x):
        return "" if x is None else str(x)

    raw = {
        "timestamp": ts_s,
        "region": sf(d.get("region")),
        "sensor_id": sf(d.get("sensor_id")),
        "methane_ppm": sf(d.get("methane_ppm")),
        "hydrogen_sulfide_ppm": sf(d.get("hydrogen_sulfide_ppm")),
        "co2_ppm": sf(d.get("co2_ppm")),
        "temperature_c": sf(d.get("temperature_c")),
        "humidity_pct": sf(d.get("humidity_pct")),
    }
    terrain = str(d.get("terrain_feature") or terrain_fb or "")
    return normalize_sensor_row(raw, terrain)


def _ts_to_iso(value) -> str | None:
    """把时间列统一成 ISO 字符串：datetime 直接序列化，SQLite 里读出的 TEXT 原样返回。"""
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    text_value = str(value).strip()
    return text_value or None


def _ts_chart_label(value) -> str | None:
    """地图曲线的横轴短标签：`2026-11-08T06:58:05Z` → `11-08 06:58`。"""
    iso = _ts_to_iso(value)
    if not iso:
        return None
    cleaned = iso.replace("T", " ")
    if len(cleaned) >= 16 and cleaned[4] == "-" and cleaned[7] == "-":
        return cleaned[5:16]
    return iso


def _site_by_id(site_id: str) -> dict | None:
    cfg = _load_sites_config()
    for s in cfg.get("sites") or []:
        if s.get("id") == site_id:
            return s
    return None
_schema_initialized = False
_schema_lock = threading.Lock()


def ensure_schema() -> None:
    global _schema_initialized
    if _schema_initialized:
        return
    with _schema_lock:
        if _schema_initialized:
            return
        with engine.begin() as conn:
            if IS_SQLITE:
                _ensure_schema_sqlite(conn)
            else:
                _ensure_schema_postgres(conn)
        _schema_initialized = True


def _ensure_schema_sqlite(conn) -> None:
    """本地演示用 SQLite（与 PostgreSQL 列语义对齐，JSON 列用 TEXT 存字符串）。"""
    stmts = [
        """
        CREATE TABLE IF NOT EXISTS sensor_readings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TIMESTAMP,
            region TEXT,
            sensor_id TEXT,
            methane_ppm REAL,
            hydrogen_sulfide_ppm REAL,
            co2_ppm REAL,
            temperature_c REAL,
            humidity_pct REAL,
            terrain_feature TEXT,
            raw TEXT,
            ingested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_sensor_ts ON sensor_readings (ts DESC)",
        "CREATE INDEX IF NOT EXISTS idx_sensor_region ON sensor_readings (region)",
        """
        CREATE TABLE IF NOT EXISTS alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            alert_id TEXT,
            severity TEXT,
            parameter TEXT,
            value REAL,
            recommendation TEXT,
            payload TEXT
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_alerts_time ON alerts (created_at DESC)",
        """
        CREATE TABLE IF NOT EXISTS analysis_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            terrain_feature TEXT,
            mode TEXT NOT NULL,
            model TEXT,
            report_json TEXT NOT NULL,
            merged_evacuation TEXT
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_analysis_reports_time ON analysis_reports (created_at DESC)",
        """
        CREATE TABLE IF NOT EXISTS worker_vitals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            worker_id TEXT NOT NULL,
            region TEXT,
            heart_rate_bpm REAL,
            systolic_bp REAL,
            diastolic_bp REAL,
            synthetic INTEGER DEFAULT 1,
            notes TEXT
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_worker_vitals_ts ON worker_vitals (ts DESC)",
        "CREATE INDEX IF NOT EXISTS idx_worker_vitals_region ON worker_vitals (region)",
    ]
    for s in stmts:
        conn.execute(text(s.strip()))
    for ddl in (
        "ALTER TABLE sensor_readings ADD COLUMN hydrogen_sulfide_ppm REAL",
        "ALTER TABLE sensor_readings ADD COLUMN terrain_feature TEXT",
    ):
        try:
            conn.execute(text(ddl))
        except Exception:
            pass


def _ensure_schema_postgres(conn) -> None:
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS sensor_readings (
                id SERIAL PRIMARY KEY,
                ts TIMESTAMP WITH TIME ZONE,
                region TEXT,
                sensor_id TEXT,
                methane_ppm DOUBLE PRECISION,
                hydrogen_sulfide_ppm DOUBLE PRECISION,
                co2_ppm DOUBLE PRECISION,
                temperature_c DOUBLE PRECISION,
                humidity_pct DOUBLE PRECISION,
                terrain_feature TEXT,
                raw JSONB,
                ingested_at TIMESTAMP WITH TIME ZONE DEFAULT now()
            );
            CREATE INDEX IF NOT EXISTS idx_sensor_ts ON sensor_readings (ts DESC);
            CREATE INDEX IF NOT EXISTS idx_sensor_region ON sensor_readings (region);
            """
        )
    )
    for ddl in (
        "ALTER TABLE sensor_readings ADD COLUMN IF NOT EXISTS hydrogen_sulfide_ppm DOUBLE PRECISION",
        "ALTER TABLE sensor_readings ADD COLUMN IF NOT EXISTS terrain_feature TEXT",
    ):
        conn.execute(text(ddl))
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS alerts (
                id SERIAL PRIMARY KEY,
                created_at TIMESTAMP WITH TIME ZONE DEFAULT now(),
                alert_id TEXT,
                severity TEXT,
                parameter TEXT,
                value DOUBLE PRECISION,
                recommendation TEXT,
                payload JSONB
            );
            CREATE INDEX IF NOT EXISTS idx_alerts_time ON alerts (created_at DESC);
            """
        )
    )
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS analysis_reports (
                id SERIAL PRIMARY KEY,
                created_at TIMESTAMP WITH TIME ZONE DEFAULT now(),
                terrain_feature TEXT,
                mode TEXT NOT NULL,
                model TEXT,
                report_json JSONB NOT NULL,
                merged_evacuation JSONB
            );
            CREATE INDEX IF NOT EXISTS idx_analysis_reports_time ON analysis_reports (created_at DESC);
            """
        )
    )
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS worker_vitals (
                id SERIAL PRIMARY KEY,
                ts TIMESTAMP WITH TIME ZONE DEFAULT now(),
                worker_id TEXT NOT NULL,
                region TEXT,
                heart_rate_bpm DOUBLE PRECISION,
                systolic_bp DOUBLE PRECISION,
                diastolic_bp DOUBLE PRECISION,
                synthetic BOOLEAN DEFAULT true,
                notes TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_worker_vitals_ts ON worker_vitals (ts DESC);
            CREATE INDEX IF NOT EXISTS idx_worker_vitals_region ON worker_vitals (region);
            """
        )
    )


_auto_seed_attempted = False
_auto_seed_lock = threading.Lock()


def _auto_seed_demo_data_if_needed() -> None:
    """空库时自动写入大量合成站场数据（可通过 AUTO_SEED_DEMO=0 关闭）。

    整个检查与灌数必须在同一把锁内完成：否则会在灌数事务未结束时放行其它请求，
    多线程并发访问 SQLite 易触发 sqlalchemy/sqlite3「Cannot operate on a closed database」。
    """
    global _auto_seed_attempted
    if os.environ.get("AUTO_SEED_DEMO", "1").strip().lower() in ("0", "false", "no"):
        return
    with _auto_seed_lock:
        if _auto_seed_attempted:
            return
        try:
            with engine.begin() as conn:
                raw_n = conn.execute(text("SELECT COUNT(*) FROM sensor_readings")).scalar()
            try:
                n = int(raw_n or 0)
            except (TypeError, ValueError):
                # 数据库被替换成替身（如单测 mock）时无法判断是否需要灌数，跳过即可。
                return
            if n > 0:
                return
            cfg = _load_sites_config()
            sites = cfg.get("sites") or []
            with engine.begin() as conn:
                demo_rows = _demo_sensor_rows()
                _persist_sensor_rows(conn, demo_rows, "", True)
                if sites:
                    bulk = build_mine_oilfield_sensor_rows(sites, steps=48, channels=2)
                    vit = build_mine_oilfield_worker_vitals(sites, workers_per_site=5)
                    _persist_sensor_rows(conn, bulk, "", True)
                    _insert_worker_vitals_rows(conn, vit)
                else:
                    _insert_demo_worker_vitals(conn)
            LOG.info("AUTO_SEED_DEMO: empty DB seeded with demo + bulk station rows")
        except Exception:
            LOG.exception("AUTO_SEED_DEMO failed")
        finally:
            _auto_seed_attempted = True


_API_PREFIXES = ("/api/", "/dashboard", "/analyze", "/analysis", "/sensor_readings", "/alerts")


def _wants_json() -> bool:
    return request.path.startswith(_API_PREFIXES)


@app.before_request
def _before() -> None:
    g.request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    ensure_schema()
    _auto_seed_demo_data_if_needed()


@app.after_request
def _after(response):
    request_id = getattr(g, "request_id", "")
    response.headers["X-Request-ID"] = request_id
    if response.status_code >= 400 and _wants_json():
        LOG.warning(
            "api %s %s -> %s request_id=%s",
            request.method,
            request.path,
            response.status_code,
            request_id,
        )
    return response


@app.errorhandler(404)
def _handle_404(err):
    if _wants_json():
        return (
            jsonify(
                {
                    "ok": False,
                    "error": "not found",
                    "path": request.path,
                    "request_id": getattr(g, "request_id", ""),
                }
            ),
            404,
        )
    return err


@app.errorhandler(405)
def _handle_405(err):
    if _wants_json():
        return (
            jsonify(
                {
                    "ok": False,
                    "error": "method not allowed",
                    "path": request.path,
                    "request_id": getattr(g, "request_id", ""),
                }
            ),
            405,
        )
    return err


@app.errorhandler(500)
def _handle_500(err):
    request_id = getattr(g, "request_id", "")
    original = getattr(err, "original_exception", None)
    LOG.exception("internal error request_id=%s path=%s", request_id, request.path, exc_info=original)
    if _wants_json():
        return (
            jsonify(
                {
                    "ok": False,
                    "error": "internal error",
                    "detail": str(original or err),
                    "request_id": request_id,
                }
            ),
            500,
        )
    return err


def _safe_float(x):
    try:
        if x is None or x == "":
            return None
        return float(x)
    except Exception:
        return None


def _sensor_provenance(raw_s: str | None, sensor_id: str | None) -> dict:
    """从 raw JSON 与 sensor_id 推断数据血缘（审计/演示披露，非实测判定）。"""
    out: dict = {"lineage": "unspecified", "labels": []}
    sid = (sensor_id or "").strip()
    if sid.startswith("OGW-OFP-") or sid.startswith("OGW-MINE-"):
        out["lineage"] = "synthetic_station_demo"
        out["labels"].append("demo_multi_sensor")
    if not raw_s or not isinstance(raw_s, str):
        return out
    try:
        obj = json.loads(raw_s)
    except Exception:
        return out
    if not isinstance(obj, dict):
        return out
    meta = obj.get("demo_station_meta") or obj.get("demo_mine_meta")
    if isinstance(meta, dict):
        out["lineage"] = "synthetic_station_demo"
        out["labels"].append("demo_raw_meta")
        dc = meta.get("disclaimer")
        if dc:
            out["disclaimer"] = dc
    return out


def _parse_export_dt(args, key: str) -> datetime | None:
    s = (args.get(key) or "").strip()
    if not s:
        return None
    if s.endswith("Z"):
        s = s[:-1]
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        pass
    try:
        return datetime.strptime(s[:10], "%Y-%m-%d")
    except ValueError:
        return None


def _vital_synthetic_flag(val) -> bool:
    return val is None or val is True or val == 1 or val == "1"


def _row_to_sensor_insert(r: dict, default_terrain: str) -> dict:
    ts = r.get("timestamp") or r.get("ts")
    terrain = (r.get("terrain_feature") or default_terrain or "").strip() or None
    return {
        "ts": ts,
        "region": r.get("region"),
        "sensor_id": r.get("sensor_id"),
        "methane_ppm": _safe_float(
            r.get("methane_ppm") or r.get("methane") or r.get("Methane")
        ),
        "hydrogen_sulfide_ppm": h2s_from_row_dict(r),
        "co2_ppm": _safe_float(r.get("co2_ppm") or r.get("CO2")),
        "temperature_c": _safe_float(r.get("temperature_c") or r.get("temp")),
        "humidity_pct": _safe_float(
            r.get("humidity_pct") or r.get("humidity")
        ),
        "terrain_feature": terrain,
        "raw": json.dumps(r, ensure_ascii=False),
    }


@app.route("/health")
def health():
    return jsonify(
        {
            "status": "ok",
            "time": datetime.utcnow().isoformat(),
            "llm_provider_resolved": _resolve_llm_provider(),
        }
    )


def _persist_sensor_rows(
    conn, rows: list[dict], default_terrain: str, apply_rules: bool
) -> tuple[int, int]:
    """在同一事务内写入 sensor_readings 并可选执行规则告警。"""
    inserted = 0
    normalized_for_rules: list = []
    for r in rows:
        try:
            params = _row_to_sensor_insert(r, default_terrain)
            conn.execute(
                text(
                    f"""
                INSERT INTO sensor_readings (
                    ts, region, sensor_id, methane_ppm, hydrogen_sulfide_ppm,
                    co2_ppm, temperature_c, humidity_pct, terrain_feature, raw
                )
                VALUES (
                    :ts, :region, :sensor_id, :methane_ppm, :hydrogen_sulfide_ppm,
                    :co2_ppm, :temperature_c, :humidity_pct, :terrain_feature, {_json_sql_param("raw")}
                )
                """
                ),
                {**params, "raw": params["raw"]},
            )
            inserted += 1
            sr = {k: ("" if v is None else str(v)) for k, v in r.items()}
            normalized_for_rules.append(
                normalize_sensor_row(sr, default_terrain or "")
            )
        except Exception:
            LOG.exception("failed to insert row, skipping")

    rules_inserted = 0
    if apply_rules and normalized_for_rules:
        hz = hazards_from_thresholds(normalized_for_rules)
        if hz:
            rules_inserted = insert_hazard_alerts(conn, hz, "ingest_rule")
    return inserted, rules_inserted


def _demo_sensor_rows() -> list[dict]:
    """与 oilfield_sites.json 中 region 对齐的合成时序，含可触发规则的读数。"""
    now = datetime.utcnow()
    rows: list[dict] = []

    def pt(region: str, sid: str, minutes_ago: int, ch4: float, h2s: float, t: float, h: float, terr: str):
        ts = (now - timedelta(minutes=minutes_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
        rows.append(
            {
                "timestamp": ts,
                "region": region,
                "sensor_id": sid,
                "methane_ppm": ch4,
                "hydrogen_sulfide_ppm": h2s,
                "temperature_c": t,
                "humidity_pct": h,
                "terrain_feature": terr,
            }
        )

    # Region-1：先高后降，最新读数回到常态（地图按「各传感器最新值」着色）
    for i, (ch4, h2s) in enumerate([(1.35, 8.5), (1.25, 5.2), (1.1, 2.8), (1.0, 0.9), (0.88, 0.35), (0.72, 0.16)]):
        pt("Region-1", "S-R1-A", 60 - i * 8, ch4, h2s, 22 + i * 0.2, 40 + i, "新疆荒漠区（演示）")
    # Region-2：甲烷先升后降，最新低于 high 阈值
    for i, (ch4, h2s) in enumerate([(3.5, 0.35), (3.0, 0.28), (2.4, 0.22), (1.8, 0.18), (1.2, 0.12), (0.75, 0.09)]):
        pt("Region-2", "S-R2-B", 55 - i * 7, ch4, h2s, 24.0, 62.0, "西南高湿山地（演示）")
    # 若干其它区域：正常背景
    pt("Ordos-Demo", "S-OD-1", 30, 0.6, 0.15, 18.0, 35.0, "黄土高原丘陵")
    pt("Tarim-Demo", "S-TM-1", 25, 0.7, 0.2, 26.0, 22.0, "塔克拉玛干周缘")
    for i, (ch4, h2s) in enumerate([(5.5, 7.2), (4.0, 3.8), (2.8, 1.4), (1.6, 0.45), (0.95, 0.14)]):
        pt("Tarim-Demo", "S-TM-LK", 55 - i * 10, ch4, h2s, 25.0 + i * 0.12, 20 + i, "塔克拉玛干周缘")
    for i, (ch4, h2s) in enumerate([(6.2, 8.0), (4.5, 3.2), (2.8, 1.0), (1.5, 0.3), (0.8, 0.11)]):
        pt("Junggar-Demo", "S-JG-LK", 52 - i * 10, ch4, h2s, 19.0, 30 + i * 2, "准噶尔盆地（演示）")
    pt("Bohai-Demo", "S-BH-1", 20, 0.9, 0.25, 20.0, 70.0, "东部滨海盐雾")
    pt("Changqing-Demo", "S-CQ-1", 15, 0.55, 0.1, 16.0, 45.0, "黄土高原")
    # 更多示意站点：短时序，便于地图与看板「有颜色、有数」
    extra = [
        ("Songliao-Demo", "S-SL-1", "松嫩平原"),
        ("Junggar-Demo", "S-JG-1", "西北干旱区"),
        ("Qaidam-Demo", "S-QD-1", "高原干旱"),
        ("Sichuan-Demo", "S-SC-1", "西南山地"),
        ("Liaohe-Demo", "S-LH-1", "下辽河平原"),
        ("Daqing-Demo", "S-DQ-1", "松嫩平原"),
        ("Hexi-Demo", "S-HX-1", "走廊干旱"),
        ("Jianghan-Demo", "S-JH-1", "平原高湿"),
        ("Beibu-Demo", "S-BB-1", "南亚热带滨海"),
        ("Yanan-Demo", "S-YA-1", "黄土高原丘陵"),
        ("Erlian-Demo", "S-EL-1", "草原带"),
        ("Zhoushan-Demo", "S-ZS-1", "海岛盐雾"),
    ]
    for region, sid_prefix, terr in extra:
        for i, (ch4, h2s) in enumerate([(0.45, 0.08), (0.55, 0.1), (0.62, 0.11), (0.58, 0.09), (0.5, 0.12), (0.48, 0.07)]):
            pt(region, f"{sid_prefix}-{i}", 58 - i * 9, ch4, h2s, 18.0 + i * 0.4, 40 + i * 2, terr)
    # 多数新疆点最新读数正常；仅少数保留「末端仍偏高」供演示告警（Korla、Ruoqiang）
    xj_leak_rows = [
        ("XJ-Karamay-Demo", "S-XJ-KLM", "新疆·克拉玛依（演示）", [(1.8, 3.2), (1.4, 1.5), (1.0, 0.6), (0.75, 0.22), (0.58, 0.1)]),
        ("XJ-Korla-Demo", "S-XJ-KRL", "新疆·库尔勒（演示）", [(0.55, 0.12), (2.0, 0.8), (4.5, 4.0), (7.2, 11.5)]),
        ("XJ-Hami-Demo", "S-XJ-HM", "新疆·哈密（演示）", [(1.2, 2.0), (0.95, 0.9), (0.72, 0.35), (0.55, 0.12)]),
        ("XJ-Kuqa-Demo", "S-XJ-KQ", "新疆·库车（演示）", [(1.5, 2.5), (1.1, 1.0), (0.82, 0.4), (0.6, 0.15)]),
        ("XJ-Aksu-Demo", "S-XJ-AKS", "新疆·阿克苏（演示）", [(1.0, 1.6), (0.85, 0.7), (0.65, 0.28), (0.5, 0.1)]),
        ("XJ-Urumqi-Demo", "S-XJ-WLMQ", "新疆·乌鲁木齐周界（演示）", [(0.9, 0.45), (0.7, 0.25), (0.55, 0.12), (0.48, 0.08)]),
        ("XJ-Ruoqiang-Demo", "S-XJ-RQ", "新疆·若羌（演示）", [(0.6, 0.15), (2.8, 1.2), (6.0, 6.5), (9.5, 14.0)]),
        ("XJ-Shihezi-Demo", "S-XJ-SHZ", "新疆·石河子（演示）", [(1.1, 1.8), (0.88, 0.75), (0.68, 0.3), (0.52, 0.11)]),
        ("XJ-Tacheng-Demo", "S-XJ-TC", "新疆·塔城（演示）", [(0.72, 0.55), (0.58, 0.22), (0.48, 0.1)]),
        ("XJ-Yining-Demo", "S-XJ-YL", "新疆·伊犁（演示）", [(0.65, 0.4), (0.52, 0.18), (0.45, 0.09)]),
        ("XJ-Altay-Demo", "S-XJ-ALT", "新疆·阿勒泰（演示）", [(0.58, 0.35), (0.48, 0.14), (0.42, 0.08)]),
        ("XJ-Changji-Demo", "S-XJ-CJ", "新疆·昌吉（演示）", [(0.82, 0.48), (0.62, 0.22), (0.5, 0.11), (0.4, 0.07)]),
    ]
    for region, sid, terr, series in xj_leak_rows:
        for i, (ch4, h2s) in enumerate(series):
            pt(region, f"{sid}-{i}", 70 - i * 12, ch4, h2s, 22.0 + (i % 3) * 0.4, 28 + i * 2, terr)
    nationwide_more = [
        ("GD-Huizhou-Demo", "S-GD-HZ", "粤东滨海"),
        ("FJ-Meizhou-Demo", "S-FJ-MZ", "闽南沿海"),
        ("SH-Chemical-Demo", "S-SH-CH", "长江口滨海"),
        ("JS-Nantong-Demo", "S-JS-NT", "苏北滨海"),
        ("TJ-Nangang-Demo", "S-TJ-NG", "渤海西岸"),
        ("HN-Puyang-Demo", "S-HN-PY", "华北平原"),
        ("SX-Jincheng-Demo", "S-SX-JC", "太行山南麓"),
        ("HB-Qianjiang-Demo", "S-HB-QJ", "两湖平原"),
        ("HN-Yueyang-Demo", "S-HN-YY", "洞庭湖平原"),
        ("AH-Anqing-Demo", "S-AH-AQ", "皖江沿岸"),
        ("YN-Puer-Demo", "S-YN-PE", "滇西南山前"),
        ("GZ-Bijie-Demo", "S-GZ-BJ", "黔西北山地"),
        ("LN-Jinzhou-Demo", "S-LN-JZ", "辽西走廊"),
        ("JL-Songyuan-Demo", "S-JL-SY", "松嫩平原西部"),
        ("QH-Xining-Demo", "S-QH-XN", "河湟谷地"),
    ]
    nationwide_extra = [
        ("HA-Nanyang-Demo", "S-HA-NY", "豫西南平原"),
        ("SD-Dezhou-Demo", "S-SD-DZ", "鲁西北平原"),
        ("BJ-Fangshan-Demo", "S-BJ-FS", "太行山东麓"),
        ("ZJ-Jiaxing-Demo", "S-ZJ-JX", "杭嘉湖平原"),
        ("JS-Wuxi-Demo", "S-JS-WX", "长江三角洲"),
        ("HB-Wuhan-Demo", "S-HB-WH", "江汉平原东缘"),
        ("HN-Changsha-Demo", "S-HN-CS", "湘江流域"),
        ("GX-Beihai-Demo", "S-GX-BH", "北部湾滨海"),
        ("NM-Chifeng-Demo", "S-NM-CF", "蒙东丘陵"),
        ("HE-Harbin-Demo", "S-HE-HRB", "松嫩平原北部"),
        ("JS-Yangzhou-Demo", "S-JS-YZ", "江淮平原"),
        ("FJ-Xiamen-Demo", "S-FJ-XM", "闽南滨海"),
        ("GD-Zhongshan-Demo", "S-GD-ZS", "珠江口西岸"),
        ("LN-Dalian-Demo", "S-LN-DL", "辽东半岛"),
        ("XZ-Lhasa-Demo", "S-XZ-LZ", "雅鲁藏布中游"),
        ("JX-Jian-Demo", "S-JX-JA", "赣中山地"),
        ("SC-Mianyang-Demo", "S-SC-MY", "四川盆地西北"),
        ("HN-Zhengzhou-Demo", "S-HN-ZZ", "黄淮平原"),
        ("SX-Taiyuan-Demo", "S-SX-TY", "汾河谷地"),
        ("GS-Lanzhou-Demo", "S-GS-LZ", "陇中黄土高原"),
        ("NX-Yinchuan-Demo", "S-NX-YC", "宁夏平原"),
        ("HN-Sanya-Demo", "S-HN-SY", "琼南滨海"),
        ("YN-Kunming-Demo", "S-YN-KM", "滇中高原"),
        ("GZ-Guiyang-Demo", "S-GZ-GY", "黔中喀斯特"),
        ("HL-Daqing-East-Demo", "S-HL-DQE", "松嫩平原"),
        ("HB-Enshi-Demo", "S-HB-ES", "鄂西南山地"),
        ("JS-Changzhou-Demo", "S-JS-CZ", "苏南水网"),
        ("ZJ-Ningbo-Demo", "S-ZJ-NB", "浙东滨海"),
        ("GD-Shantou-Demo", "S-GD-ST", "粤东沿海"),
        ("FJ-Ningde-Demo", "S-FJ-ND", "闽东北滨海"),
    ]
    safe_series_6 = [(0.52, 0.1), (0.55, 0.09), (0.48, 0.08), (0.5, 0.07), (0.45, 0.08), (0.42, 0.06)]
    for region, sid, terr in nationwide_more + nationwide_extra:
        for i, (ch4, h2s) in enumerate(safe_series_6):
            pt(region, f"{sid}-{i}", 66 - i * 10, ch4, h2s, 19.0 + (i % 3) * 0.35, 46 + i * 2, terr)
    return rows


_DEMO_WORKER_VITALS = [
    {
        "worker_id": "W-1001",
        "region": "Region-1",
        "heart_rate_bpm": 78,
        "systolic_bp": 122,
        "diastolic_bp": 78,
        "synthetic": True,
        "notes": "seed normal",
    },
    {
        "worker_id": "W-1002",
        "region": "Region-2",
        "heart_rate_bpm": 118,
        "systolic_bp": 148,
        "diastolic_bp": 92,
        "synthetic": True,
        "notes": "seed stress demo",
    },
    {
        "worker_id": "W-1003",
        "region": "Region-1",
        "heart_rate_bpm": 42,
        "systolic_bp": 95,
        "diastolic_bp": 58,
        "synthetic": True,
        "notes": "seed low hr demo",
    },
]


def _insert_demo_worker_vitals(conn) -> int:
    n = 0
    for r in _DEMO_WORKER_VITALS:
        conn.execute(
            text(
                """
            INSERT INTO worker_vitals (worker_id, region, heart_rate_bpm, systolic_bp, diastolic_bp, synthetic, notes)
            VALUES (:worker_id, :region, :hr, :sys, :dia, :synthetic, :notes)
            """
            ),
            {
                "worker_id": r["worker_id"],
                "region": r["region"],
                "hr": r["heart_rate_bpm"],
                "sys": r["systolic_bp"],
                "dia": r["diastolic_bp"],
                "synthetic": r["synthetic"],
                "notes": r["notes"],
            },
        )
        n += 1
    return n


def _insert_worker_vitals_rows(conn, rows: list[dict]) -> int:
    """批量写入体征，支持显式 ts（与传感器演示时序对齐）。"""
    n = 0
    for r in rows:
        ts_val = r.get("ts")
        if isinstance(ts_val, datetime):
            ts_bind = ts_val
        elif ts_val is not None:
            ts_bind = str(ts_val)
        else:
            ts_bind = None
        try:
            conn.execute(
                text(
                    """
                INSERT INTO worker_vitals (ts, worker_id, region, heart_rate_bpm, systolic_bp, diastolic_bp, synthetic, notes)
                VALUES (:ts, :worker_id, :region, :hr, :sys, :dia, :synthetic, :notes)
                """
                ),
                {
                    "ts": ts_bind,
                    "worker_id": r.get("worker_id") or "unknown",
                    "region": r.get("region"),
                    "hr": _safe_float(r.get("heart_rate_bpm")),
                    "sys": _safe_float(r.get("systolic_bp")),
                    "dia": _safe_float(r.get("diastolic_bp")),
                    "synthetic": bool(r.get("synthetic", True)),
                    "notes": r.get("notes"),
                },
            )
            n += 1
        except Exception:
            LOG.exception("worker_vitals batch insert skip")
    return n


@app.route("/api/demo/seed", methods=["POST"])
def api_demo_seed():
    """一键写入传感器演示时序 + 体征种子（本地 SQLite / 无 Docker 时便于直接看地图颜色与看板）。"""
    ensure_schema()
    demo_rows = _demo_sensor_rows()
    with engine.begin() as conn:
        ins, rr = _persist_sensor_rows(conn, demo_rows, "", True)
        vit = _insert_demo_worker_vitals(conn)
    return jsonify(
        {
            "ok": True,
            "sensor_rows_inserted": ins,
            "rule_alerts_inserted": rr,
            "worker_vitals_inserted": vit,
            "hint": "刷新地图与看板即可看到严重度与统计变化。",
        }
    )


_BUNDLED_DEMO_CSV = {
    "demo_na_ported_china.csv": BACKEND_ROOT / "data" / "demo_na_ported_china.csv",
}


def _bundled_demo_csv_path(name: str) -> Path | None:
    return _BUNDLED_DEMO_CSV.get(name)


@app.route("/api/demo/load_bundled_csv", methods=["POST"])
def api_demo_load_bundled_csv():
    """从仓库内置 CSV 批量入库（演示）。默认 demo_na_ported_china：覆盖全部中国示意站点的 region。"""
    q = (request.args.get("file") or "demo_na_ported_china.csv").strip()
    path = _bundled_demo_csv_path(q)
    if path is None:
        return jsonify({"error": "unknown file", "allowed": list(_BUNDLED_DEMO_CSV.keys())}), 400
    if not path.is_file():
        return jsonify({"error": "bundled file missing", "path": str(path)}), 404
    rows: list[dict] = []
    with path.open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for r in reader:
            rows.append(dict(r))
    if not rows:
        return jsonify({"error": "csv empty"}), 400
    ensure_schema()
    apply_rules = request.args.get("rules", "1") not in ("0", "false", "no")
    with engine.begin() as conn:
        ins, rr = _persist_sensor_rows(conn, rows, "", apply_rules)
    return jsonify(
        {
            "ok": True,
            "file": q,
            "path": str(path),
            "rows_read": len(rows),
            "inserted": ins,
            "rule_alerts_inserted": rr,
            "hint": "已追加写入数据库；重复执行会叠加历史。清空可删 SQLite 库文件或截表。",
        }
    )


@app.route("/api/demo/seed_mine_oilfield", methods=["POST"])
def api_demo_seed_mine_oilfield():
    """全站点多通道传感器时序 + 多人工体征（合成演示，路径名保留兼容）。
    查询参数：steps（4–120，默认 24）、channels（1–6，默认 2）、workers_per_site（1–8，默认 4）、dense=1（等价 steps=48&channels=2&workers_per_site=5）。
    """
    cfg = _load_sites_config()
    sites = cfg.get("sites") or []
    if not sites:
        return jsonify({"error": "oilfield_sites.json 中无 sites，无法生成"}), 400
    dense = request.args.get("dense") in ("1", "true", "yes")
    steps = int(request.args.get("steps", 48 if dense else 24))
    channels = int(request.args.get("channels", 2))
    workers_ps = int(request.args.get("workers_per_site", 5 if dense else 4))
    steps = max(4, min(steps, 120))
    channels = max(1, min(channels, 6))
    workers_ps = max(1, min(workers_ps, 8))
    ensure_schema()
    sensor_rows = build_mine_oilfield_sensor_rows(sites, steps=steps, channels=channels)
    vital_rows = build_mine_oilfield_worker_vitals(sites, workers_per_site=workers_ps)
    apply_rules = request.args.get("rules", "1") not in ("0", "false", "no")
    with engine.begin() as conn:
        ins, rr = _persist_sensor_rows(conn, sensor_rows, "", apply_rules)
        vit = _insert_worker_vitals_rows(conn, vital_rows)
    return jsonify(
        {
            "ok": True,
            "sites": len(sites),
            "params": {
                "steps": steps,
                "channels": channels,
                "workers_per_site": workers_ps,
                "dense": dense,
            },
            "sensor_rows_inserted": ins,
            "rule_alerts_inserted": rr,
            "worker_vitals_inserted": vit,
            "hint": "刷新地图/看板即可；重复执行会叠加。加厚：首页「加厚全站演示」或 ?dense=1。",
        }
    )


@app.route("/ingest/sensor", methods=["POST"])
def ingest_sensor():
    default_terrain = (request.args.get("terrain") or "").strip()
    apply_rules = request.args.get("rules", "1") not in ("0", "false", "no")

    rows: list[dict] = []
    if request.is_json:
        payload = request.get_json()
        if isinstance(payload, list):
            rows = payload
        elif isinstance(payload, dict) and "rows" in payload:
            rows = payload["rows"]
            default_terrain = (payload.get("terrain") or default_terrain or "").strip()
        else:
            return jsonify({"error": "invalid json; expected list or {rows: []}"}), 400
    else:
        if "file" in request.files:
            f = request.files["file"]
            stream = io.StringIO(f.read().decode("utf-8", errors="replace"))
            reader = csv.DictReader(stream)
            for r in reader:
                rows.append(r)
        else:
            return jsonify({"error": "no json or file provided"}), 400

    with engine.begin() as conn:
        inserted, rules_inserted = _persist_sensor_rows(conn, rows, default_terrain, apply_rules)

    return jsonify({"inserted": inserted, "rule_alerts_inserted": rules_inserted})


@app.route("/sensor_readings", methods=["GET"])
def list_sensor_readings():
    limit = min(int(request.args.get("limit", 200)), 2000)
    region = (request.args.get("region") or "").strip()
    include_raw = request.args.get("include_raw") in ("1", "true", "yes")
    include_provenance = request.args.get("include_provenance") in ("1", "true", "yes")
    ensure_schema()
    base_cols = """
        id, ts, region, sensor_id, methane_ppm, hydrogen_sulfide_ppm, co2_ppm,
               temperature_c, humidity_pct, terrain_feature, ingested_at
    """
    need_raw = include_raw or include_provenance
    if need_raw:
        base_cols += ", raw"
    q = f"""
        SELECT {base_cols}
        FROM sensor_readings
        WHERE 1=1
    """
    params: dict = {"lim": limit}
    if region:
        q += " AND region = :region"
        params["region"] = region
    q += " ORDER BY ts DESC NULLS LAST, id DESC LIMIT :lim"
    with engine.begin() as conn:
        res = conn.execute(text(q), params)
        out = []
        for row in res:
            d = dict(row._mapping)
            raw_val = d.get("raw")
            if raw_val is not None and not isinstance(raw_val, str):
                raw_val = str(raw_val)
            for k, v in list(d.items()):
                if k == "raw":
                    continue
                if hasattr(v, "isoformat"):
                    d[k] = v.isoformat()
            if include_provenance:
                d["provenance"] = _sensor_provenance(raw_val, d.get("sensor_id"))
            if not include_raw:
                d.pop("raw", None)
            else:
                d["raw"] = raw_val
            out.append(d)
    return jsonify(out)


@app.route("/alerts", methods=["GET"])
def get_alerts():
    limit = min(int(request.args.get("limit", 50)), 500)
    with engine.begin() as conn:
        res = conn.execute(
            text(
                """
            SELECT alert_id, severity, parameter, value, recommendation, created_at, payload
            FROM alerts ORDER BY created_at DESC LIMIT :lim
            """
            ),
            {"lim": limit},
        )
        rows = []
        for r in res:
            d = dict(r._mapping)
            if d.get("created_at") and hasattr(d["created_at"], "isoformat"):
                d["created_at"] = d["created_at"].isoformat()
            rows.append(d)
    return jsonify(rows)


@app.route("/api/export/sensor_readings.csv", methods=["GET"])
def export_sensor_readings_csv():
    """演练留痕：导出传感器读数（可选时间窗与 region）。"""
    ensure_schema()
    limit = min(int(request.args.get("limit", 5000)), 20000)
    region = (request.args.get("region") or "").strip()
    since = _parse_export_dt(request.args, "since")
    until = _parse_export_dt(request.args, "until")
    q = """
        SELECT id, ts, region, sensor_id, methane_ppm, hydrogen_sulfide_ppm, co2_ppm,
               temperature_c, humidity_pct, terrain_feature, ingested_at
        FROM sensor_readings WHERE 1=1
    """
    params: dict = {"lim": limit}
    if region:
        q += " AND region = :region"
        params["region"] = region
    if since is not None:
        q += " AND ts >= :since"
        params["since"] = since
    if until is not None:
        q += " AND ts <= :until"
        params["until"] = until
    q += " ORDER BY ts DESC NULLS LAST, id DESC LIMIT :lim"
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(
        [
            "id",
            "ts",
            "region",
            "sensor_id",
            "methane_ppm",
            "hydrogen_sulfide_ppm",
            "co2_ppm",
            "temperature_c",
            "humidity_pct",
            "terrain_feature",
            "ingested_at",
        ]
    )
    with engine.begin() as conn:
        for row in conn.execute(text(q), params):
            d = dict(row._mapping)
            line = []
            for k in (
                "id",
                "ts",
                "region",
                "sensor_id",
                "methane_ppm",
                "hydrogen_sulfide_ppm",
                "co2_ppm",
                "temperature_c",
                "humidity_pct",
                "terrain_feature",
                "ingested_at",
            ):
                v = d.get(k)
                if v is not None and hasattr(v, "isoformat"):
                    v = v.isoformat()
                line.append(v)
            w.writerow(line)
    return Response(
        buf.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="sensor_readings_export.csv"',
        },
    )


@app.route("/api/export/alerts.csv", methods=["GET"])
def export_alerts_csv():
    """演练留痕：导出告警列表。"""
    ensure_schema()
    limit = min(int(request.args.get("limit", 5000)), 20000)
    since = _parse_export_dt(request.args, "since")
    until = _parse_export_dt(request.args, "until")
    q = """
        SELECT alert_id, severity, parameter, value, recommendation, created_at, payload
        FROM alerts WHERE 1=1
    """
    params: dict = {"lim": limit}
    if since is not None:
        q += " AND created_at >= :since"
        params["since"] = since
    if until is not None:
        q += " AND created_at <= :until"
        params["until"] = until
    q += " ORDER BY created_at DESC NULLS LAST, id DESC LIMIT :lim"
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["alert_id", "severity", "parameter", "value", "recommendation", "created_at", "payload"])
    with engine.begin() as conn:
        for row in conn.execute(text(q), params):
            d = dict(row._mapping)
            pl = d.get("payload")
            if pl is not None and not isinstance(pl, str):
                pl = json.dumps(pl, ensure_ascii=False) if pl is not None else ""
            ca = d.get("created_at")
            if ca is not None and hasattr(ca, "isoformat"):
                ca = ca.isoformat()
            w.writerow(
                [
                    d.get("alert_id"),
                    d.get("severity"),
                    d.get("parameter"),
                    d.get("value"),
                    d.get("recommendation"),
                    ca,
                    pl or "",
                ]
            )
    return Response(
        buf.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="alerts_export.csv"'},
    )


@app.route("/api/export/analysis_reports.csv", methods=["GET"])
def export_analysis_reports_csv():
    """导出分析报告元数据（不含大段 JSON 正文，便于台账）。"""
    ensure_schema()
    limit = min(int(request.args.get("limit", 2000)), 10000)
    since = _parse_export_dt(request.args, "since")
    until = _parse_export_dt(request.args, "until")
    q = "SELECT id, created_at, terrain_feature, mode, model FROM analysis_reports WHERE 1=1"
    params: dict = {"lim": limit}
    if since is not None:
        q += " AND created_at >= :since"
        params["since"] = since
    if until is not None:
        q += " AND created_at <= :until"
        params["until"] = until
    q += " ORDER BY created_at DESC NULLS LAST, id DESC LIMIT :lim"
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "created_at", "terrain_feature", "mode", "model"])
    with engine.begin() as conn:
        for row in conn.execute(text(q), params):
            d = dict(row._mapping)
            ca = d.get("created_at")
            if ca is not None and hasattr(ca, "isoformat"):
                ca = ca.isoformat()
            w.writerow([d.get("id"), ca, d.get("terrain_feature"), d.get("mode"), d.get("model")])
    return Response(
        buf.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="analysis_reports_export.csv"'},
    )


@app.route("/analyze/sensors", methods=["POST"])
def analyze_sensors():
    """统一分析入口：mode=demo 本地规则+预案合并；mode=llm 按 AI 配置档案调用并在失败时自动回退。"""
    body = request.get_json()
    if not body:
        return jsonify({"error": "expected JSON body"}), 400
    terrain = (body.get("terrain") or "").strip()
    mode = (body.get("mode") or "demo").lower().strip()
    persist = body.get("persist", True)
    model_override = (body.get("model") or "").strip()
    rows_raw = body.get("rows")
    if not isinstance(rows_raw, list):
        return jsonify({"error": "body.rows must be a list"}), 400

    norm = normalize_rows_from_payload(rows_raw, terrain)
    llm_profile_used: dict | None = None
    llm_attempts: list[dict] = []
    if mode == "llm":
        chain = _llm_chain()
        if not chain:
            return jsonify(
                {
                    "error": "未配置可用的大模型：请打开「AI 配置」窗口新增配置，"
                    "或在 backend/.env 中设置 XFYUN_MAAS_API_KEY / DEEPSEEK_API_KEY。",
                    "hint": "支持 DeepSeek、讯飞星辰、OpenAI、通义千问、智谱、Kimi、豆包、硅基流动、Ollama 与自定义兼容服务。",
                }
            ), 503
        user_content = build_user_content(norm, terrain)
        parsed, llm_profile_used, llm_attempts = call_profiles_with_fallback(
            chain,
            user_content,
            model_override=model_override,
            limit=3,
        )
        if parsed is None:
            return jsonify(
                {
                    "error": "所有已配置的大模型均调用失败，请检查「AI 配置」中的密钥与地址。",
                    "attempts": llm_attempts,
                }
            ), 502
    else:
        parsed = demo_local_parse_only(norm, terrain)

    model = llm_profile_used["model"] if llm_profile_used else (model_override or DEFAULT_MODEL)

    _m, merged, sources = merge_evacuation_plans(parsed, terrain)
    merged_payload = {"steps": merged, "sources": sources}
    text_report = format_report_text(parsed, merged, sources)

    report_id = None
    if persist:
        with engine.begin() as conn:
            res = conn.execute(
                text(
                    f"""
                INSERT INTO analysis_reports (terrain_feature, mode, model, report_json, merged_evacuation)
                VALUES (:terrain, :mode, :model, {_json_sql_param("rj")}, {_json_sql_param("me")})
                RETURNING id
                """
                ),
                {
                    "terrain": terrain or None,
                    "mode": mode,
                    "model": model if mode == "llm" else None,
                    "rj": json.dumps(parsed, ensure_ascii=False),
                    "me": json.dumps(merged_payload, ensure_ascii=False),
                },
            )
            report_id = res.scalar()
            hz = parsed.get("hazards") or []
            if isinstance(hz, list) and hz:
                insert_hazard_alerts(conn, [h for h in hz if isinstance(h, dict)], f"analyze_{mode}")

    return jsonify(
        {
            "report_id": report_id,
            "terrain": terrain,
            "mode": mode,
            "llm_provider": llm_profile_used["preset"] if llm_profile_used else None,
            "llm_profile": llm_profile_used["name"] if llm_profile_used else None,
            "llm_model": llm_profile_used["model"] if llm_profile_used else None,
            "llm_attempts": llm_attempts,
            "report": parsed,
            "merged_evacuation": merged_payload,
            "text_report": text_report,
        }
    )


@app.route("/analysis/reports", methods=["GET"])
def list_analysis_reports():
    limit = min(int(request.args.get("limit", 20)), 200)
    with engine.begin() as conn:
        res = conn.execute(
            text(
                """
            SELECT id, created_at, terrain_feature, mode, model
            FROM analysis_reports ORDER BY created_at DESC LIMIT :lim
            """
            ),
            {"lim": limit},
        )
        rows = []
        for r in res:
            d = dict(r._mapping)
            if d.get("created_at") and hasattr(d["created_at"], "isoformat"):
                d["created_at"] = d["created_at"].isoformat()
            rows.append(d)
    return jsonify(rows)


@app.route("/analysis/reports/<int:rid>", methods=["GET"])
def get_analysis_report(rid: int):
    with engine.begin() as conn:
        res = conn.execute(
            text(
                """
            SELECT id, created_at, terrain_feature, mode, model, report_json, merged_evacuation
            FROM analysis_reports WHERE id = :id
            """
            ),
            {"id": rid},
        )
        row = res.mappings().first()
    if not row:
        return jsonify({"error": "not found"}), 404
    d = dict(row)
    if d.get("created_at") and hasattr(d["created_at"], "isoformat"):
        d["created_at"] = d["created_at"].isoformat()
    if IS_SQLITE:
        for _k in ("report_json", "merged_evacuation"):
            v = d.get(_k)
            if isinstance(v, str) and v.strip().startswith(("{", "[")):
                try:
                    d[_k] = json.loads(v)
                except Exception:
                    pass
    return jsonify(d)


@app.route("/api/map/config", methods=["GET"])
def api_map_config():
    """前端底图配置：默认高德瓦片（国内可访问）；可用 MAP_BASE_LAYER=osm 切回 OSM。"""
    raw = (os.environ.get("MAP_BASE_LAYER") or "amap").strip().lower()
    if raw not in ("amap", "osm", "both"):
        raw = "amap"
    return jsonify(
        {
            "base_layer": raw,
            "amap_key": os.environ.get("AMAP_KEY", "").strip(),
            "amap_security_jscode": os.environ.get("AMAP_SECURITY_JSCODE", "").strip(),
        }
    )


@app.route("/api/map/sites", methods=["GET"])
def api_map_sites():
    cfg = _load_sites_config()
    sites = cfg.get("sites") or []
    rlim = min(int(request.args.get("readings_limit", 500)), 2000)
    out: list[dict] = []
    with engine.begin() as conn:
        for s in sites:
            region = s.get("region") or ""
            res = conn.execute(
                text(
                    """
                SELECT ts, region, sensor_id, methane_ppm, hydrogen_sulfide_ppm, co2_ppm,
                       temperature_c, humidity_pct, terrain_feature
                FROM sensor_readings WHERE region = :region
                ORDER BY ts DESC NULLS LAST, id DESC
                LIMIT :lim
                """
                ),
                {"region": region, "lim": rlim},
            )
            # 取最新 lim 条再按时间正序，便于 hazards_from_latest_per_sensor 取各探头「当前」末条
            dbrows = list(reversed(list(res)))
            if not dbrows:
                out.append(
                    {
                        **s,
                        "severity": "unknown",
                        "reading_count": 0,
                        "hazards": [],
                        "latest_ts": None,
                    }
                )
                continue
            terrain_hint = (s.get("terrain_hint") or "") or ""
            norm = [
                _reading_row_to_normalized(dict(row._mapping), terrain_hint)
                for row in dbrows
            ]
            hz = hazards_from_latest_per_sensor(norm)
            sev = map_severity_from_hazards(hz)
            last = dict(dbrows[-1]._mapping)
            latest_ts = _ts_to_iso(last.get("ts"))
            out.append(
                {
                    **s,
                    "severity": sev,
                    "reading_count": len(dbrows),
                    "hazards": hz[:12],
                    "latest_ts": latest_ts,
                }
            )
    return jsonify({"synthetic": cfg.get("synthetic", True), "sites": out})


@app.route("/api/map/sites/<site_id>/series", methods=["GET"])
def api_map_site_series(site_id: str):
    site = _site_by_id(site_id)
    if not site:
        return jsonify({"error": "unknown site"}), 404
    region = site.get("region") or ""
    limit = min(int(request.args.get("limit", 400)), 1500)
    with engine.begin() as conn:
        # 先取「最新 limit 条」再按时间正序返回：避免站点历史积压时曲线只显示最早的一段。
        res = conn.execute(
            text(
                """
            SELECT * FROM (
                SELECT ts, region, sensor_id, methane_ppm, hydrogen_sulfide_ppm, co2_ppm,
                       temperature_c, humidity_pct, terrain_feature
                FROM sensor_readings WHERE region = :region
                ORDER BY ts DESC NULLS LAST, id DESC
                LIMIT :lim
            ) ORDER BY ts ASC NULLS LAST
            """
            ),
            {"region": region, "lim": limit},
        )
        rows = [dict(r._mapping) for r in res]
    labels: list[str] = []
    sample_rows: list[dict] = []
    series = {
        "methane_ppm": [],
        "hydrogen_sulfide_ppm": [],
        "temperature_c": [],
        "humidity_pct": [],
    }
    for d in rows:
        ts = d.get("ts")
        ts_iso = _ts_to_iso(ts)
        lab = _ts_chart_label(ts) or str(len(labels))
        labels.append(lab)
        series["methane_ppm"].append(d.get("methane_ppm"))
        series["hydrogen_sulfide_ppm"].append(d.get("hydrogen_sulfide_ppm"))
        series["temperature_c"].append(d.get("temperature_c"))
        series["humidity_pct"].append(d.get("humidity_pct"))
        sample_rows.append(
            {
                "timestamp": ts_iso or lab,
                "region": d.get("region"),
                "sensor_id": d.get("sensor_id"),
                "methane_ppm": d.get("methane_ppm"),
                "hydrogen_sulfide_ppm": d.get("hydrogen_sulfide_ppm"),
                "co2_ppm": d.get("co2_ppm"),
                "temperature_c": d.get("temperature_c"),
                "humidity_pct": d.get("humidity_pct"),
            }
        )
    return jsonify(
        {
            "site": site,
            "labels": labels,
            "series": series,
            "rows_for_analyze": sample_rows,
        }
    )


@app.route("/api/map/sites/<site_id>/evacuation", methods=["GET"])
def api_map_site_evacuation(site_id: str):
    site = _site_by_id(site_id)
    if not site:
        return jsonify({"error": "unknown site"}), 404
    fc = _load_evac_routes()
    feats = [
        f
        for f in fc.get("features") or []
        if (f.get("properties") or {}).get("site_id") == site_id
    ]
    return jsonify(
        {
            "type": "FeatureCollection",
            "features": feats,
            "site": {"id": site_id, "name": site.get("name")},
        }
    )


def _build_dashboard_summary_dict(conn, since: datetime) -> dict:
    """聚合看板指标（供 GET /dashboard/summary 与 LLM 总评复用）。"""
    n_readings = conn.execute(text("SELECT COUNT(*) FROM sensor_readings")).scalar()
    n_regions = conn.execute(
        text("SELECT COUNT(DISTINCT region) FROM sensor_readings WHERE region IS NOT NULL AND region <> ''")
    ).scalar()
    n_alerts = conn.execute(text("SELECT COUNT(*) FROM alerts")).scalar()
    n_alerts_24h = conn.execute(
        text("SELECT COUNT(*) FROM alerts WHERE created_at >= :since"),
        {"since": since},
    ).scalar()
    _crit_q = (
        "SELECT COUNT(*) FROM alerts WHERE LOWER(severity) = 'critical' AND created_at >= :since"
        if IS_SQLITE
        else "SELECT COUNT(*) FROM alerts WHERE severity ILIKE 'critical' AND created_at >= :since"
    )
    n_crit = conn.execute(text(_crit_q), {"since": since}).scalar()
    _high_q = (
        "SELECT COUNT(*) FROM alerts WHERE LOWER(severity) = 'high' AND created_at >= :since"
        if IS_SQLITE
        else "SELECT COUNT(*) FROM alerts WHERE severity ILIKE 'high' AND created_at >= :since"
    )
    n_high_24h = conn.execute(text(_high_q), {"since": since}).scalar()
    n_reports = conn.execute(text("SELECT COUNT(*) FROM analysis_reports")).scalar()
    n_reports_24h = conn.execute(
        text("SELECT COUNT(*) FROM analysis_reports WHERE created_at >= :since"),
        {"since": since},
    ).scalar()
    n_vitals = conn.execute(text("SELECT COUNT(*) FROM worker_vitals")).scalar()
    n_vitals_bad = conn.execute(
        text(
            """
        SELECT COUNT(*) FROM worker_vitals
        WHERE ts >= :since
          AND (
            heart_rate_bpm > 120 OR heart_rate_bpm < 45
            OR systolic_bp > 160 OR systolic_bp < 85
          )
        """
        ),
        {"since": since},
    ).scalar()
    n_readings_24h = conn.execute(
        text("SELECT COUNT(*) FROM sensor_readings WHERE ts >= :since"),
        {"since": since},
    ).scalar()
    n_vitals_24h = conn.execute(
        text("SELECT COUNT(*) FROM worker_vitals WHERE ts >= :since"),
        {"since": since},
    ).scalar()
    _syn_v = (
        "SELECT COUNT(*) FROM worker_vitals WHERE ts >= :since AND (synthetic IS NULL OR synthetic = 1)"
        if IS_SQLITE
        else "SELECT COUNT(*) FROM worker_vitals WHERE ts >= :since AND (synthetic IS NULL OR synthetic IS TRUE)"
    )
    n_vitals_syn_24h = conn.execute(text(_syn_v), {"since": since}).scalar()
    last_alert = conn.execute(
        text(
            """
        SELECT alert_id, severity, recommendation, created_at
        FROM alerts ORDER BY created_at DESC LIMIT 1
        """
        )
    ).mappings().first()
    last_report = conn.execute(
        text(
            "SELECT id, created_at, terrain_feature, mode FROM analysis_reports ORDER BY created_at DESC LIMIT 1"
        )
    ).mappings().first()

    _sev_sql = (
        """
        SELECT COALESCE(LOWER(TRIM(severity)), 'unknown') AS sev, COUNT(*) AS n
        FROM alerts WHERE created_at >= :since
        GROUP BY sev ORDER BY n DESC
        """
        if IS_SQLITE
        else """
        SELECT COALESCE(LOWER(TRIM(severity::text)), 'unknown') AS sev, COUNT(*)::bigint AS n
        FROM alerts WHERE created_at >= :since
        GROUP BY sev ORDER BY n DESC
        """
    )
    alerts_by_severity_24h = {
        str(row[0] or "unknown"): int(row[1] or 0)
        for row in conn.execute(text(_sev_sql), {"since": since}).fetchall()
    }

    _hour_sql = (
        """
        SELECT strftime('%m-%d %H:00', ts) AS bucket, COUNT(*) AS n
        FROM sensor_readings WHERE ts >= :since
        GROUP BY bucket ORDER BY bucket
        """
        if IS_SQLITE
        else """
        SELECT to_char(date_trunc('hour', ts AT TIME ZONE 'UTC'), 'MM-DD HH24:00') AS bucket, COUNT(*)::bigint AS n
        FROM sensor_readings WHERE ts >= :since
        GROUP BY 1 ORDER BY 1
        """
    )
    readings_by_hour = [
        {"label": str(row[0]), "count": int(row[1] or 0)}
        for row in conn.execute(text(_hour_sql), {"since": since}).fetchall()
    ]
    # 3 点移动平均，降低演示图表抖动（仅用于展示，不影响原始统计）
    readings_by_hour_smoothed = []
    for i, item in enumerate(readings_by_hour):
        vals = []
        for j in (i - 1, i, i + 1):
            if 0 <= j < len(readings_by_hour):
                vals.append(int(readings_by_hour[j].get("count") or 0))
        sm = round(sum(vals) / max(len(vals), 1), 2)
        readings_by_hour_smoothed.append({"label": item.get("label"), "count": sm})

    _top_reg = (
        """
        SELECT region, COUNT(*) AS n FROM sensor_readings
        WHERE ts >= :since AND region IS NOT NULL AND length(trim(region)) > 0
        GROUP BY region ORDER BY n DESC LIMIT 10
        """
        if IS_SQLITE
        else """
        SELECT region, COUNT(*)::bigint AS n FROM sensor_readings
        WHERE ts >= :since AND region IS NOT NULL AND trim(region) <> ''
        GROUP BY region ORDER BY n DESC LIMIT 10
        """
    )
    top_regions_24h = [
        {"region": str(row[0]), "count": int(row[1] or 0)}
        for row in conn.execute(text(_top_reg), {"since": since}).fetchall()
    ]

    recent_alerts = []
    for row in conn.execute(
        text(
            """
        SELECT id, alert_id, severity, parameter, value, recommendation, created_at
        FROM alerts ORDER BY created_at DESC NULLS LAST, id DESC LIMIT 20
        """
        )
    ).mappings():
        ra = dict(row)
        if ra.get("created_at") and hasattr(ra["created_at"], "isoformat"):
            ra["created_at"] = ra["created_at"].isoformat()
        recent_alerts.append(ra)

    _mode_sql = (
        """
        SELECT COALESCE(mode, 'unknown') AS m, COUNT(*) AS n FROM analysis_reports GROUP BY m ORDER BY n DESC
        """
        if IS_SQLITE
        else """
        SELECT COALESCE(mode, 'unknown') AS m, COUNT(*)::bigint AS n FROM analysis_reports GROUP BY m ORDER BY n DESC
        """
    )
    analysis_reports_by_mode = {str(row[0]): int(row[1] or 0) for row in conn.execute(text(_mode_sql)).fetchall()}

    out = {
        "sensor_readings_total": int(n_readings or 0),
        "distinct_regions_with_data": int(n_regions or 0),
        "alerts_total": int(n_alerts or 0),
        "alerts_last_24h": int(n_alerts_24h or 0),
        "critical_alerts_last_24h": int(n_crit or 0),
        "high_alerts_last_24h": int(n_high_24h or 0),
        "analysis_reports_total": int(n_reports or 0),
        "analysis_reports_last_24h": int(n_reports_24h or 0),
        "worker_vitals_total": int(n_vitals or 0),
        "worker_vitals_abnormal_last_24h": int(n_vitals_bad or 0),
        "sensor_readings_last_24h": int(n_readings_24h or 0),
        "worker_vitals_last_24h": int(n_vitals_24h or 0),
        "worker_vitals_synthetic_last_24h": int(n_vitals_syn_24h or 0),
        "last_alert": None,
        "last_report": None,
        "alerts_by_severity_24h": alerts_by_severity_24h,
        "readings_by_hour": readings_by_hour,
        "readings_by_hour_smoothed": readings_by_hour_smoothed,
        "top_regions_24h": top_regions_24h,
        "recent_alerts": recent_alerts,
        "analysis_reports_by_mode": analysis_reports_by_mode,
        "window_hours": 24,
        "generated_at_utc": datetime.utcnow().isoformat() + "Z",
    }
    if last_alert:
        la = dict(last_alert)
        if la.get("created_at") and hasattr(la["created_at"], "isoformat"):
            la["created_at"] = la["created_at"].isoformat()
        out["last_alert"] = la
    if last_report:
        lr = dict(last_report)
        if lr.get("created_at") and hasattr(lr["created_at"], "isoformat"):
            lr["created_at"] = lr["created_at"].isoformat()
        out["last_report"] = lr
    return out


def _rule_based_dashboard_assessment(d: dict) -> dict:
    """未配置 LLM 时的本地总评（与前端展示字段对齐）。"""
    crit = int(d.get("critical_alerts_last_24h") or 0)
    high = int(d.get("high_alerts_last_24h") or 0)
    al24 = int(d.get("alerts_last_24h") or 0)
    vit = int(d.get("worker_vitals_abnormal_last_24h") or 0)
    sr24 = int(d.get("sensor_readings_last_24h") or 0)
    regions = int(d.get("distinct_regions_with_data") or 0)
    if crit > 0:
        status = "critical"
        summary = (
            f"近24小时出现 {crit} 条严重（critical）级别告警，另有 high 级 {high} 条、告警合计 {al24} 条。"
            "建议立即核对现场、溯源并启动应急预案。"
        )
    elif high > 3 or al24 > 12:
        status = "attention"
        summary = (
            f"告警活跃度偏高（24h 内 {al24} 条，其中 high {high} 条），异常体征记录 {vit} 条。"
            "建议加密巡检与数据复核。"
        )
    elif vit > 8:
        status = "attention"
        summary = f"工人体征异常记录较多（近24h {vit} 条），建议结合劳动强度与医疗随访评估。"
    else:
        status = "normal"
        summary = (
            f"全域统计相对平稳：24h 内传感器读数 {sr24} 条、覆盖区域 {regions} 个，"
            f"告警 {al24} 条（严重 {crit}），异常体征 {vit} 条。维持例行监测即可。"
        )
    risks = []
    if crit:
        risks.append("存在 critical 告警，需最高优先级处置")
    if high:
        risks.append(f"high 级告警 {high} 条，需关注燃爆或毒性风险窗口")
    if vit:
        risks.append("部分工人体征超出演示阈值（心率/血压）")
    if sr24 == 0 and regions == 0:
        risks.append("近期无传感器入库数据，看板可能为空库或未演示灌数")
    rec = [
        "持续查看地图站点严重度与实时 SSE 告警",
        "对 high/critical 告警执行复核与闭环记录",
        "异常体征人员安排休息与复测",
    ]
    gaps = []
    if not d.get("recent_alerts"):
        gaps.append("近期无告警流水，可执行演示种子以验证链路")
    mc = {
        "alerts": f"24h 告警 {al24}，严重 {crit}，高 {high}",
        "sensors": f"24h 读数 {sr24}，有数据区域 {regions}",
        "workers": f"24h 异常体征 {vit} 条",
        "reports": f"累计报告 {d.get('analysis_reports_total', 0)}，近24h 新增 {d.get('analysis_reports_last_24h', 0)}",
    }
    return {
        "overall_status": status,
        "summary_zh": summary,
        "key_risks": risks or ["当前未见突出风险项（基于统计阈值）"],
        "recommendations": rec,
        "data_gaps": gaps,
        "metrics_comment": mc,
        "source": "rules",
    }


@app.route("/dashboard/summary", methods=["GET"])
def dashboard_summary():
    since = datetime.utcnow() - timedelta(hours=24)
    with engine.begin() as conn:
        out = _build_dashboard_summary_dict(conn, since)
    try:
        cfg = _load_sites_config()
        out["configured_sites_count"] = len(cfg.get("sites") or [])
    except Exception:
        out["configured_sites_count"] = 0
    return jsonify(out)


@app.route("/dashboard/llm_overview", methods=["POST"])
def dashboard_llm_overview():
    """基于看板聚合数据的大模型总体评估；多配置按优先级自动回退，mode=demo 直接规则摘要。"""
    body = request.get_json(silent=True) or {}
    mode = (body.get("mode") or "auto").strip().lower()
    model_override = (body.get("model") or "").strip()
    since = datetime.utcnow() - timedelta(hours=24)
    with engine.begin() as conn:
        summary = _build_dashboard_summary_dict(conn, since)
    try:
        cfg = _load_sites_config()
        summary["configured_sites_count"] = len(cfg.get("sites") or [])
    except Exception:
        summary["configured_sites_count"] = 0

    llm_payload = {
        "kpis": {k: summary[k] for k in summary if k not in ("recent_alerts", "readings_by_hour")},
        "readings_by_hour": summary.get("readings_by_hour") or [],
        "top_regions_24h": summary.get("top_regions_24h") or [],
        "alerts_by_severity_24h": summary.get("alerts_by_severity_24h") or {},
        "recent_alerts_sample": (summary.get("recent_alerts") or [])[:8],
    }
    user_content = (
        "下列为YMZX全域看板聚合数据（JSON）。请严格按系统指令输出评估 JSON：\n\n"
        + json.dumps(llm_payload, ensure_ascii=False, indent=2)
    )

    if mode == "demo":
        return jsonify({"ok": True, "provider": None, "result": _rule_based_dashboard_assessment(summary)})

    chain = _llm_chain()
    if mode == "llm" and not chain:
        return jsonify(
            {
                "error": "未配置可用的大模型：请打开「AI 配置」窗口新增配置，"
                "或在 backend/.env 中设置 XFYUN_MAAS_API_KEY / DEEPSEEK_API_KEY。",
                "hint": "或改用 mode=demo / mode=auto。",
            }
        ), 503
    if not chain:
        return jsonify(
            {
                "ok": True,
                "provider": None,
                "fallback": "rules",
                "result": _rule_based_dashboard_assessment(summary),
            }
        )

    parsed, used, attempts = call_profiles_with_fallback(
        chain,
        user_content,
        system_prompt=DASHBOARD_OVERVIEW_SYSTEM_PROMPT,
        model_override=model_override,
        limit=3,
    )
    if parsed is None or used is None:
        return jsonify(
            {
                "error": "所有已配置的大模型均调用失败，请检查「AI 配置」中的密钥与地址。",
                "attempts": attempts,
                "hint": "可改用 mode=demo 获取规则摘要",
            }
        ), 502
    if isinstance(parsed, dict):
        parsed["_llm_provider"] = used["preset"]
        parsed["_llm_profile"] = used["name"]
        parsed["_llm_model"] = used["model"]
    return jsonify(
        {
            "ok": True,
            "provider": used["preset"],
            "provider_label": used.get("preset_label"),
            "profile": used["name"],
            "model": used["model"],
            "attempts": attempts,
            "result": parsed,
        }
    )


@app.route("/api/stream/alerts", methods=["GET"])
def stream_alerts():
    """SSE：推送新增 alerts 行（轮询 DB，适合演示）。"""

    def event_stream():
        last_id = 0
        try:
            with engine.connect() as conn:
                last_id = conn.execute(
                    text("SELECT COALESCE(MAX(id), 0) FROM alerts")
                ).scalar() or 0
        except Exception:
            last_id = 0
        yield f"data: {json.dumps({'type': 'connected', 'last_id': last_id}, ensure_ascii=False)}\n\n"
        while True:
            time.sleep(2.5)
            try:
                with engine.connect() as conn:
                    res = conn.execute(
                        text(
                            """
                        SELECT id, alert_id, severity, parameter, recommendation, created_at
                        FROM alerts WHERE id > :lid ORDER BY id ASC LIMIT 100
                        """
                        ),
                        {"lid": last_id},
                    )
                    batch = list(res)
                for row in batch:
                    d = dict(row._mapping)
                    cid = d.get("id")
                    if cid is not None:
                        last_id = max(last_id, int(cid))
                    if d.get("created_at") and hasattr(d["created_at"], "isoformat"):
                        d["created_at"] = d["created_at"].isoformat()
                    yield f"data: {json.dumps({'type': 'alert', 'row': d}, ensure_ascii=False)}\n\n"
                yield ": ping\n\n"
            except Exception as e:
                yield f"data: {json.dumps({'type': 'error', 'message': str(e)}, ensure_ascii=False)}\n\n"

    return Response(
        event_stream(),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.route("/api/worker/vitals", methods=["GET"])
def list_worker_vitals():
    limit = min(int(request.args.get("limit", 100)), 500)
    region = (request.args.get("region") or "").strip()
    q = "SELECT id, ts, worker_id, region, heart_rate_bpm, systolic_bp, diastolic_bp, synthetic, notes FROM worker_vitals WHERE 1=1"
    params: dict = {"lim": limit}
    if region:
        q += " AND region = :region"
        params["region"] = region
    q += " ORDER BY ts DESC NULLS LAST, id DESC LIMIT :lim"
    with engine.begin() as conn:
        res = conn.execute(text(q), params)
        rows = []
        for r in res:
            d = dict(r._mapping)
            if d.get("ts") and hasattr(d["ts"], "isoformat"):
                d["ts"] = d["ts"].isoformat()
            d["data_lineage"] = (
                "synthetic_demo" if _vital_synthetic_flag(d.get("synthetic")) else "operational_record"
            )
            rows.append(d)
    return jsonify(rows)


@app.route("/api/worker/vitals", methods=["POST"])
def post_worker_vitals():
    body = request.get_json()
    if not body:
        return jsonify({"error": "expected JSON"}), 400
    rows_in = body if isinstance(body, list) else body.get("rows") or []
    if not isinstance(rows_in, list):
        return jsonify({"error": "expected list or {rows: []}"}), 400
    n = 0
    with engine.begin() as conn:
        for r in rows_in:
            try:
                conn.execute(
                    text(
                        """
                    INSERT INTO worker_vitals (worker_id, region, heart_rate_bpm, systolic_bp, diastolic_bp, synthetic, notes)
                    VALUES (:worker_id, :region, :hr, :sys, :dia, :synthetic, :notes)
                    """
                    ),
                    {
                        "worker_id": r.get("worker_id") or "unknown",
                        "region": r.get("region"),
                        "hr": _safe_float(r.get("heart_rate_bpm") or r.get("hr")),
                        "sys": _safe_float(r.get("systolic_bp") or r.get("sbp")),
                        "dia": _safe_float(r.get("diastolic_bp") or r.get("dbp")),
                        "synthetic": bool(r.get("synthetic", True)),
                        "notes": r.get("notes"),
                    },
                )
                n += 1
            except Exception:
                LOG.exception("vitals insert skip")
    return jsonify({"inserted": n})


@app.route("/api/worker/vitals/seed", methods=["POST"])
def seed_worker_vitals():
    """写入少量合成体征数据（演示）。"""
    with engine.begin() as conn:
        n = _insert_demo_worker_vitals(conn)
    return jsonify({"seeded": n})


@app.route("/ui/<path:filename>", methods=["GET"])
def spa_assets(filename: str):
    """Vue 构建产物（Vite 输出到 web/app/ui）。"""
    ui_dir = APP_WEB_DIR / "ui"
    if not ui_dir.is_dir():
        return jsonify({"error": "frontend not built", "hint": "cd frontend && npm run build"}), 404
    return send_from_directory(ui_dir, filename)


@app.route("/", methods=["GET"])
def spa_index():
    """统一前端：单页应用（总览 / 生产监控 / 态势地图 / 工人安全 / 威胁分析）。"""
    if not APP_WEB_DIR.is_dir():
        return jsonify({"error": "web UI not deployed", "path": str(APP_WEB_DIR)}), 404
    return send_from_directory(APP_WEB_DIR, "index.html")


_LEGACY_PAGES = {
    "/home": "overview",
    "/home/": "overview",
    "/dashboard": "overview",
    "/dashboard/": "overview",
    "/monitor": "process",
    "/monitor/": "process",
    "/map": "map",
    "/map/": "map",
    "/worker": "worker",
    "/worker/": "worker",
    "/report": "analysis",
    "/report/": "analysis",
}


@app.route("/home", methods=["GET"])
@app.route("/home/", methods=["GET"])
@app.route("/dashboard", methods=["GET"])
@app.route("/dashboard/", methods=["GET"])
@app.route("/monitor", methods=["GET"])
@app.route("/monitor/", methods=["GET"])
@app.route("/map", methods=["GET"])
@app.route("/map/", methods=["GET"])
@app.route("/worker", methods=["GET"])
@app.route("/worker/", methods=["GET"])
@app.route("/report", methods=["GET"])
@app.route("/report/", methods=["GET"])
def legacy_page():
    """旧地址统一跳到新单页应用，避免书签失效。"""
    return redirect("/#/" + _LEGACY_PAGES.get(request.path, "overview"))


@app.route("/llm/analyze", methods=["POST"])
def llm_analyze():
    """兼容旧版：整包转发自定义端点；若未配置则落盘。建议使用 POST /analyze/sensors。"""
    payload = request.get_json()
    if not payload:
        return jsonify({"error": "expected json payload"}), 400

    if not DEEPSEEK_API_ENDPOINT or not DEEPSEEK_API_KEY:
        try:
            os.makedirs("local_llm_payloads", exist_ok=True)
            fname = (
                f"local_llm_payloads/payload_{datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')}_"
                f"{uuid.uuid4().hex}.json"
            )
            with open(fname, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False, indent=2)
            return jsonify({"status": "saved", "path": fname}), 202
        except Exception as e:
            LOG.exception("failed to save payload locally")
            return jsonify({"error": "failed to persist payload locally", "detail": str(e)}), 500

    headers = {
        "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
        "Content-Type": "application/json",
    }
    try:
        r = requests.post(DEEPSEEK_API_ENDPOINT, headers=headers, json=payload, timeout=60)
        r.raise_for_status()
        resp = r.json()
    except Exception as e:
        LOG.exception("llm call failed")
        return jsonify({"error": str(e)}), 502

    alerts = resp.get("alerts") or []
    if alerts:
        with engine.begin() as conn:
            for a in alerts:
                try:
                    conn.execute(
                        text(
                            f"""
                        INSERT INTO alerts (alert_id, severity, parameter, value, recommendation, payload)
                        VALUES (:alert_id, :severity, :parameter, :value, :recommendation, {_json_sql_param("payload")})
                        """
                        ),
                        {
                            "alert_id": a.get("id"),
                            "severity": a.get("severity"),
                            "parameter": a.get("parameter"),
                            "value": a.get("value"),
                            "recommendation": a.get("recommendation"),
                            "payload": json.dumps(a, ensure_ascii=False),
                        },
                    )
                except Exception:
                    LOG.exception("failed to persist alert")

    return jsonify(resp)


if __name__ == "__main__":
    ensure_schema()
    _debug = (os.environ.get("FLASK_DEBUG", "0") or "0").strip().lower() in ("1", "true", "yes")
    app.run(
        host=os.environ.get("HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", 8003)),
        debug=_debug,
    )
