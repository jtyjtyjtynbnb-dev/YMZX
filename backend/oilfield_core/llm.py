from __future__ import annotations

import json
import logging
import re
from typing import Any

import requests

from .constants import (
    DEEPSEEK_CHAT_URL,
    DEFAULT_MODEL,
    XFYUN_MAAS_DEFAULT_BASE_URL,
    XFYUN_MAAS_DEFAULT_MODEL,
)

LOG = logging.getLogger(__name__)

SYSTEM_PROMPT = """你是「YMZX」大模型分析引擎。用户会提供一批来自已建成油田设施的传感器时序数据，并已标注地形特征。
请严格输出一个 JSON 对象（不要 Markdown 代码围栏），键名必须使用英文，结构如下：
{
  "terrain_special_assessment": "针对该地形特点的专项安全评估（中文）",
  "hazards": [
    {
      "location": "隐患位置或区域/设备描述",
      "root_cause": "根因分析",
      "severity": "low|medium|high|critical",
      "description": "现象与风险说明"
    }
  ],
  "recommended_evacuation": ["针对工人的具体步骤1", "步骤2", "..."],
  "evacuation_route_hint": "结合地形与风向的疏散方向/路线文字提示"
}
要求：结合甲烷、硫化氢、温湿度等数据判断是否存在超标或趋势异常；若数据中存在明显危险信号，severity 不得低于 high。"""

DASHBOARD_OVERVIEW_SYSTEM_PROMPT = """你是「YMZX」全域态势分析官。用户会提供后台聚合的看板统计（传感器、告警、体征、报告等多源指标，含近24小时趋势）。
请严格输出一个 JSON 对象（不要 Markdown 代码围栏），键名必须使用英文，结构如下：
{
  "overall_status": "normal | attention | critical 三选一，对应整体态势",
  "summary_zh": "3～6 句中文，概括当前全域风险与运行态势",
  "key_risks": ["需要优先关注的风险点1", "风险点2"],
  "recommendations": ["可执行的处置或管理建议1", "建议2"],
  "data_gaps": ["若统计中暴露的盲区，如某类数据不足"],
  "metrics_comment": {
    "alerts": "对告警数量与严重度的解读",
    "sensors": "对读数活跃度与区域的解读",
    "workers": "对工人体征异常情况的解读",
    "reports": "对分析报告产出情况的解读"
  }
}
要求：结论须与用户提供的数据一致，不要编造不存在的站点名或数值；若指标整体平稳，overall_status 应为 normal 并说明可控点。"""


def extract_json_object(text: str) -> dict[str, Any]:
    text = text.strip()
    m = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
    if m:
        text = m.group(1).strip()
    return json.loads(text)


def build_user_content(rows: list[dict[str, Any]], terrain: str) -> str:
    slim = []
    for r in rows:
        n = r.get("_normalized") or {}
        slim.append(
            {
                "timestamp": r.get("timestamp") or r.get("ts"),
                "region": r.get("region"),
                "sensor_id": r.get("sensor_id"),
                "terrain_feature": r.get("terrain_feature"),
                "methane_ppm": n.get("methane_ppm"),
                "hydrogen_sulfide_ppm": n.get("hydrogen_sulfide_ppm"),
                "temperature_c": n.get("temperature_c"),
                "humidity_pct": n.get("humidity_pct"),
            }
        )
    return (
        f"地形特征标签：{terrain}\n\n"
        "下列为传感器读数样本（可能含异常），请按系统要求输出 JSON：\n"
        f"{json.dumps(slim, ensure_ascii=False, indent=2)}"
    )


class LlmError(RuntimeError):
    """大模型调用失败：包含 HTTP 状态与响应摘要，异常信息可直接展示。"""


def _chat_endpoint(base_url: str) -> str:
    base = (base_url or "").strip().rstrip("/")
    if not base:
        raise LlmError("未配置 API Base URL")
    return base + "/chat/completions"


def _post_chat(
    api_key: str,
    user_content: str,
    *,
    base_url: str,
    model: str,
    system_prompt: str | None = None,
    resource_id: str | None = None,
    json_mode: bool = False,
    timeout: int = 120,
    max_tokens: int = 4096,
    temperature: float = 0.2,
    extra_body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """POST 一次 OpenAI 兼容的 chat/completions，返回原始响应与文本内容。"""
    url = _chat_endpoint(base_url)
    if not (model or "").strip():
        raise LlmError("未配置模型名称")
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if (api_key or "").strip():
        headers["Authorization"] = f"Bearer {api_key.strip()}"
    rid = str(resource_id or "").strip()
    if rid and rid != "0":
        headers["lora_id"] = rid
    elif rid == "0":
        # 讯飞星辰部分模型要求显式 resourceId，0 也是合法值
        headers["lora_id"] = "0"

    sys_p = system_prompt if system_prompt is not None else SYSTEM_PROMPT
    body: dict[str, Any] = {
        "model": model.strip(),
        "messages": [
            {"role": "system", "content": sys_p},
            {"role": "user", "content": user_content},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    if extra_body:
        body.update(extra_body)

    try:
        r = requests.post(url, headers=headers, json=body, timeout=timeout)
    except requests.RequestException as exc:
        raise LlmError(f"网络请求失败：{exc}") from exc
    if not r.ok:
        detail = " ".join((r.text or "").split())[:300]
        raise LlmError(f"HTTP {r.status_code}" + (f"：{detail}" if detail else ""))
    try:
        data = r.json()
    except ValueError as exc:
        raise LlmError("接口响应不是合法 JSON") from exc
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise LlmError("接口响应缺少 choices[0].message.content") from exc
    return {"data": data, "content": content or ""}


def call_openai_compatible_api(
    api_key: str,
    user_content: str,
    *,
    base_url: str,
    model: str,
    system_prompt: str | None = None,
    resource_id: str | None = None,
    json_mode: bool = False,
    timeout: int = 120,
    extra_body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """调用任意 OpenAI 兼容接口，并按约定解析 JSON 分析结果。"""
    result = _post_chat(
        api_key,
        user_content,
        base_url=base_url,
        model=model,
        system_prompt=system_prompt,
        resource_id=resource_id,
        json_mode=json_mode,
        timeout=timeout,
        extra_body=extra_body,
    )
    return extract_json_object(result["content"])


def call_deepseek_api(
    api_key: str,
    user_content: str,
    model: str = DEFAULT_MODEL,
    *,
    system_prompt: str | None = None,
) -> dict[str, Any]:
    base_url = DEEPSEEK_CHAT_URL.removesuffix("/chat/completions")
    return call_openai_compatible_api(
        api_key,
        user_content,
        base_url=base_url,
        model=model,
        system_prompt=system_prompt,
        json_mode=True,
    )


def call_xfyun_maas_api(
    api_key: str,
    user_content: str,
    *,
    base_url: str = XFYUN_MAAS_DEFAULT_BASE_URL,
    model: str = XFYUN_MAAS_DEFAULT_MODEL,
    resource_id: str | None = "0",
    timeout: int = 120,
    system_prompt: str | None = None,
) -> dict[str, Any]:
    """
    讯飞星辰 MaaS HTTP 推理（与 OpenAI Chat Completions 兼容）。
    API Key 为控制台「服务管控」中的完整密钥；resource_id 对应控制台 resourceId，经请求头 lora_id 传递。
    千问等模型未必支持 response_format=json_object，故仅用提示词约束 JSON，并由 extract_json_object 解析。
    """
    return call_openai_compatible_api(
        api_key,
        user_content,
        base_url=base_url,
        model=model,
        resource_id=resource_id,
        timeout=timeout,
        system_prompt=system_prompt,
        extra_body={"search_disable": True},
    )


def call_llm_profile(
    profile: dict[str, Any],
    user_content: str,
    *,
    system_prompt: str | None = None,
    timeout: int = 120,
) -> dict[str, Any]:
    """按配置档案的协议模式调用大模型（deepseek / xfyun_maas / openai_compatible）。"""
    mode = str(profile.get("mode") or "openai_compatible")
    resource_id = profile.get("resource_id") if mode == "xfyun_maas" else None
    extra_body = {"search_disable": True} if mode == "xfyun_maas" else None
    return call_openai_compatible_api(
        str(profile.get("api_key") or ""),
        user_content,
        base_url=str(profile.get("base_url") or ""),
        model=str(profile.get("model") or ""),
        system_prompt=system_prompt,
        resource_id=resource_id,
        json_mode=(mode == "deepseek"),
        timeout=timeout,
        extra_body=extra_body,
    )


def probe_profile(profile: dict[str, Any], *, timeout: int = 20) -> dict[str, Any]:
    """连通性测试：发一条最小请求，返回回复摘要、实际模型与耗时由调用方计算。"""
    mode = str(profile.get("mode") or "openai_compatible")
    result = _post_chat(
        str(profile.get("api_key") or ""),
        "请只回复：OK",
        base_url=str(profile.get("base_url") or ""),
        model=str(profile.get("model") or ""),
        system_prompt="你是「YMZX」的连通性检查助手，只回复 OK，不要输出其他内容。",
        resource_id=profile.get("resource_id") if mode == "xfyun_maas" else None,
        json_mode=False,
        timeout=timeout,
        max_tokens=64,
        temperature=0,
        extra_body={"search_disable": True} if mode == "xfyun_maas" else None,
    )
    data = result["data"]
    return {
        "reply": (result["content"] or "").strip()[:200] or "(空响应)",
        "model": data.get("model") or profile.get("model"),
        "usage": data.get("usage") or {},
    }


def call_profiles_with_fallback(
    profiles: list[dict[str, Any]],
    user_content: str,
    *,
    system_prompt: str | None = None,
    model_override: str = "",
    limit: int = 3,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, list[dict[str, Any]]]:
    """按优先级依次调用，成功即返回；失败记录原因并尝试下一份配置。"""
    attempts: list[dict[str, Any]] = []
    for profile in list(profiles or [])[: max(1, limit)]:
        attempt = dict(profile)
        if model_override:
            attempt["model"] = model_override
        try:
            parsed = call_llm_profile(attempt, user_content, system_prompt=system_prompt)
            return parsed, attempt, attempts
        except Exception as exc:  # noqa: BLE001 - 回退链路需要记录每份配置的失败原因
            LOG.warning("llm profile failed name=%s: %s", attempt.get("name"), exc)
            attempts.append(
                {
                    "profile": attempt.get("name"),
                    "preset": attempt.get("preset"),
                    "error": str(exc)[:240],
                }
            )
    return None, None, attempts
