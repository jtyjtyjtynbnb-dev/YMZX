# YMZX — 本地一键启动

## 启动

1. 安装 **Python 3.10+**（安装时勾选「Add Python to PATH」）。
2. 双击根目录 **`启动YMZX.bat`**：
   - 检查/安装 Python 依赖（`backend\requirements-minimal.txt`）
   - 启动 Flask：**http://127.0.0.1:8003/**
   - 3 秒后自动打开浏览器
   - **关闭控制台窗口即停止服务**

前端（Vue）已构建好放在 `backend\web\app`，运行时不依赖 Node。

## 六个视图

| 视图 | 路由 | 内容 |
|---|---|---|
| 总览 | `#/overview` | KPI、近 24h 趋势、告警流水、大模型总评、演示数据 |
| 生产监控 | `#/process` | 全域总览、单井、集输站、水源井、锅炉、联合站、注水井、生产统计、计量配置 |
| 态势地图 | `#/map` | 75 个示意站点、严重度着色、时序、演示/大模型分析 |
| 工人安全 | `#/worker` | 区域读数、体征、告警、撤离提示、语音播报 |
| 威胁分析 | `#/analysis` | JSON 分析、历史报告 |
| 系统诊断 | `#/system` | 版本/环境、AI 多配置状态、自检、接口清单；可打开 AI 配置窗口 |

旧地址 `/map/`、`/dashboard/`、`/monitor/`、`/worker/`、`/report/` 自动 302 到新路由。

## 前端开发（可选）

```powershell
cd frontend
npm install        # 首次
npm run dev        # http://127.0.0.1:5173，自动代理 8003 后端
npm run build      # 产物输出到 backend\web\app（Flask 直接托管）
```

技术栈：Vue 3 + Vue Router + Pinia + Vite，图表 Chart.js，地图 Leaflet。

## 后端结构

```
backend/
├─ app.py                 # 入口：配置、中间件（request-id/日志/错误处理）、页面与业务路由
├─ api/                   # 蓝图：system（meta/routes/diagnostics）、ai（多 AI 配置）、monitoring（点位/报警/计量）
├─ oilfield_core/         # 领域层：规则、隐患、LLM、AI 配置、存储
├─ data/                  # SQLite、站点配置、monitoring.json、ai_config.json（含本地密钥，勿提交）
├─ logs/app.log           # 轮转日志（按 request_id 可追踪）
└─ web/app/               # Vue 构建产物（index.html + ui/）
```

## 排障与接口

- `GET /api/meta`：版本、Python、数据库、数据量、当前 AI 提供商/模型/来源与档案数。
- `GET /api/routes`：全部接口清单（路径/方法/说明）。
- `GET /api/diagnostics`：数据库、站点、监测存储、AI 配置、前端产物自检。
- AI 配置：`GET /api/ai/config`、`PUT /api/ai/config`、`POST /api/ai/config/test`、`GET /api/ai/providers`（支持的 AI 目录）。
- 接口错误统一返回 `{"ok": false, "error": "...", "request_id": "..."}`，响应头也带 `X-Request-ID`；对照 `backend\logs\app.log` 即可定位。
- 生产监控接口：`GET /api/monitoring/state`、`POST /api/monitoring/sites`、`DELETE /api/monitoring/sites/<id>`、`POST /api/monitoring/sites/<id>/status`、`POST /api/monitoring/alarms/<id>/ack`、`GET /api/monitoring/export`、`POST /api/monitoring/import`。

## 演示数据

- 首次启动库为空会自动灌入全站演示数据；`AUTO_SEED_DEMO=0` 可关闭。
- 清空重来：删除 `backend\data\oilfield_local.db` 后重启。
- 工艺点位与计量配置：`backend\data\monitoring.json`。

## 大模型（可选，支持多个 AI 同时配置）

- 页面右上角 **「AI 配置」** 或系统诊断页 → **打开 AI 配置窗口**：
  - **多配置档案**：可保存多份配置（不同厂商 / 不同模型），设「优先」，首选失败自动按顺序回退（最多 3 份）；也可一键「关闭 · 仅规则引擎」。
  - **内置支持**：DeepSeek（原生）、讯飞星辰 MaaS（原生）、OpenAI、阿里云百炼（通义千问）、智谱 GLM、Moonshot Kimi、火山方舟（豆包）、硅基流动，以及 Ollama 本地模型和任意自定义 OpenAI 兼容服务。
  - **连通性测试**：保存前可用「测试连接」验证 Base URL、模型与密钥。
- 密钥保存在 `backend\data\ai_config.json`（已加入 `.gitignore`，接口只返回掩码）；也可继续用 `backend\.env` 提供，界面 API Key 留空时自动使用环境变量。
- 支持的环境变量：`XFYUN_MAAS_API_KEY`、`DEEPSEEK_API_KEY`、`OPENAI_API_KEY`、`AI_API_KEY`；`LLM_PROVIDER=auto` 时优先讯飞。

## 自检

```
cd backend
python -m unittest test_smoke_routes test_ai_config -v
```

服务启动后：

```
cd backend
python scripts\demo_acceptance_check.py
```
