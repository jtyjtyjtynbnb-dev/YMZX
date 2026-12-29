from __future__ import annotations

import csv
from pathlib import Path
from typing import Any


def _float_cell(row: dict[str, str], *keys: str) -> float | None:
    for k in keys:
        if k in row and row[k] is not None and str(row[k]).strip() != "":
            try:
                return float(str(row[k]).strip().replace(",", ""))
            except ValueError:
                continue
    return None


def normalize_sensor_row(raw: dict[str, str], terrain: str) -> dict[str, Any]:
    out = dict(raw)
    out["terrain_feature"] = terrain
    ch4 = _float_cell(raw, "methane_ppm", "CH4_ppm", "ch4_ppm", "甲烷_ppm")
    h2s = _float_cell(raw, "hydrogen_sulfide_ppm", "h2s_ppm", "H2S_ppm", "硫化氢_ppm")
    temp = _float_cell(raw, "temperature_c", "temp", "温度_c")
    hum = _float_cell(raw, "humidity_pct", "humidity", "湿度_pct")
    out["_normalized"] = {
        "methane_ppm": ch4,
        "hydrogen_sulfide_ppm": h2s,
        "temperature_c": temp,
        "humidity_pct": hum,
    }
    return out


def read_csv_rows(path: Path, max_rows: int = 300) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    with open(path, "r", encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.DictReader(f)
        for i, row in enumerate(reader):
            rows.append({k: (v if v is not None else "") for k, v in row.items()})
            if i + 1 >= max_rows:
                break
    return rows


def normalize_rows_from_payload(rows: list[dict[str, Any]], terrain: str) -> list[dict[str, Any]]:
    """将 API JSON 中的行转为与 CSV 一致的结构并打地形标签。"""
    out: list[dict[str, Any]] = []
    for r in rows:
        sr = {k: ("" if v is None else str(v)) for k, v in r.items()}
        out.append(normalize_sensor_row(sr, terrain))
    return out


def h2s_from_row_dict(r: dict[str, Any]) -> float | None:
    return _float_cell(
        {k: str(v) if v is not None else "" for k, v in r.items()},
        "hydrogen_sulfide_ppm",
        "h2s_ppm",
        "H2S_ppm",
        "硫化氢_ppm",
    )


def methane_from_row_dict(r: dict[str, Any]) -> float | None:
    return _float_cell(
        {k: str(v) if v is not None else "" for k, v in r.items()},
        "methane_ppm",
        "CH4_ppm",
        "ch4_ppm",
        "甲烷_ppm",
    )
