"""
油田站场多探头 / 多时段合成演示数据（非实测）。
甲烷、H₂S、CO₂ 等写入 sensor_readings；raw 中可带简要演示元数据（不含外部场景类比文案）。
"""
from __future__ import annotations

import hashlib
import math
from datetime import datetime, timedelta


def _h(s: str) -> int:
    return int(hashlib.md5(s.encode("utf-8")).hexdigest()[:8], 16)


def _xinjiang_geographic(region: str, terrain_hint: str) -> bool:
    """地理上属新疆/塔里木/准噶尔示意带。"""
    r = (region or "").strip()
    t = terrain_hint or ""
    if r.startswith("XJ-"):
        return True
    if r in ("Tarim-Demo", "Junggar-Demo", "Region-1"):
        return True
    return "新疆" in t


def _leak_story_aggressive(region: str) -> bool:
    """仅约 1/7 站点使用强抬升模拟「异常事件」，其余站点保持常态波动（地图多为正常/轻微）。"""
    return (_h(region) % 10) == 0


def build_mine_oilfield_sensor_rows(
    sites: list[dict],
    now: datetime | None = None,
    *,
    steps: int = 24,
    channels: int = 2,
) -> list[dict]:
    """
    每站点 steps×channels 条时序（默认 24×2），时间跨度约数小时；多通道便于地图曲线展示。
    """
    now = now or datetime.utcnow()
    steps = max(4, min(int(steps), 120))
    channels = max(1, min(int(channels), 6))
    rows: list[dict] = []

    for si, s in enumerate(sites):
        region = (s.get("region") or "").strip() or f"R-{si}"
        terr = (s.get("terrain_hint") or "油田站场（演示）").strip()
        seed = _h(region)
        geo_xj = _xinjiang_geographic(region, terr)
        aggressive = geo_xj and _leak_story_aggressive(region)
        xj_mild = geo_xj and not aggressive

        esc_r1 = max(6, int(steps * 0.62))
        esc_r2 = max(5, int(steps * 0.55))
        esc_bh = max(7, int(steps * 0.70))
        esc_aggr = max(5, int(steps * 0.58)) if aggressive else 999
        esc_mild_xj = max(10, int(steps * 0.78)) if xj_mild else 999

        for step in range(steps):
            minutes_ago = max(0, (steps - 1 - step) * 12 + (seed % 11))
            for ch in range(channels):
                ts = now - timedelta(minutes=minutes_ago, seconds=ch * 4)
                phase = step / 3.0 + (seed % 17) / 50.0 + ch * 0.31
                ch4 = 0.55 + 0.12 * math.sin(phase) + (seed % 30) / 200.0 + step * 0.022
                h2s = 0.04 + 0.05 * math.sin(phase / 1.7) + (seed % 11) / 400.0
                co2 = 405 + (seed % 45) + step * 3 + int(6 * math.sin(phase)) + ch * 2
                temp_c = 17.5 + (seed % 80) / 30.0 + step * 0.1 + ch * 0.15
                hum = min(93, 32 + (seed % 45) + step * 2 + ch)

                if aggressive and step >= esc_aggr:
                    k = step - esc_aggr + 1
                    ch4 += k * 0.22
                    h2s += k * 0.32
                    co2 = int(co2 + k * 2 + ch)
                elif xj_mild and step >= esc_mild_xj:
                    k = step - esc_mild_xj + 1
                    ch4 += k * 0.05
                    h2s += k * 0.035

                elif region in ("Sichuan-Demo", "Ordos-Demo") and step >= esc_r1:
                    k = min(step - esc_r1 + 1, 6)
                    ch4 += k * 0.12
                    h2s += k * 0.2
                if region == "Region-2" and step >= esc_r2:
                    kk = min(step - esc_r2 + 1, 5)
                    ch4 += kk * 0.2
                if region in ("Bohai-Demo", "Liaohe-Demo") and step >= esc_bh:
                    h2s += min(5.5, (step - esc_bh + 1) * 0.38)

                if aggressive and step >= max(0, steps - 3):
                    flare = step - (steps - 3)
                    ch4 += 0.2 * flare
                    h2s += 0.08 * flare

                meta = {
                    "data_kind": "synthetic_oilfield_station_demo",
                    "disclaimer": "合成演示数据，非现场实测",
                    "channel_index": ch,
                }
                if aggressive:
                    meta["scenario_hint"] = "demo_escalation_sample"
                rows.append(
                    {
                        "timestamp": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "region": region,
                        "sensor_id": f"OGW-OFP-{si+1:03d}-Z{ch}-S{step:03d}",
                        "methane_ppm": round(ch4, 3),
                        "hydrogen_sulfide_ppm": round(h2s, 3),
                        "co2_ppm": int(co2),
                        "temperature_c": round(temp_c, 1),
                        "humidity_pct": int(hum),
                        "terrain_feature": terr,
                        "demo_station_meta": meta,
                    }
                )

    return rows


def build_mine_oilfield_worker_vitals(
    sites: list[dict],
    now: datetime | None = None,
    *,
    workers_per_site: int = 4,
    time_points: tuple[int, ...] | None = None,
) -> list[dict]:
    """每站点多名工人 × 多时间点合成体征（演示）。"""
    now = now or datetime.utcnow()
    workers_per_site = max(1, min(int(workers_per_site), 8))
    offs = time_points or (240, 190, 140, 95, 55, 25, 12)
    rows: list[dict] = []
    roles = ("司钻", "巡检", "泥浆工", "安全员", "电工", "仪控", "罐区工", "队长")

    for si, s in enumerate(sites):
        region = (s.get("region") or "").strip() or f"R-{si}"
        terr = (s.get("terrain_hint") or "").strip()
        seed = _h(region)
        geo_xj = _xinjiang_geographic(region, terr)
        aggressive = geo_xj and _leak_story_aggressive(region)
        stress = 1.0
        if aggressive:
            stress = 1.28
        elif geo_xj:
            stress = 1.06
        elif region in ("Region-1", "Region-2", "Sichuan-Demo", "Ordos-Demo", "Bohai-Demo"):
            stress = 1.18

        for wi in range(workers_per_site):
            wid = f"W-OGF-{si+1:02d}-{wi+1}"
            role = roles[(si + wi) % len(roles)]
            n_t = len(offs)
            for ti, mins_ago in enumerate(offs):
                ts = now - timedelta(minutes=int(mins_ago) + wi * 5 + seed % 11)
                progress = (n_t - 1 - ti) / max(n_t - 1, 1)
                hr = int(70 + (seed % 22) + wi * 4 + progress * 14 * stress)
                sys_bp = int(116 + (seed % 16) + wi * 2 + progress * 10 * stress)
                dia_bp = int(74 + (seed % 12) + wi * 2)
                if stress > 1.15 and ti == 0:
                    hr += int(18 * (stress - 1))
                    sys_bp += int(12 * (stress - 1))
                rows.append(
                    {
                        "ts": ts,
                        "worker_id": wid,
                        "region": region,
                        "heart_rate_bpm": min(165, hr),
                        "systolic_bp": min(185, sys_bp),
                        "diastolic_bp": min(115, dia_bp),
                        "synthetic": True,
                        "notes": f"油田作业区演示体征｜{role}｜合成",
                    }
                )

    return rows
