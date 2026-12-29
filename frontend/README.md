# YMZX Web 前端

Vue 3 + Vite 单页应用，构建产物输出到 `../backend/web/app`，由 Flask 直接托管。

## 开发

```powershell
npm install
npm run dev     # http://127.0.0.1:5173，API 代理到 127.0.0.1:8003
```

## 构建

```powershell
npm run build
```

产物：`backend/web/app/index.html` + `ui/*.js|css`。构建后无需重启 Flask。

## 结构

- `src/api/`：HTTP 客户端与资源接口（dashboard / monitoring / map / worker / analysis / system）
- `src/stores/`：Pinia 状态（monitoring、toast）
- `src/router/`：hash 路由，六个视图
- `src/components/`：layout（顶栏）、ui（图表/弹层/KPI 等）、process（生产监控面板）
- `src/views/`：Overview / Process / Map / Worker / Analysis / System
- `src/styles/main.css`：统一设计系统

## 约定

- 新接口先进 `src/api/`，组件不直接 `fetch`。
- 图表统一用 `BaseChart`，配置在 `utils/charts.js`。
- 轮询用 `usePolling`，卸载自动清理。
- 后端错误带 `request_id`，在提示中可展示。
