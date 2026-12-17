# 当前架构摘要

> 文档总索引见 [docs/README.md](../docs/README.md)，业务术语见 [docs/GLOSSARY.md](../docs/GLOSSARY.md)，正式架构决策统一维护在 [docs/adr/README.md](../docs/adr/README.md)。本文件只保留当前架构概览，不再复制历史决策正文。

## 1. 系统定位

项目是设备乙方内部使用的旁路式小型 MES，覆盖程序下发与可信校验、工件入站和工序流转、测试报告上传与查询、测试数据看板、工艺与资源维护以及开放性变量。

## 2. 运行形态

```text
设备 ──HTTP/JSON──▶ FastAPI :8000 ──▶ SQLite(data/mes.db)
浏览器 ──HTTP/WebSocket──▶ FastAPI :8000（同源托管 ui）
```

- 页面实现位于 `src/py_server/ui/`，由 FastAPI 同源托管。
- 服务监听地址与端口由 `scripts/service.json` 统一配置，UI 和 API 共用同一个 FastAPI 监听。
- 看板实时刷新使用 `/ws/dashboard`。
- 图表和静态资源全部本地托管，离线可用。
- 设备接口、页面接口和共用接口统一由 FastAPI 提供。

## 3. 分层与依赖方向

```text
api/routers ──▶ services ──▶ application ──▶ domain
                     │
                     └────▶ repositories ──▶ engine.py ──▶ SQLite
```

| 层 | 目录 | 职责 |
| --- | --- | --- |
| 接入层 | `api/` | 路由、Pydantic 请求模型、响应和异常映射 |
| 服务层 | `services/` | 业务入口、输入校验、用例与仓储编排 |
| 应用层 | `application/` | 多步骤业务用例和事务边界 |
| 领域层 | `domain/` | 无框架、无数据库依赖的稳定业务规则 |
| 数据访问层 | `repositories/` | 唯一允许构造和执行 SQL 的目录 |
| 存储定义 | `engine.py` | SQLAlchemy Core 表定义和连接配置 |
| 原生前端 | `ui/` | HTML/CSS/JavaScript 页面与同源 HTTP/WebSocket 客户端 |

## 4. 数据与状态

- 所有正式数据集中在统一库 `data/mes.db`。
- 当前在制状态与不可变历史分离：释放、解绑、下线只清理当前占用，保留流转日志、锁定日志和测试报告。
- 主数据与配置资源使用业务编号、内部代理键和事实快照共同保证追溯；可软删除资源见 ADR-0006。
- 设备通过 `devices.station_count` 声明 `1..N` 个工位；工序资源按“设备型号 + 工位号”配置治具型号，不另建工位表。
- 测试上报、进站、测试开始、看板和统计均以“工艺 + 设备 + 工位”为基本粒度；报告主表保存 `station_no` 和 `fixture_unit_no`。
- 上传幂等、测试主子表、程序指纹、程序与版本分离、监控设备配置、代理键快照及工位模型分别由 ADR-0002、0005、0007、0008、0018、0019、0020 约定。

## 5. 页面入口

| 页面 | 入口 |
| --- | --- |
| 测试数据看板 | `/ui/dashboard/` |
| 工位操作台 | `/ui/workbench/` |
| 产品查询 | `/ui/product-query/` |
| 工艺与资源 | `/ui/process-resources/` |
| 开放性变量 | `/ui/variables/` |
| Swagger | `/docs` |
| 健康检查 | `/api/health` |

## 6. 目录索引

```text
src/py_server/
├── api/             FastAPI、路由、Schema、WebSocket 与静态 Swagger
├── application/     多步骤业务用例
├── domain/          纯业务规则
├── repositories/    仓储与 SQL
├── services/        业务入口包
├── ui/             原生 Web 页面与共享前端模块
├── config.py        路径、时区、端口与对外地址配置
├── constants.py     跨层业务常量
├── engine.py        数据库表定义与 Engine
├── db.py            时间工具与数据库初始化入口
├── report_csv_export.py  模板化 CSV 渲染
└── seed.py          演示数据
```

## 7. 正式决策索引

- [文档总索引](../docs/README.md)
- [业务术语表](../docs/GLOSSARY.md)
- [ADR 索引](../docs/adr/README.md)
- 新架构决策必须新增到 `docs/adr/` 并更新 ADR 索引；本文件只同步当前架构摘要和链接，不再新增内部 ADR 编号或复制 ADR 正文。
- `gotchas.md` 只记录实现踩坑，`api_notes.md` 只记录接口行为，`task_progress.md` 只记录任务进度。
