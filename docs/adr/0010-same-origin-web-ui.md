# ADR-0010 FastAPI 同源托管原生 Web UI

## 状态

Accepted

## 背景

MES 页面需要在内网离线环境稳定使用，并同时读取 API 数据和看板实时事件。独立页面进程会引入额外端口、跨进程地址配置、缓存与部署一致性问题；外网 CDN 也不适合工厂内网。

## 决策

- 页面统一采用原生 HTML、CSS 和 JavaScript，实现位于 `src/py_server/web_ui/`。
- FastAPI 同时提供设备接口、页面接口、静态资源和页面入口；浏览器与 API 同源通信。
- 看板实时数据通过 `/ws/dashboard` WebSocket 推送。
- ECharts 等静态资源随项目本地托管，不依赖外网 CDN。
- 页面不再通过独立服务进程访问 API。

## 后果

- 部署只需一个 FastAPI 服务进程和端口，不需要跨域配置。
- 页面与 API 的发布版本天然保持一致，但页面入口调整需要随 API 服务一起发布。
- 浏览器只能经同源 HTTP/WebSocket 访问后端，不允许直接访问 Repository、SQLAlchemy Engine 或 SQLite。
