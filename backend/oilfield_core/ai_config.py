"""AI 模型配置：多配置档案、提供商目录、密钥脱敏与环境变量兼容。

设计要点：
- 支持同时保存多份 AI 配置（不同厂商/不同模型），按「优先档案 → 其余启用档案」顺序调用，
  失败自动回退到下一份；全部不可用时分析接口回退规则引擎。
- 内置支持的 AI 目录（``PROVIDER_CATALOG``），每项标注「原生支持 / OpenAI 兼容 / 本地部署 / 自定义」。
- 密钥只写入 ``backend/data/ai_config.json``，对外接口只返回掩码；未在界面填写时兼容
  ``DEEPSEEK_API_KEY`` / ``XFYUN_MAAS_API_KEY`` 等环境变量。
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

LOG = logging.getLogger(__name__)

BACKEND_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = BACKEND_ROOT / "data" / "ai_config.json"

CONFIG_VERSION = 2
MAX_PROFILES = 12
MASK_CHAR = "•"

MODES = ("auto", "off")
PROFILE_MODES = ("deepseek", "xfyun_maas", "openai_compatible")

SUPPORT_LEVELS = [
    {
        "id": "native",
        "label": "原生支持",
        "description": "内置协议适配（JSON 输出 / MaaS 专用请求头），推荐用于生产分析。",
    },
    {
        "id": "compatible",
        "label": "OpenAI 兼容",
        "description": "通过标准 /chat/completions 协议接入，复用云端密钥。",
    },
    {
        "id": "local",
        "label": "本地部署",
        "description": "本机或内网 OpenAI 兼容服务，无需外网与密钥。",
    },
    {
        "id": "custom",
        "label": "自定义",
        "description": "手动填写 Base URL 与模型，接入任何 OpenAI 兼容服务。",
    },
]

MODE_LABELS = {
    "deepseek": "DeepSeek 原生 JSON 模式",
    "xfyun_maas": "讯飞星辰 MaaS 模式",
    "openai_compatible": "OpenAI 兼容模式",
}

# 支持的 AI 目录：preset 是稳定标识，mode 决定后端调用方式。
PROVIDER_CATALOG: list[dict[str, Any]] = [
    {
        "preset": "deepseek",
        "label": "DeepSeek",
        "vendor": "深度求索",
        "mode": "deepseek",
        "protocol_label": "OpenAI 兼容 · 原生 JSON 模式",
        "support": "native",
        "support_label": "原生支持",
        "base_url": "https://api.deepseek.com",
        "model": "deepseek-chat",
        "resource_id": "",
        "resource_id_required": False,
        "api_key_required": True,
        "key_hint": "sk-…",
        "docs_url": "https://platform.deepseek.com/api_keys",
        "note": "原生支持 JSON 输出，适合告警分析与全域总评。",
        "recommended": True,
    },
    {
        "preset": "xfyun_maas",
        "label": "讯飞星辰 MaaS",
        "vendor": "科大讯飞",
        "mode": "xfyun_maas",
        "protocol_label": "OpenAI 兼容 · MaaS（lora_id）",
        "support": "native",
        "support_label": "原生支持",
        "base_url": "https://maas-api.cn-huabei-1.xf-yun.com/v2",
        "model": "xopqwen35v35b",
        "resource_id": "0",
        "resource_id_required": True,
        "api_key_required": True,
        "key_hint": "控制台完整 API Key",
        "docs_url": "https://maas.xfyun.cn/",
        "note": "星火/千问等模型；resourceId 作为请求头 lora_id 传递。",
        "recommended": False,
    },
    {
        "preset": "openai",
        "label": "OpenAI",
        "vendor": "OpenAI",
        "mode": "openai_compatible",
        "protocol_label": "OpenAI Chat Completions",
        "support": "compatible",
        "support_label": "OpenAI 兼容",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
        "resource_id": "",
        "resource_id_required": False,
        "api_key_required": True,
        "key_hint": "sk-…",
        "docs_url": "https://platform.openai.com/api-keys",
        "note": "标准 OpenAI 接口；也可替换为任意兼容网关。",
        "recommended": False,
    },
    {
        "preset": "qwen",
        "label": "阿里云百炼（通义千问）",
        "vendor": "阿里云",
        "mode": "openai_compatible",
        "protocol_label": "OpenAI 兼容（DashScope）",
        "support": "compatible",
        "support_label": "OpenAI 兼容",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model": "qwen-plus",
        "resource_id": "",
        "resource_id_required": False,
        "api_key_required": True,
        "key_hint": "sk-…",
        "docs_url": "https://help.aliyun.com/zh/model-studio/developer-reference/compatibility-of-openai-with-dashscope",
        "note": "使用百炼兼容模式地址，模型如 qwen-plus / qwen-turbo。",
        "recommended": False,
    },
    {
        "preset": "zhipu",
        "label": "智谱 GLM",
        "vendor": "智谱 AI",
        "mode": "openai_compatible",
        "protocol_label": "OpenAI 兼容（BigModel）",
        "support": "compatible",
        "support_label": "OpenAI 兼容",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "model": "glm-4-flash",
        "resource_id": "",
        "resource_id_required": False,
        "api_key_required": True,
        "key_hint": "智谱 API Key",
        "docs_url": "https://open.bigmodel.cn/dev/api",
        "note": "GLM 系列模型；模型名可按控制台开通情况调整。",
        "recommended": False,
    },
    {
        "preset": "moonshot",
        "label": "Moonshot Kimi",
        "vendor": "月之暗面",
        "mode": "openai_compatible",
        "protocol_label": "OpenAI 兼容",
        "support": "compatible",
        "support_label": "OpenAI 兼容",
        "base_url": "https://api.moonshot.cn/v1",
        "model": "moonshot-v1-8k",
        "resource_id": "",
        "resource_id_required": False,
        "api_key_required": True,
        "key_hint": "sk-…",
        "docs_url": "https://platform.moonshot.cn/docs",
        "note": "Kimi 长上下文模型，接口与 OpenAI 对齐。",
        "recommended": False,
    },
    {
        "preset": "doubao",
        "label": "火山方舟（豆包）",
        "vendor": "字节跳动",
        "mode": "openai_compatible",
        "protocol_label": "OpenAI 兼容（Ark）",
        "support": "compatible",
        "support_label": "OpenAI 兼容",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "model": "doubao-1-5-pro-32k-250115",
        "resource_id": "",
        "resource_id_required": False,
        "api_key_required": True,
        "key_hint": "Ark API Key",
        "docs_url": "https://www.volcengine.com/docs/82379",
        "note": "模型处填写推理接入点 ID（ep-…）或已开通的模型 ID。",
        "recommended": False,
    },
    {
        "preset": "siliconflow",
        "label": "硅基流动 SiliconFlow",
        "vendor": "硅基流动",
        "mode": "openai_compatible",
        "protocol_label": "OpenAI 兼容",
        "support": "compatible",
        "support_label": "OpenAI 兼容",
        "base_url": "https://api.siliconflow.cn/v1",
        "model": "Qwen/Qwen2.5-7B-Instruct",
        "resource_id": "",
        "resource_id_required": False,
        "api_key_required": True,
        "key_hint": "sk-…",
        "docs_url": "https://docs.siliconflow.cn/",
        "note": "聚合多种开源模型，模型名按平台列表填写。",
        "recommended": False,
    },
    {
        "preset": "ollama",
        "label": "Ollama 本地模型",
        "vendor": "本地推理",
        "mode": "openai_compatible",
        "protocol_label": "OpenAI 兼容（本地）",
        "support": "local",
        "support_label": "本地部署",
        "base_url": "http://127.0.0.1:11434/v1",
        "model": "qwen2.5:7b",
        "resource_id": "",
        "resource_id_required": False,
        "api_key_required": False,
        "key_hint": "无需密钥",
        "docs_url": "https://ollama.com/blog/openai-compatibility",
        "note": "需本机已启动 Ollama；无密钥，适合离线演示。",
        "recommended": False,
    },
    {
        "preset": "custom",
        "label": "自定义 / 自建服务",
        "vendor": "OpenAI 兼容服务",
        "mode": "openai_compatible",
        "protocol_label": "OpenAI Chat Completions",
        "support": "custom",
        "support_label": "自定义",
        "base_url": "",
        "model": "",
        "resource_id": "",
        "resource_id_required": False,
        "api_key_required": False,
        "key_hint": "按服务要求填写，可留空",
        "docs_url": "",
        "note": "任何兼容 /chat/completions 的服务均可接入。",
        "recommended": False,
    },
]

_CATALOG_BY_PRESET = {item["preset"]: item for item in PROVIDER_CATALOG}
_LOCK = threading.RLock()
_CONFIG_CACHE: dict[str, Any] | None = None


class AiConfigError(ValueError):
    """配置校验或读取失败。"""


# ---------------------------------------------------------------------------
# 环境变量兼容
# ---------------------------------------------------------------------------


def reload_dotenv() -> None:
    """重新合并 ``.env``，使修改密钥后无需重启即可生效。"""
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    root_env = BACKEND_ROOT.parent / ".env"
    backend_env = BACKEND_ROOT / ".env"
    if root_env.is_file():
        load_dotenv(root_env, override=False, encoding="utf-8-sig")
    if backend_env.is_file():
        load_dotenv(backend_env, override=True, encoding="utf-8-sig")


def env_secret_map() -> dict[str, str]:
    return {
        "DEEPSEEK_API_KEY": (os.environ.get("DEEPSEEK_API_KEY") or "").strip(),
        "XFYUN_MAAS_API_KEY": (os.environ.get("XFYUN_MAAS_API_KEY") or "").strip(),
        "OPENAI_API_KEY": (os.environ.get("OPENAI_API_KEY") or "").strip(),
        "AI_API_KEY": (os.environ.get("AI_API_KEY") or "").strip(),
    }


def env_key_for(preset: str) -> str:
    """按厂商读取环境变量密钥；自定义服务支持通用 ``AI_API_KEY``。"""
    env = env_secret_map()
    if preset == "deepseek":
        return env["DEEPSEEK_API_KEY"]
    if preset == "xfyun_maas":
        return env["XFYUN_MAAS_API_KEY"]
    if preset == "openai":
        return env["OPENAI_API_KEY"]
    if preset == "custom":
        return env["AI_API_KEY"]
    return ""


def env_status() -> dict[str, Any]:
    env = env_secret_map()
    return {
        "deepseek": bool(env["DEEPSEEK_API_KEY"]),
        "xfyun_maas": bool(env["XFYUN_MAAS_API_KEY"]),
        "openai": bool(env["OPENAI_API_KEY"]),
        "custom": bool(env["AI_API_KEY"]),
        "llm_provider": (os.environ.get("LLM_PROVIDER") or "auto").strip().lower(),
    }


# ---------------------------------------------------------------------------
# 目录与默认值
# ---------------------------------------------------------------------------


def provider_catalog() -> list[dict[str, Any]]:
    """返回支持的 AI 目录副本（含支持级别与默认端点）。"""
    return [dict(item) for item in PROVIDER_CATALOG]


def catalog_entry(preset: str) -> dict[str, Any]:
    return _CATALOG_BY_PRESET.get(preset) or _CATALOG_BY_PRESET["custom"]


def _default_config() -> dict[str, Any]:
    return {
        "version": CONFIG_VERSION,
        "mode": "auto",
        "active_id": "",
        "profiles": [],
        "updated_at": "",
    }


def config_path() -> Path:
    raw = (os.environ.get("AI_CONFIG_PATH") or "").strip()
    return Path(raw) if raw else DEFAULT_CONFIG_PATH


# ---------------------------------------------------------------------------
# 读写与校验
# ---------------------------------------------------------------------------


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _as_text(value: Any, limit: int) -> str:
    if value is None:
        return ""
    return str(value).strip()[:limit]


def _normalize_url(value: Any) -> str:
    url = _as_text(value, 500).rstrip("/")
    if not url:
        return ""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise AiConfigError("Base URL 需为完整的 http(s) 地址，例如 https://api.example.com/v1")
    if parsed.username or parsed.password:
        raise AiConfigError("Base URL 不能包含用户名或密码")
    return url


def _normalize_key(value: Any) -> str:
    key = _as_text(value, 512)
    # 前端回显的是掩码，误提交时视为未填写，避免把掩码当成真实密钥保存
    if MASK_CHAR in key or key.startswith("*"):
        return ""
    # API Key 不应包含空白（粘贴时常见换行），统一去除
    return "".join(key.split())


def _normalize_profile(raw: dict[str, Any], existing: dict[str, Any] | None = None) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise AiConfigError("配置档案格式不正确")
    preset = _as_text(raw.get("preset"), 40) or "custom"
    if preset not in _CATALOG_BY_PRESET:
        preset = "custom"
    meta = catalog_entry(preset)

    profile_id = _as_text(raw.get("id"), 48)
    if not profile_id or not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", profile_id):
        profile_id = "p_" + uuid.uuid4().hex[:10]
    if existing and existing.get("id") == profile_id:
        base_key = existing.get("api_key") or ""
    else:
        base_key = ""
    if bool(raw.get("clear_api_key")):
        api_key = ""
    else:
        submitted_key = _normalize_key(raw.get("api_key"))
        api_key = submitted_key or base_key

    base_url = _normalize_url(raw.get("base_url")) or meta["base_url"]
    model = _as_text(raw.get("model"), 120) or meta["model"]
    name = _as_text(raw.get("name"), 48) or meta["label"]
    resource_id = _as_text(raw.get("resource_id"), 80) or meta.get("resource_id", "")

    if preset == "custom":
        if not base_url:
            raise AiConfigError("自定义服务需填写 Base URL")
        if not model:
            raise AiConfigError("自定义服务需填写模型名称")
    if meta.get("resource_id_required") and not resource_id:
        resource_id = "0"

    return {
        "id": profile_id,
        "name": name,
        "preset": preset,
        "mode": meta["mode"],
        "enabled": bool(raw.get("enabled", True)),
        "base_url": base_url,
        "model": model,
        "resource_id": resource_id,
        "api_key": api_key,
    }


def _load_unlocked() -> dict[str, Any]:
    global _CONFIG_CACHE
    path = config_path()
    if not path.is_file():
        _CONFIG_CACHE = _default_config()
        return _CONFIG_CACHE
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        LOG.warning("AI 配置读取失败，使用默认配置：%s", exc)
        _CONFIG_CACHE = _default_config()
        return _CONFIG_CACHE
    if not isinstance(raw, dict):
        _CONFIG_CACHE = _default_config()
        return _CONFIG_CACHE

    profiles_in = raw.get("profiles")
    profiles: list[dict[str, Any]] = []
    if isinstance(profiles_in, list):
        for item in profiles_in[:MAX_PROFILES]:
            try:
                profiles.append(_normalize_profile(item))
            except AiConfigError:
                continue
    mode = str(raw.get("mode") or "auto").strip().lower()
    if mode not in MODES:
        mode = "auto"
    active_id = _as_text(raw.get("active_id"), 48)
    ids = {p["id"] for p in profiles}
    if active_id not in ids:
        active_id = next((p["id"] for p in profiles if p["enabled"]), profiles[0]["id"] if profiles else "")
    config = {
        "version": CONFIG_VERSION,
        "mode": mode,
        "active_id": active_id,
        "profiles": profiles,
        "updated_at": _as_text(raw.get("updated_at"), 64),
    }
    _CONFIG_CACHE = config
    return config


def load_config() -> dict[str, Any]:
    with _LOCK:
        return _load_unlocked()


def save_config(payload: dict[str, Any]) -> dict[str, Any]:
    """保存配置并返回对外视图；空 API Key 表示沿用已有密钥或环境变量。"""
    if not isinstance(payload, dict):
        raise AiConfigError("请求体需为 JSON 对象")
    profiles_raw = payload.get("profiles")
    if profiles_raw is None:
        profiles_raw = []
    if not isinstance(profiles_raw, list):
        raise AiConfigError("profiles 需为数组")
    if len(profiles_raw) > MAX_PROFILES:
        raise AiConfigError(f"最多保存 {MAX_PROFILES} 份 AI 配置")

    mode = str(payload.get("mode") or "auto").strip().lower()
    if mode not in MODES:
        raise AiConfigError("mode 仅支持 auto 或 off")

    with _LOCK:
        current = _load_unlocked()
        existing_by_id = {p["id"]: p for p in current.get("profiles", [])}
        profiles: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for item in profiles_raw:
            if not isinstance(item, dict):
                raise AiConfigError("配置档案格式不正确")
            profile = _normalize_profile(item, existing=existing_by_id.get(_as_text(item.get("id"), 48)))
            if profile["id"] in seen_ids:
                profile["id"] = "p_" + uuid.uuid4().hex[:10]
            seen_ids.add(profile["id"])
            profiles.append(profile)

        active_id = _as_text(payload.get("active_id"), 48)
        if active_id not in seen_ids:
            active_id = next((p["id"] for p in profiles if p["enabled"]), profiles[0]["id"] if profiles else "")

        config = {
            "version": CONFIG_VERSION,
            "mode": mode,
            "active_id": active_id,
            "profiles": profiles,
            "updated_at": _now(),
        }
        _write_unlocked(config)
        return public_config()


def _write_unlocked(config: dict[str, Any]) -> None:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    text = json.dumps(config, ensure_ascii=False, indent=2)
    tmp.write_text(text, encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)
    global _CONFIG_CACHE
    _CONFIG_CACHE = config
    LOG.info("AI 配置已保存：%s 份档案，模式=%s", len(config.get("profiles", [])), config.get("mode"))


# ---------------------------------------------------------------------------
# 生效链路
# ---------------------------------------------------------------------------


def _profile_with_runtime(p: dict[str, Any], source: str, key: str) -> dict[str, Any]:
    meta = catalog_entry(p.get("preset", "custom"))
    return {
        **p,
        "base_url": p.get("base_url") or meta["base_url"],
        "model": p.get("model") or meta["model"],
        "api_key": key,
        "key_source": source,
        "preset_label": meta["label"],
        "support": meta["support"],
        "support_label": meta["support_label"],
        "mode_label": MODE_LABELS.get(meta["mode"], meta["mode"]),
    }


def _implicit_env_profiles() -> list[dict[str, Any]]:
    """界面未配置任何档案时，沿用 .env 中的密钥（保持旧行为）。"""
    order = ["xfyun_maas", "deepseek"]
    hint = (os.environ.get("LLM_PROVIDER") or "auto").strip().lower()
    if hint == "deepseek":
        order = ["deepseek", "xfyun_maas"]
    out: list[dict[str, Any]] = []
    for preset in order:
        key = env_key_for(preset)
        if not key:
            continue
        meta = catalog_entry(preset)
        if preset == "xfyun_maas":
            base_url = (os.environ.get("XFYUN_MAAS_BASE_URL") or "").strip() or meta["base_url"]
            model = (os.environ.get("XFYUN_MAAS_MODEL") or "").strip() or meta["model"]
            resource_id = (os.environ.get("XFYUN_MAAS_RESOURCE_ID") or "0").strip()
        else:
            base_url = meta["base_url"]
            model = (os.environ.get("DEEPSEEK_MODEL") or "").strip() or meta["model"]
            resource_id = ""
        out.append(
            _profile_with_runtime(
                {
                    "id": f"env-{preset}",
                    "name": f"环境变量 · {meta['label']}",
                    "preset": preset,
                    "mode": meta["mode"],
                    "enabled": True,
                    "base_url": base_url,
                    "model": model,
                    "resource_id": resource_id,
                    "api_key": "",
                },
                "env",
                key,
            )
        )
    return out


def _build_chain(config: dict[str, Any]) -> list[dict[str, Any]]:
    if config.get("mode") == "off":
        return []
    active_id = config.get("active_id") or ""
    saved = [p for p in config.get("profiles", []) if p.get("enabled")]
    saved.sort(key=lambda p: 0 if p["id"] == active_id else 1)

    chain: list[dict[str, Any]] = []
    for p in saved:
        meta = catalog_entry(p.get("preset", "custom"))
        key = p.get("api_key") or env_key_for(p.get("preset", ""))
        if meta.get("api_key_required") and not key:
            continue
        source = "saved" if p.get("api_key") else ("env" if key else "none")
        chain.append(_profile_with_runtime(p, source, key))
    if chain:
        return chain
    return _implicit_env_profiles()


def effective_chain() -> list[dict[str, Any]]:
    """当前生效的调用顺序：优先档案在前，其余启用档案作为自动回退。"""
    with _LOCK:
        return _build_chain(_load_unlocked())


def resolved_preset() -> str | None:
    chain = effective_chain()
    return chain[0]["preset"] if chain else None


def _mask_key(key: str) -> str:
    if not key:
        return ""
    key = str(key)
    if len(key) <= 6:
        return MASK_CHAR * len(key)
    if len(key) <= 12:
        return key[:2] + MASK_CHAR * 4 + key[-2:]
    return key[:4] + MASK_CHAR * 6 + key[-4:]


def public_config() -> dict[str, Any]:
    """对前端暴露的配置视图：不含明文密钥。"""
    with _LOCK:
        config = _load_unlocked()
        chain = _build_chain(config)

    chain_by_id = {p["id"]: p for p in chain}
    profiles: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    for p in config.get("profiles", []):
        meta = catalog_entry(p.get("preset", "custom"))
        key = p.get("api_key") or env_key_for(p.get("preset", ""))
        source = "saved" if p.get("api_key") else ("env" if key else "none")
        required = bool(meta.get("api_key_required"))
        if not p.get("enabled"):
            status, status_label = "disabled", "已停用"
        elif required and not key:
            status, status_label = "missing_key", "缺少密钥"
        else:
            status, status_label = "ready", "就绪"
        if p.get("enabled") and status == "missing_key":
            skipped.append({"id": p["id"], "name": p["name"], "reason": "未配置 API Key，已跳过"})
        profiles.append(
            {
                "id": p["id"],
                "name": p["name"],
                "preset": p["preset"],
                "preset_label": meta["label"],
                "vendor": meta["vendor"],
                "mode": meta["mode"],
                "mode_label": MODE_LABELS.get(meta["mode"], meta["mode"]),
                "support": meta["support"],
                "support_label": meta["support_label"],
                "protocol_label": meta["protocol_label"],
                "enabled": bool(p.get("enabled")),
                "base_url": p["base_url"],
                "model": p["model"],
                "resource_id": p.get("resource_id", ""),
                "resource_id_required": bool(meta.get("resource_id_required")),
                "api_key_required": required,
                "api_key_set": bool(key),
                "api_key_masked": _mask_key(key),
                "api_key_source": source,
                "key_hint": meta["key_hint"],
                "docs_url": meta["docs_url"],
                "note": meta["note"],
                "status": status,
                "status_label": status_label,
            }
        )

    effective_chain_view = [
        {
            "id": p["id"],
            "name": p["name"],
            "preset": p["preset"],
            "preset_label": p["preset_label"],
            "model": p["model"],
            "base_url": p["base_url"],
            "source": p["key_source"],
            "support_label": p["support_label"],
        }
        for p in chain[:4]
    ]
    first = chain[0] if chain else None
    return {
        "ok": True,
        "version": CONFIG_VERSION,
        "mode": config["mode"],
        "active_id": config["active_id"],
        "updated_at": config.get("updated_at", ""),
        "config_path": str(config_path()),
        "profiles": profiles,
        "catalog": provider_catalog(),
        "support_levels": [dict(item) for item in SUPPORT_LEVELS],
        "env": env_status(),
        "effective": {
            "available": bool(chain),
            "provider": first["preset"] if first else None,
            "provider_label": first["preset_label"] if first else "",
            "profile_name": first["name"] if first else "",
            "model": first["model"] if first else "",
            "source": first["key_source"] if first else "none",
            "chain": effective_chain_view,
            "skipped": skipped,
            "fallback": "rules" if not chain else "none",
        },
    }


# ---------------------------------------------------------------------------
# 连通性测试候选
# ---------------------------------------------------------------------------


def candidate_profile(payload: dict[str, Any]) -> dict[str, Any]:
    """把前端编辑中的单份档案补全为可调用配置（密钥可取自已保存配置或环境变量）。"""
    if not isinstance(payload, dict):
        raise AiConfigError("测试参数需为对象")
    existing = None
    profile_id = _as_text(payload.get("id"), 48)
    if profile_id:
        existing = next((p for p in load_config().get("profiles", []) if p["id"] == profile_id), None)
    profile = _normalize_profile(payload, existing=existing)
    meta = catalog_entry(profile["preset"])
    key = profile.get("api_key") or env_key_for(profile["preset"])
    if meta.get("api_key_required") and not key:
        raise AiConfigError(f"{meta['label']} 需要 API Key；请填写密钥，或先通过环境变量提供。")
    if not profile.get("base_url"):
        raise AiConfigError("请填写 Base URL")
    if not profile.get("model"):
        raise AiConfigError("请填写模型名称")
    profile["api_key"] = key
    profile["preset_label"] = meta["label"]
    profile["mode"] = meta["mode"]
    return profile
