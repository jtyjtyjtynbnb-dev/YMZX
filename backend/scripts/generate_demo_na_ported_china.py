"""
根据 oilfield_sites.json 为每个站点 region 生成演示用传感器时序。
数值带简单周期与若干「事件」；每条 raw JSON 标注虚构的北美源坐标（仅演示叙事，非真实对应）。
运行：在 backend 目录 python scripts/generate_demo_na_ported_china.py
"""
from __future__ import annotations

import hashlib
import json
import math
import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
SITES_PATH = BACKEND_ROOT / "data" / "oilfield_sites.json"
OUT_PATH = BACKEND_ROOT / "data" / "demo_na_ported_china.csv"


def main() -> None:
    cfg = json.loads(SITES_PATH.read_text(encoding="utf-8"))
    sites = cfg.get("sites") or []
    base = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    rows: list[dict] = []

    for si, s in enumerate(sites):
        region = s.get("region") or f"R-{si}"
        terrain = (s.get("terrain_hint") or "中国境内示意区（演示）").strip()
        h = int(hashlib.md5(region.encode("utf-8")).hexdigest()[:8], 16)
        # 虚构「北美源」经纬度，仅写入 raw 说明
        na_lon = -115.0 + (h % 400) / 20.0
        na_lat = 32.0 + (h % 350) / 50.0

        for t in range(28):
            ts = base - timedelta(hours=28 - t)
            phase = (t + si * 3) / 4.5
            ch4 = 0.45 + 0.25 * math.sin(phase) + (h % 11) * 0.03
            h2s = 0.08 + 0.06 * math.sin(phase / 2.1) + (h % 5) * 0.02
            co2 = 400 + (h % 40) + t * 2 + int(8 * math.sin(phase))
            temp_c = 18.0 + (h % 15) / 3.0 + 0.15 * t
            hum = 38 + (h % 30) + int(5 * math.sin(phase / 3))

            # Region-1：末期 H2S 冲高
            if region == "Region-1" and t >= 20:
                h2s += (t - 19) * 1.8
            # Region-2：末期 CH4 冲高
            if region == "Region-2" and t >= 18:
                ch4 += (t - 17) * 0.35
            # 其他区域偶发小波动
            if region not in ("Region-1", "Region-2") and t == 22 and (h % 7) == 0:
                ch4 += 1.2
                h2s += 1.5

            raw_obj = {
                "ported_demo": True,
                "narrative_source": "North America style magnitudes, mapped to China site by region",
                "fictional_na_lonlat": {"lon": round(na_lon, 4), "lat": round(na_lat, 4)},
                "china_site_region": region,
            }
            rows.append(
                {
                    "timestamp": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "region": region,
                    "sensor_id": f"NA-DEMO-{si+1:02d}-{region[:8]}",
                    "methane_ppm": round(ch4, 3),
                    "hydrogen_sulfide_ppm": round(h2s, 3),
                    "co2_ppm": int(co2),
                    "temperature_c": round(temp_c, 1),
                    "humidity_pct": int(min(98, max(10, hum))),
                    "terrain_feature": terrain,
                    "raw_json": json.dumps(raw_obj, ensure_ascii=False),
                }
            )

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUT_PATH.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(
            f,
            fieldnames=[
                "timestamp",
                "region",
                "sensor_id",
                "methane_ppm",
                "hydrogen_sulfide_ppm",
                "co2_ppm",
                "temperature_c",
                "humidity_pct",
                "terrain_feature",
                "raw_json",
            ],
        )
        w.writeheader()
        w.writerows(rows)

    print(f"Wrote {len(rows)} rows to {OUT_PATH}")


if __name__ == "__main__":
    main()
