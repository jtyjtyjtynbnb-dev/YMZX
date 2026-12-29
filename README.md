# YMZX

面向油气生产场景的**安全监测与智能预警**演示系统：Flask 提供 REST API 与前端托管，Vue 3 单页应用承载全部界面。规则引擎负责报警判定，大模型只做解释与报告，内置可替换的合成演示数据。

## 功能视图

| 视图 | 路由 | 内容 |
|---|---|---|
| 总览 | `#/overview` | KPI、近 24h 趋势、告警流水、大模型总评、演示数据 |
| 生产监控 | `#/process` | 全域总览、单井、集输站、水源井、锅炉、联合站、注水井、生产统计、计量配置 |
| 态势地图 | `#/map` | 75 个示意站点、严重度着色、时序、演示/大模型分析 |
| 工人安全 | `#/worker` | 区域读数、体征、告警、撤离提示、语音播报 |
| 威胁分析 | `#/analysis` | JSON 分析、历史报告 |
| 系统诊断 | `#/system` | 版本/环境、AI 多配置状态、自检、接口清单 |

## 技术栈

- **后端**：Python 3.10+、Flask、SQLAlchemy、SQLite（本地演示）、requests、prometheus-flask-exporter
- **前端**：Vue 3、Vue Router、Pinia、Vite、Chart.js、Leaflet
- **大模型（可选）**：DeepSeek、讯飞星辰 MaaS、OpenAI、阿里云百炼、智谱 GLM、Moonshot Kimi、火山方舟、硅基流动、Ollama，以及任意 OpenAI 兼容服务
- **部署方式**：前端构建产物输出到 `backend/web/app`，由 Flask 直接托管，单进程即可运行

## 快速开始

### 一键启动

1. 安装 Python 3.10+（安装时勾选 Add Python to PATH）。
2. 双击根目录 `启动YMZX.bat`：检查/安装依赖，启动 Flask（<http://127.0.0.1:8003/>），3 秒后自动打开浏览器；关闭控制台窗口即停止服务。

### 手动启动

```powershell
cd backend
python -m pip install -r requirements-minimal.txt
python app.py
```

### 前端开发

```powershell
cd frontend
npm install
npm run dev      # http://127.0.0.1:5173，自动代理 8003 后端
npm run build    # 产物输出到 backend\web\app
```

## AI 配置

- 方式一：复制 `.env.example` 为 `backend/.env`，填写 `XFYUN_MAAS_API_KEY` 或 `DEEPSEEK_API_KEY` 等环境变量。
- 方式二：启动后在页面右上角「AI 配置」中维护多份配置档案，支持优先级、自动回退与连通性测试。

真实密钥保存在 `backend/.env` 与 `backend/data/ai_config.json`，两者均已写入 `.gitignore`，请勿提交。

## 目录结构

```
├─ backend/
│  ├─ app.py                  Flask 入口、中间件、业务路由
│  ├─ api/                    蓝图：system / ai / monitoring
│  ├─ oilfield_core/          领域层：规则、隐患、LLM、AI 配置、监测存储
│  ├─ data/                   站点配置、监测配置、演示数据（SQLite 等本地文件不提交）
│  ├─ scripts/                演示数据生成与验收脚本
│  ├─ test_*.py               路由与 AI 配置测试
│  └─ web/app/                Vue 构建产物
├─ frontend/                  Vue 3 + Vite 源码
├─ shots/                     本地验收截图（不提交）
├─ ARCHITECTURE.md            架构说明
├─ README-LOCAL.txt           本地启动、接口与排障说明
└─ 启动YMZX.bat           Windows 一键启动脚本
```

## 测试

```powershell
cd backend
python -m unittest test_smoke_routes test_ai_config -v
```

服务启动后：

```powershell
cd backend
python scripts\demo_acceptance_check.py
```

## 文档

- [架构说明](ARCHITECTURE.md)
- [本地启动与接口说明](README-LOCAL.txt)
- [前端说明](frontend/README.md)
