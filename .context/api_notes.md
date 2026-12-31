# 接口行为说明

本文件记录当前代码中容易误读的 API 行为；正式协议以 `docs/protocols/` 为准，历史被替代方案仅在本节末尾列出。

## 1. 设备端统一约定

- 除 `GET /programs/{filename}` 成功时返回二进制流外，所有设备端 JSON 接口返回统一业务信封：`{success, code, message, data}`；业务失败为 HTTP 200 + `success=false`，参数格式错误为 HTTP 422，内部异常为 HTTP 500 + `code="500"`；程序文件下载在能力关闭时返回 HTTP 403 业务失败信封。
- 当前设备端 JSON 路由覆盖 `/api/health`、`/api/program`、`/api/program/status`、`/api/v1/test-results`、`/api/workpiece/check-in`、`/api/open-variables/query`、`/api/open-variables/update`、`/api/device/heartbeat`、`/api/device/test-start`、`/api/device/test-end`、`/api/fixture/code`。
- `/api/ui/*` 页面接口不使用设备端业务信封；`/api/ui/open-variables` 保持原有页面返回格式。

## 2. 程序下发与状态

- `GET /api/program` 的 `device_id` 必填，兼容 `product` 继续按 `programs.program_name` 过滤并取最新启用版本；可选 `component_code/process_code/step_no/barcode/program_code/program_version/program_plan_name` 仅在 `program.download.resolve_by_binding` 开启时参与新解析，默认关闭保持旧行为。
- `program.download.resolve_by_binding` 开启后按显式程序标识 → 设备型号 + 组件 + 工艺/工序绑定 → barcode 当前流程（需 flow）→ 设备型号/组件唯一绑定解析；无匹配或多匹配返回明确业务失败，不静默选最新版本。
- `GET /api/program` 响应保留原有 `manifest`（`{fileCount, manifestHash, files}` 或旧版本 `null`）、`manifest_hash`、`sha256`、`download_url`、`server_time`，新增 `program_code` 与 `program_plan_name`，已移除 `last_pull_at`。`program_download` 关闭返回 HTTP 200 + `code="403"`；`program.download.enabled_only` 默认开启控制查询只返回未删除且启用的程序/版本，关闭后允许查停用版本，但文件下载仍校验启用状态。
- `GET /programs/{filename}` 只提供属于未删除且启用程序版本的 `.7z` 文件；能力关闭返回 403，文件不存在或版本停用/删除返回 404。
- `POST /api/ui/program-versions` 只接受 `.7z`，字段为 `program_code`、`program_version`、`version_description`（页面“备注”）、`enabled`、`file`；服务端解压校验并计算 `manifest_hash`、`manifest_json`，不接收客户端 `manifest_hash`。
- `GET /api/ui/program-versions/{version_id}/manifest` 返回完整清单；版本不存在或旧版本没有 `manifest_json` 返回 404。`GET /api/ui/master` 的 `program_versions` 只返回 `file_count`，不带完整清单。
- `POST /api/program/status` 是兼容入口：当前没有设备-产品程序绑定表，评估固定返回 `trusted=true`、`can_produce=true`、`reason=""`；不比较上报版本/指纹/自检结果，也不写绑定状态日志。响应中的 `binding_version`、`binding_manifest_hash` 为 `null`。

## 3. 测试报告上传与进站

- `POST /api/v1/test-results` V1.4 程序字段为 `programcode` / `programversion` / `programplanname`（缺失、空字符串、未知字段均为 HTTP 422；`extra="forbid"` 拒绝旧 `programname`）；写 `test_records` 六程序字段 `program_id/program_code/program_version_id/program_version/program_plan_id/program_plan_name`。`"/"` 表示无值：`programcode="/"` 时其余两个字段也必须为 `/`，落库三个 ID 为 NULL、三个快照为 `/`；`programcode` 非 `/` 时 `programversion` 必须非 `/`，`programplanname` 可为 `/`（有程序无计划）。反查失败/组合不合法返回 HTTP 200 + `code=400`。
- 顶层 `result`、`isfinalreport` 与明细 `TestResult` 只接受 JSON 整数 `1/0`；幂等键为 `barcode|devicecode|testexecutetime`（字段 strip 后拼接，`testexecutetime` 为客户端原样字符串，ADR-0036），写入 `test_records.test_no`；`testlongtime`/`stationunit`/程序字段/明细不参与判重。
- 上传按 `componentcode` / `devicecode` 与六程序字段反查内部键；`program.report.registered`（默认开启）校验存在且未删除，`program.report.enabled`（默认关闭）校验启用与计划未删除，`program.report.binding_match`（默认关闭，依赖 flow）校验当前工序设备型号下的组件程序绑定。slash 组合规则始终不可关闭。
- 整单 `payload.result` 决定工件 PASS/FAIL/锁定/流转推进；明细 `TestResult` 只记录细节，不再通过 `report_test_result` 逐项改工件状态。`flow` 关闭时报告仍写 `test_records`/`test_record_details`、`workpiece_id=NULL`、不读写 `flow_*` 且不要求流程路线配置；`flow` 开启时流程核心账本写入，失败锁定/失败离线/PASS 推进分别由三个 upload 动作模块控制。
- 历史补传（同条码本次 `testexecutetime` 解析后早于已有最新 `test_execute_time`）仍写入报告与明细、累计治具使用次数并计入统计，但跳过 `_apply_flow_actions`，不覆盖当前 `workpiece_status`/`is_locked`/流转快照/流转事件/当前在制；本次时间不早于已有最新时间时才执行流程联动。
- `test_report` 能力覆盖上传、报告/测试履历查询、看板统计与报告 CSV：关闭时上传返回 HTTP 200 + `code="403"`；`/api/ui/product/report-index`、`report-csv/templates`、`report-csv`、`report-details`、`report-traycodes`、`report-filter-options`、`report-query` 以及 `/api/ui/dashboard/statistics`、`/statistics/options` 返回 HTTP 403，前端报告页签、统计页签和流程详情测试履历页签置灰/不可用且不发起对应请求。
- `flow` 能力关闭时，`/api/ui/product/workpieces`、`workpiece/{workpiece}/detail`、`workpiece/{workpiece}/history`、`route/{component_code}`、`flow-overview`、`flow-details`、`active-products`、`flow-filter-options`、工作台入站/释放/下线/解绑及解锁均返回明确 403；报告查询与统计仍可在 `test_report` 开启时使用。
- 报告、明细、治具计量与已启用流程动作在同一事务提交，任一动作失败整单回滚；`fixture_usage.track` 只依赖 `test_report`，与 flow 无关，成功新报告计 1 次，重复幂等不计。
- `POST /api/workpiece/check-in` 始终存在、只读且不设总开关；按 `product_route → device_station → fixture → tray → interlock → fixture_usage_limit → program.registered → program.enabled → program.binding_match` 固定顺序 fail-fast。前五项依赖 `flow`，使用上限依赖 `fixture_usage.track`，程序注册/启用依赖 `program_manage`、绑定匹配还依赖 `flow`。请求新增可选 `programcode`/`programversion`/`programplanname`，缺省、空串、null 均按 `/`；程序校验独立于上传侧 `program.report.*`。全部业务模块关闭时格式校验后放行，成功 `data` 始终返回发现到的 `processcode`/`stepon`，不可得为空串。
- 当前上传/联锁的程序可信兼容判定恒通过；工件仍因 FAIL 被锁定，失败离线保留在制位置和载具，物理释放/下线仍由工位操作台人工执行。

## 4. 工位、治具、看板与工艺资源

- `POST /api/device/heartbeat` 记录 `(device_id, station_no)` 最后心跳；不传 `stationunit` 时兼容刷新该设备全部工位。响应返回工位启用、在线、状态、阈值和最后心跳。
- `POST /api/device/test-start` 请求 `{device_id, stationunit, fixtureunit, barcode}`，校验工位存在与当前工位配置的最大测试单元范围，不检查禁用或使用上限；`POST /api/device/test-end` 只接受 `{device_id, stationunit, fixtureunit, barcode, result}`，结束时间取服务端时间，额外字段返回 422。
- `PATCH /api/ui/stations/{device_id}/{station_no}/enabled` 修改物理工位全局启停；`PATCH /api/ui/fixtures/{fixture_code}/testunits/{fixture_unit_no}/enabled` 修改治具测试单元全局启停；上限和重置分别走 `usage-limit` 与 `usage/reset`。
- `GET /api/ui/master` 返回四张新工艺关系表 `process_step_device_models`、`process_step_station_fixtures`、`process_step_program_bindings`、`process_step_tray_models`，旧 `process_step_resources` 已删除，也不再返回 `processes[].component_no`；`processes[].available_component_codes` 是按绑定即时计算的只读派生字段。
- `POST /api/ui/master/process_step_configuration` 接收工序级 `rows`，原子替换传入工序的 `tray_models`、`device_models`、`station_fixtures` 与 `program_bindings`，允许保存未完成配置；无法确认的服务端校验失败返回 400。
- 看板设备的 `active` 来自当前启用的设备实例与四层配置的实时匹配，只有存在 `process_step_station_fixtures` 工位映射时才活跃；`visible` 只控制当前工艺下的卡片显示，不影响进站、测试、统计或四层配置匹配。停用设备会退出实时匹配，停用单个工位仍保留卡片并显示禁用。
- `GET /api/ui/dashboard/live` 包含 `generated_at_ms`、设备工位的 `status/enabled/online/last_seen_at/heartbeat_timeout_seconds` 与按测试单元生成的 `barcode_slots`；槽位时间戳字段为 `started_at_ms`、`ended_at_ms`、`last_ended_at_ms`。
- `GET/PUT /api/ui/dashboard/settings` 读写 `heartbeat_timeout_seconds` 与 `idle_threshold_seconds`；空闲阈值只将 pass/fail/cancel 槽位恢复为空闲，testing 不自动超时。

## 5. 程序计划与变更边界

- `GET /api/ui/master` 的 `program_plans` 只返回所属程序/版本未删除的计划；计划同版本名称唯一（区分大小写），删除为软删除，同名再次添加恢复原行。
- `PATCH /api/ui/program-versions/{version_id}/plans/{plan_id}` 请求体 `{program_plan_name}`：原地修改计划名并保留 `id`；空名或名称冲突返回 400，目标名被同版本任意记录占用（含软删除占位）均拒绝。
- 计划仍被有效组件程序绑定时禁止删除；引用使用 `program_plan_id`，改名后联表展示即时更新；包含被引用计划的程序版本也禁止删除，返回的错误包含引用位置。
- `test_records` 当前未落库六程序字段改造；CSV 模板也不得提前引用这些字段。

## 6. 已废弃或历史方案（不得作为当前行为）

- `processes.component_no` 仅因兼容旧库保留，当前 API、UI 和运行时均不读写；旧 `process_step_resources` 已物理删除。
- 旧 `/api/test-result`、自定义 `x-device-sn` / `x-timestamp` / `x-request-id` 请求头、V1.3 多数据库和按工序分库说明均为历史方案，已被后续统一库、统一信封和 V1.4 整数协议替代。
- 旧设备-产品程序绑定、程序漂移判定和按程序不可信锁定工件不再属于当前运行链路。

## 产品查询：测试报告/工件流转台账（2026-12-29）
- `GET /api/ui/product/report-query`：无条件且未显式传 `limit` 时按 `test_execute_time DESC, id DESC` 返回最近 50 条；任一筛选或 `quick_search` 非空时在整库范围检索并返回全部匹配项（显式 `limit` 仍生效，无条件默认不再截 200）。
- `GET /api/ui/product/flow-overview`：无条件且未显式传 `limit` 时按 `updated_at DESC, id DESC` 返回最近 50 条；任一筛选或 `quick_search` 非空时在整库范围检索并返回全部匹配项（显式 `limit` 仍生效）。
- 下拉筛选为精确值匹配，`quick_search` 在精确筛选之后按 AND 应用。`report-filter-options` 与 `flow-filter-options` 均从整库去重，UI 不得到当前 50 行中推导。
- `quick_search` 以结果台账中文表头为主要字段名并保留 raw 字段别名；未知字段/非法表达式返回 HTTP 400，不静默返回全部。字段级表达式同时支持显示值和原值：结果 `PASS/FAIL` 与 `1/0`、最终报告 `是/否` 与 `1/0`；`工位/治具单元/仓位` 中文别名按 1 基界面值解析，`station_no/fixture_unit_no/tray_slot` raw 字段按 0 基数据库值解析；普通模糊搜索同时匹配页面显示文本和数据库原值，数组字段按展示文本（逗号/顿号）参与匹配。

## 功能模块配置接口（2026-12-29）

- `GET /api/ui/feature-modules` 返回代码注册表模块、支持作用域、当前上下文生效值/继承来源/阻塞依赖与作用域覆盖；`process_code`/`step_no` 用于解析优先级。
- `PUT /api/ui/feature-modules/{module_key}` 请求 `{scope_type, scope_id, enabled}`，仅管理员会话可写；`enabled=null` 清除该作用域覆盖。未登录返回 401，非管理员或伪造用户名/角色 header 返回 403/401，写接口以 `Authorization: Bearer <token>` 对应的 `user_sessions` + `users.role=admin` 为准。
- `GET /api/ui/feature-modules/audit` 返回同事务审计日志（旧值、新值、操作人、时间、作用域）；配置写入后下一次请求立即生效，不重启。
- `POST /api/ui/users/login` 现在额外返回服务端签发的 `token` 与 `expires_at`；`POST /api/ui/users/logout` 注销当前 Bearer 会话。

- 批量端点：POST /api/ui/unlock/batch 与 /api/ui/workbench/{workpiece-release,workpiece-downline,tray-unbind}/batch。单次最多 500 条；逐条独立事务，单条 ValidationError/NotFoundError 记为该条失败不中断；响应 {total, success, failed, results:[{key, ok, data?, error?}]}；key 为 strip 后的条码/载具号。前端按 500 分片顺序调用。语义长期约定见 docs/adr/0038。

- 上传报告在制写入门控：最终报告的 active_product_repo.upsert 跟随动作开关——PASS 只由 upload.pass_advance_step 驱动；FAIL 由 upload.fail_lock 或 upload.fail_offline 任一开启驱动；三开关全关时不新建也不更新在制（含已在制工件），但 set_workpiece_status/get_or_create_overview/append_route_log 仍写（PASS/FAIL 事件保留）。动作模块默认全开，默认行为不变。

## 统计页分钟级区间与小时趋势（2026-12-30）
- `GET /api/ui/dashboard/statistics` 新增 `start`/`end`（`YYYY-MM-DDTHH:mm`，容忍纯日期：start 补 00:00、end 补 23:59），按业务时区左闭右闭到分钟；`end < start`、非法格式、缺少区间返回 400。旧 `daily_start_date`/`daily_end_date` 保留整天语义；`monthly_start_year`/`monthly_end_year` 未传时从区间年份推导；`hourly_date` 仅保留兼容元数据（`windows.hourly.date`），不再决定小时序列。
- 响应新增 `trend_granularity: "hour" | "day"`。区间覆盖自然整点小时桶数 ≤24 时为 `hour`，`hourly` 覆盖全部小时桶并补零；首尾不完整小时只统计区间内记录；跨自然日标签为 `MM-DD HH:00`，同日为 `HH:00`；天模式或无数据时 `hourly == []`。`daily` 仍为按天聚合，供详情钻取使用。

### 统计接口详情趋势粒度（2026-12-30，Q1–Q4）
- `statistics` 响应的 `devices[]` 每行新增 `hourly`：小时模式下与全局 `stats.hourly` 共用自然整点小时桶与标签（同日 `HH:00`、跨日 `MM-DD HH:00`），覆盖区间全部小时桶并补零；天模式下返回 `[]`；该设备区间无数据时也返回 `[]`。`products[]` 不新增 `hourly`。
- 统计页 4 张钻取趋势图（总生产/合格/不良/设备产量）均使用 `trend_granularity` 切换 `hourly` / `daily`；单线图直接复用全局 `stats.hourly`，设备多线图使用 `devices[].hourly` / `devices[].daily` 并对齐统一 labels、缺值补 0；区间完全无数据保持空态。

## 2026-12-30 POST `/api/workpiece/inbound`

- 设备端首次入站，统一信封：成功 HTTP 200 `code="200"`，业务失败 HTTP 200 + `code=400/403/404/409`，Pydantic 格式错误 HTTP 422，内部异常 HTTP 500 + `code="500"`。
- 受 `flow` 功能模块门控；关闭时返回 HTTP 200 + `success=false, code="403"`，不写入 flow 表。
- `traycode != "/"` 时 `len(barcodes)` 必须严格等于 capacity，`/` 为空仓位但占数组长度；仓位取输入数组 0 基下标。载具已有任何在制返回 409（设备端不得补位）；任一非 `/` 条码已在任意载具/无载具在制中返回 409。
- `traycode == "/"` 时跳过载具存在/启停/载荷/仓位校验，可传任意长度 barcodes，过滤 `/` 后按无载具建档；`stepon` 缺省/空取路线第一道，末道 `next_step="END"`。
- 工位操作台 `POST /api/ui/workbench/inbound` 的按仓位补位行为保持不变；设备首次入站后操作员仍可用 `tray_slots` 补录空闲仓位。

## 在制工件上下文查询（2026-12-30）
- `GET /api/workpiece/context` 读取 `flow_active_components` 当前在制视图；`barcode` 与 `traycode` 缺省或传 `/` 表示不检查该参数，显式空字符串/全空白返回 HTTP 200 + `code="400"` 并提示改传 `/`；两者均不检查返回 HTTP 200 + `code="400"`，message 为 `barcode 与 traycode 至少需要传一个有效参数`；`flow` 关闭为 HTTP 200 + `code="403"`。
- 只传 `barcode` 或只传 `traycode` 时按对应有效参数查在制；两者都有效时以 `barcode` 为主，条码无在制返回 `404`，有在制则比较该行 `traycode` 与请求 `traycode`（无载具按 `/`），不一致返回 `409`，message 为 `工件 {barcode} 当前绑定载具 {在制行traycode}，与请求载具 {traycode} 不一致`。
- 仅按载具查询时，同一载具多行在制的 `componentcode`/`process_code`/`current_step` 任一不一致返回 `409`。按 `barcode`、`barcode+traycode` 或 `traycode` 查到在制后，绑定载具时 `barcodes` 返回同载具全部当前在制条码并按 `tray_slot` 数字升序、条码升序排列（空/非数字仓位排后），无载具时返回 `[该条码]`；同盘一致性 `409` 仅用于仅按 `traycode` 查询，`barcode` 路径不校验。`stepon` 固定为字符串业务编号，接口只读且不触发 dashboard notify。

## POST `/api/ui/dashboard/statistics/multidim`（2026-12-31）
- 请求为 JSON：`start`/`end`（分钟精度）、可选的 `process_code`/`component_code`/`step_no`/`device_code`/`unit`/`station_no` 全局过滤、`dimensions` 列表、`values`（维度 key → 允许值 key 列表）。至少一个分析维度，维度不可重复，不能传未选维度的值筛选；非法维度/值/区间返回 HTTP 400（业务校验错误沿用项目错误处理），Pydantic 结构错误为 422。
- 维度 key：`component`（component_code）、`device`（device_code）、`station`（device_code + station_no，稳定键形如 `DEVICE|0`，界面显示 1 基工位）、`fixture`（fixture_code）、`fixture_unit`（fixture_code + fixture_unit_no，界面显示 1 基单元）、`program`（program_code + program_version）。空串和 `/` 归一化为未记录；程序键为 `code|version`，缺失回退可读标签。
- 分析口径：最终报告按 barcode 取最新、时间左闭右闭到分钟；只分析失败最终报告；失败原因沿用 `_fail_steps` 的失败步骤计数（无步骤归“未记录失败步骤”），每个失败步骤计一次，`failure_reports` 按失败最终报告计数，`failure_steps` 可大于报告数。全局过滤与门控与现有统计接口一致，接口只读。
- 响应包含 `filters`、`active_dimensions`、`dimensions`（六维及可选值）、`groups`（key/values/labels/label/failure_reports/failure_steps/reasons）、`reasons`（全局原因计数）、`total_failure_reports`、`total_failure_steps`。组合按 failure_steps 降序、failure_reports 降序、标签升序；图表由前端取 TOP 10 + 其他，表格保留全量。
- 组合标签去重：选 station 时省略重复的 device 展示项，选 fixture_unit 时省略重复的 fixture 展示项；独立 labels 字典仍保留各维原始标签。
- 旧 `GET /api/ui/dashboard/statistics` 的 `failure_reason_by_device` / `failure_reason_by_station` 字段继续保留兼容，前端不良多维分析不再使用旧设备/工位交叉图。
