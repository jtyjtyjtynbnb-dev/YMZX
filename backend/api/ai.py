"""AI 大模型配置接口：多配置档案、支持目录与连通性测试。"""
from __future__ import annotations

import logging
import time

from flask import Blueprint, jsonify, request

from oilfield_core import ai_config, llm

LOG = logging.getLogger(__name__)
bp = Blueprint("ai_api", __name__, url_prefix="/api/ai")


@bp.get("/providers")
def api_ai_providers():
    """支持的 AI 提供商目录（原生 / OpenAI 兼容 / 本地部署 / 自定义）。"""
    return jsonify(
        {
            "ok": True,
            "catalog": ai_config.provider_catalog(),
            "support_levels": [dict(item) for item in ai_config.SUPPORT_LEVELS],
        }
    )


@bp.get("/config")
def api_ai_config():
    """读取 AI 多配置档案（密钥仅返回掩码）。"""
    ai_config.reload_dotenv()
    return jsonify(ai_config.public_config())


@bp.put("/config")
def api_ai_config_save():
    """保存 AI 多配置档案；空密钥沿用已保存密钥或环境变量。"""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "请求体需为 JSON 对象"}), 400
    try:
        config = ai_config.save_config(payload)
    except ai_config.AiConfigError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    return jsonify(
        {
            "ok": True,
            "config": config,
            "message": "AI 配置已保存，分析接口即时生效。",
        }
    )


@bp.post("/config/test")
def api_ai_config_test():
    """测试单份 AI 配置的连通性（不落盘）。"""
    payload = request.get_json(silent=True) or {}
    profile_payload = payload.get("profile") if isinstance(payload, dict) else None
    if not isinstance(profile_payload, dict):
        profile_payload = payload if isinstance(payload, dict) else {}
    try:
        candidate = ai_config.candidate_profile(profile_payload)
    except ai_config.AiConfigError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400

    started = time.perf_counter()
    try:
        result = llm.probe_profile(candidate, timeout=20)
    except Exception as exc:  # noqa: BLE001 - 需要把上游错误原样反馈给配置界面
        elapsed = int((time.perf_counter() - started) * 1000)
        LOG.warning("AI 连通性测试失败 name=%s: %s", candidate.get("name"), exc)
        return (
            jsonify(
                {
                    "ok": False,
                    "error": f"连接失败：{exc}",
                    "latency_ms": elapsed,
                    "profile": candidate.get("name"),
                    "model": candidate.get("model"),
                }
            ),
            502,
        )
    elapsed = int((time.perf_counter() - started) * 1000)
    return jsonify(
        {
            "ok": True,
            "profile": candidate.get("name"),
            "preset": candidate.get("preset"),
            "preset_label": candidate.get("preset_label"),
            "model": result.get("model") or candidate.get("model"),
            "reply": result.get("reply"),
            "usage": result.get("usage") or {},
            "latency_ms": elapsed,
        }
    )
