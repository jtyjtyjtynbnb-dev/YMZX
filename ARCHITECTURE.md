# YMZX — 项目架构

目标：可演示的「油气安全监测与智能预警」应用。Flask 提供 REST API 与前端托管，Vue 3 单页应用负责全部界面（六个视图），一个进程、一次启动。

## 总览

```
浏览器 ── Vue SPA（Vue Router / Pinia / Chart.js / Leaflet）
   │  fetch JSON
   ▼
Flask app.py ── 中间件（request-id / 日志 / JSON 错误）
   ├─ api/ 蓝图        system（meta / routes / diagnostics）
   │                    ai（多 AI 配置 / 支持目录 / 连通性测试）
   │                    monitoring（点位 / 报警 / 计量配置）
   ├─ 业务路由          sensors / alerts / map / dashboard / worker / analysis / demo / export
   └─ oilfield_core/    规则引擎、隐患聚合、LLM、AI 配置、存储
        └─ data/        SQLite、站点配置、monitoring.json、ai_config.json
```

## 目录

```
project地质/
├─ 启动YMZX.bat
├─ backend/
│  ├─ app.py                 入口：配置、中间件、页面与业务路由
│  ├─ api/
│  │  ├─ __init__.py         register_api(app)
│  │  ├─ system.py           /api/meta、/api/routes、/api/diagnostics
│  │  ├─ ai.py               /api/ai/config、/api/ai/config/test、/api/ai/providers
│  │  └─ monitoring.py       /api/monitoring/*
│  ├─ oilfield_core/         领域逻辑（规则/LLM/AI 配置/存储/演示数据）
│  ├─ data/                  SQLite、oilfield_sites.json、monitoring.json、ai_config.json、demo CSV
│  ├─ logs/app.log           轮转日志
│  ├─ web/app/               Vue 构建产物（Flask 托管）
│  └─ test_smoke_routes.py
├─ frontend/                 Vue 3 + Vite 源码
│  ├─ index.html
│  ├─ vite.config.js         build → ../backend/web/app，assetsDir=ui
│  └─ src/
│     ├─ main.js / App.vue
│     ├─ router/             路由（hash，旧地址由后端 302）
│     ├─ api/                http 客户端 + 各资源接口
│     ├─ stores/             Pinia：monitoring、aiConfig、toast
│     ├─ domain/             业务常量（视图配置、站点类型）
│     ├─ composables/        usePolling
│     ├─ utils/              格式化、图表配置、坐标转换
│     ├─ components/         layout / ui（含 AiConfigModal）/ process
│     └─ views/              Overview / Process / Map / Worker / Analysis / System
└─ README-LOCAL.txt
```

## 前端约定

- **视图 = 路由**：`#/overview`、`#/process/:view?`、`#/map`、`#/worker`、`#/analysis`、`#/system`。
- **状态**：跨视图的监测数据放 Pinia（`stores/monitoring.js`），页面局部状态留在组件。
- **请求**：统一走 `api/http.js`，错误封装为 `ApiError`（含 `request_id`），组件只处理提示。
- **图表**：`components/ui/BaseChart.vue` 统一创建/销毁 Chart.js 实例；配置集中在 `utils/charts.js`。
- **轮询**：`composables/usePolling.js`，组件卸载自动清理。
- **AI 配置**：`stores/aiConfig.js` 保存窗口状态与多档案；`components/ui/AiConfigModal.vue` 由顶栏「AI 配置」与系统诊断页打开，支持多份配置、优先级、自动回退、连通性测试与支持目录。
- **样式**：单一设计系统 `src/styles/main.css`（token + 组件 + 视图布局），组件不写散落颜色。

## 后端约定

- **蓝图层**：新增资源接口放 `backend/api/<resource>.py`，通过 `register_api` 注册；业务规则放 `oilfield_core/`。
- **统一错误**：API 路径下的 404/405/500 返回 JSON，带 `request_id`；响应头 `X-Request-ID`。
- **日志**：`backend/logs/app.log` 轮转保存；4xx/5xx 记录请求方法与路径 + request_id。
- **诊断**：`/api/meta`、`/api/routes`、`/api/diagnostics` 供页面与排障使用。
- **AI 配置**：`oilfield_core/ai_config.py` 负责提供商目录、多档案校验、密钥脱敏、环境变量兼容与生效链路；`oilfield_core/llm.py` 统一 OpenAI 兼容调用，按「优先档案 → 其余启用档案」最多尝试 3 份并自动回退。
- **监测存储**：`oilfield_core/monitoring_store.py` 负责校验、读写、聚合；接口只做参数与响应。

## 数据流

| 视图 | 接口 |
|---|---|
| 总览 | `GET /dashboard/summary`、`POST /dashboard/llm_overview`、`POST /api/demo/*` |
| 生产监控 | `GET /api/monitoring/state`；编辑/确认/切换走 `POST/DELETE /api/monitoring/*` |
| 态势地图 | `GET /api/map/config`、`/api/map/sites`、`/api/map/sites/<id>/series`、`/evacuation`、`POST /analyze/sensors` |
| 工人安全 | `GET /sensor_readings`、`/api/worker/vitals`、`/alerts`、`POST /api/worker/vitals/seed` |
| 威胁分析 | `POST /analyze/sensors`、`GET /analysis/reports`、`/analysis/reports/<id>` |
| 系统诊断 | `GET /health`、`/api/meta`、`/api/routes`、`/api/diagnostics`；AI 配置走 `/api/ai/config`、`/api/ai/providers`、`/api/ai/config/test` |

## 构建与验收

```powershell
cd frontend; npm install; npm run build   # 产物 → backend/web/app
cd backend; python -m unittest test_smoke_routes test_ai_config -v
python scripts\demo_acceptance_check.py   # 服务启动后
```

设计原则：规则引擎负责触发，大模型只做解释与报告；合成数据带 `synthetic` 标记；旧地址全部 302 到新路由。
