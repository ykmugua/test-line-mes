# 工位批量操作端点与流转查询快路径

- 状态：已接受
- 日期：2026-12-29

## 背景

工位操作台的批量操作（解锁、工件解绑、工件下线、载具解绑）最初由前端逐条循环调用单条接口：单次解锁会多次触发 `flow_store.get_overview_by_barcode` 与 `active_product_repo.list_active`，两者均为"全表加载后在 Python 里过滤/关联"的实现，实测 5000+ 行库上单次 0.3~0.8 秒；批量 4039 条耗时接近 50 分钟。同时单次请求上限缺失，前端一次提交全部条目会被服务端整体拒绝。这属于长期性能边界问题，需要固化查询纪律与批量语义，避免后续新查询回到全表加载模式。

## 决策

### 工位操作台批量端点

新增四个批量端点，语义统一为：

- `POST /api/ui/unlock/batch`、`POST /api/ui/workbench/workpiece-release/batch`、`POST /api/ui/workbench/workpiece-downline/batch`、`POST /api/ui/workbench/tray-unbind/batch`；
- 单次请求最多 500 条，列表为空或超出上限整体返回校验失败；
- 逐条独立事务、逐条调用现有单条 service 函数，单条 `ValidationError` / `NotFoundError` 记为该条失败，不中断其余条目；
- 响应统一为 `{total, success, failed, results: [{key, ok, data?, error?}]}`，`key` 为清洗后的条码/载具号；
- 批量端点与对应单条端点一致使用 `require_feature("flow")`（解锁在 service 内部校验），批量结束后 `dashboard_events.notify("devices")` 只调用一次；
- 解锁批量与单条解锁相同，确认（`confirmed`）是 service 层强制前置条件。

前端在确认弹窗后自动按 500 条分片顺序调用批量端点，不并发；每完成一片更新提示区进度，全部完成后汇总成功/失败提示。

### 流转查询快路径纪律

- 热点查询（按条码取单工件、按条码/载具取在制列表等）禁止"全表加载后在 Python 过滤"；必须使用索引等值查询、`IN` 下推或 `instr` 等可下推的条件，只取候选行相关的关联数据。
- `active_product_repo.list_active` 保持签名与返回结构不变：设备编号解析改为一次 `devices` 映射查询，消灭逐行 N+1；`barcode` 筛选下推为 SQL 过滤，`traycode` 空值与 `/` 占位语义保持与旧实现一致。
- `flow_store.get_overview_by_barcode` 使用专用快路径（等值查询 + 最新日志 `LIMIT 1`），语义与 `list_overview(barcode, limit=1)` 的首条完全一致（精确等值、按 `updated_at DESC, id DESC` 取首）；`list_overview` 本身仍服务台账页全量查询。
- 流转台账的字段派生逻辑（`board_status`、载具字段、最新事件覆盖、设备编号解析等）必须单源收敛在 `flow_store._assemble_overview_item`；全量路径 `_overview_items` 与快路径 `_overview_item_by_barcode` 共用该函数，禁止复制派生逻辑。
- 新的流转查询热点列必须加入 `schema_migration_repo.FLOW_QUERY_INDEXES` 幂等迁移，服务启动时自动 `CREATE INDEX IF NOT EXISTS`。

### SQLite 方言边界

- `active_product_repo.list_active` 的 `barcode` 筛选使用 `instr(flow_workpieces.barcode, 子串) > 0`：这是有意的方言使用点，保持旧实现 Python `in` 的区分大小写子串包含语义（SQLite `LIKE` 对 ASCII 不区分大小写，不能替代）；改动该语义必须同步对应的等价性测试。
- 迁移层的表/索引存在性检测直接使用 `sqlite_master` 与 `PRAGMA table_info`，集中在 `schema_migration_repo`，业务代码不得散落方言 SQL。

### 查询热点索引

随 `ensure_flow_query_indexes()` 幂等迁移创建：

| 索引 | 列 | 用途 |
| --- | --- | --- |
| `idx_flow_workpieces_barcode` | `flow_workpieces(barcode)` | 按条码取工件、批量解锁/释放等等值查询 |
| `idx_flow_active_components_workpiece` | `flow_active_components(workpiece_id)` | 在制行按工件集合回查、删除与唯一性校验 |
| `idx_flow_product_overview_workpiece` | `flow_product_overview(workpiece_id)` | 流转快照按工件集合回查 |
| `idx_flow_product_route_logs_workpiece` | `flow_product_route_logs(workpiece_id)` | 单工件最新流转日志（`ORDER BY occurred_at DESC, id DESC LIMIT 1`） |

## 理由

- 批量语义收敛到服务端：单条独立事务保证部分失败不产生跨条目回滚，也避免前端逐条请求的网络往返放大延迟。
- 查询纪律与单一字段派生来源把"性能优化"从一次性补丁变成长期可执行的约束，后续新增查询有明确模板。
- 索引集中在同一幂等迁移入口，避免散落的 `CREATE INDEX` 和启动顺序问题。

## 后果

- 批量端点最多 500 条的限制是长期契约；前端负责分片，服务端不做跨片聚合。
- 修改流转台账字段派生只能改 `_assemble_overview_item`，全量与快路径行为同步变化；绕过它另写组装逻辑视为架构违规。
- 新增流转热点查询时必须同时评估索引并更新 `FLOW_QUERY_INDEXES` 与本 ADR 的索引清单。
