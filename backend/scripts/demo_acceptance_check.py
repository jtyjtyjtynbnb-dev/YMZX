#!/usr/bin/env python3
"""
YMZX — 轻量验收检查（不依赖 pytest）。
默认只读探测；加 --seed 会先 POST 演示种子再测（会改库）。

用法:
  cd backend && python scripts/demo_acceptance_check.py
  python scripts/demo_acceptance_check.py --base-url http://127.0.0.1:8003 --seed
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request


def _get(url: str, timeout: float = 20.0) -> tuple[int, bytes]:
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read()


def _post(url: str, timeout: float = 60.0) -> tuple[int, bytes]:
    req = urllib.request.Request(
        url,
        method="POST",
        data=b"",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read()


def main() -> int:
    ap = argparse.ArgumentParser(description="Demo API acceptance checks")
    ap.add_argument("--base-url", default="http://127.0.0.1:8003", help="Flask 根地址")
    ap.add_argument(
        "--seed",
        action="store_true",
        help="先执行 POST /api/demo/seed（写入演示数据）",
    )
    args = ap.parse_args()
    base = args.base_url.rstrip("/")
    failed = 0

    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal failed
        if cond:
            print(f"[OK] {name}" + (f" — {detail}" if detail else ""))
        else:
            failed += 1
            print(f"[FAIL] {name}" + (f" — {detail}" if detail else ""))

    try:
        st, body = _get(f"{base}/health")
        check("GET /health == 200", st == 200, body[:80].decode("utf-8", errors="replace"))
    except urllib.error.URLError as e:
        print(f"[FAIL] 无法连接 {base}: {e}")
        return 2

    if args.seed:
        try:
            st, body = _post(f"{base}/api/demo/seed")
            check("POST /api/demo/seed", st == 200)
            if st == 200:
                j = json.loads(body.decode())
                check("seed 返回 sensor_rows_inserted", j.get("sensor_rows_inserted", 0) > 0)
        except urllib.error.HTTPError as e:
            check("POST /api/demo/seed", False, str(e))

    try:
        st, body = _get(f"{base}/dashboard/summary")
        check("GET /dashboard/summary == 200", st == 200)
        if st == 200:
            j = json.loads(body.decode())
            for key in (
                "sensor_readings_total",
                "alerts_total",
                "worker_vitals_total",
                "sensor_readings_last_24h",
                "worker_vitals_synthetic_last_24h",
            ):
                check(f"summary 含字段 {key}", key in j)
    except urllib.error.HTTPError as e:
        check("GET /dashboard/summary", False, str(e))

    try:
        st, _ = _get(f"{base}/sensor_readings?limit=3")
        check("GET /sensor_readings", st == 200)
    except urllib.error.HTTPError as e:
        check("GET /sensor_readings", False, str(e))

    try:
        st, body = _get(f"{base}/sensor_readings?limit=1&include_provenance=1")
        check("GET /sensor_readings?include_provenance=1", st == 200)
        if st == 200:
            rows = json.loads(body.decode())
            if rows:
                check("provenance 字段", "provenance" in rows[0])
    except urllib.error.HTTPError as e:
        check("GET sensor_readings provenance", False, str(e))

    try:
        st, body = _get(f"{base}/api/worker/vitals?limit=1")
        check("GET /api/worker/vitals", st == 200)
        if st == 200:
            rows = json.loads(body.decode())
            if rows:
                check("data_lineage 字段", "data_lineage" in rows[0])
    except urllib.error.HTTPError as e:
        check("GET worker vitals", False, str(e))

    for path, label, prefix in (
        ("/api/export/alerts.csv?limit=50", "alerts.csv", b"alert_id,"),
        ("/api/export/sensor_readings.csv?limit=50", "sensor_readings.csv", b"id,"),
        ("/api/export/analysis_reports.csv?limit=50", "analysis_reports.csv", b"id,"),
    ):
        try:
            st, data = _get(f"{base}{path}")
            ok = st == 200 and data.startswith(prefix)
            check(f"GET export {label}", ok)
        except urllib.error.HTTPError as e:
            check(f"GET export {label}", False, str(e))

    if failed:
        print(f"\n共 {failed} 项未通过。")
        return 1
    print("\n全部检查通过。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
