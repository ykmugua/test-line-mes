# 接口行为说明

本文件记录当前代码中容易误读的 API 行为；正式协议以 `docs/protocols/` 为准，历史被替代方案仅在本节末尾列出。

## 1. 设备端统一约定

- 除 `GET /programs/{filename}` 二进制下载外，所有设备端 JSON 接口返回统一业务信封：`{success, code, message, data}`；业务失败为 HTTP 200 + `success=false`，参数格式错误为 HTTP 422，内部异常为 HTTP 500 + `code="500"`。
- 当前设备端 JSON 路由覆盖 `/api/health`、`/api/program`、`/api/program/status`、`/api/v1/test-results`、`/api/workpiece/check-in`、`/api/open-variables/query`、`/api/open-variables/update`、`/api/device/heartbeat`、`/api/device/test-start`、`/api/device/test-end`、`/api/fixture/code`。
- `/api/ui/*` 页面接口不使用设备端业务信封；`/api/ui/open-variables` 保持原有页面返回格式。

## 2. 程序下发与状态

- `GET /api/program` 当前按未删除且启用的 `programs` / `program_versions` 查询，按版本主键倒序取第一条；`device_id` 必填但仅用于回显，`product` 可选并按 `programs.program_name` 精确过滤，不再按设备-产品程序绑定筛选。
- `GET /api/program` 的 `data` 返回 `manifest`（`{fileCount, manifestHash, files}` 或旧版本 `null`）、`manifest_hash`、压缩包 `sha256`、`download_url`；无匹配时返回空字符串字段和 `manifest=null`，仍是业务成功。
- `POST /api/ui/program-versions` 只接受 `.7z`，字段为 `program_code`、`program_version`、`version_description`（页面“备注”）、`enabled`、`file`；服务端解压校验并计算 `manifest_hash`、`manifest_json`，不接收客户端 `manifest_hash`。
- `GET /api/ui/program-versions/{version_id}/manifest` 返回完整清单；版本不存在或旧版本没有 `manifest_json` 返回 404。`GET /api/ui/master` 的 `program_versions` 只返回 `file_count`，不带完整清单。
- `POST /api/program/status` 是兼容入口：当前没有设备-产品程序绑定表，评估固定返回 `trusted=true`、`can_produce=true`、`reason=""`；不比较上报版本/指纹/自检结果，也不写绑定状态日志。响应中的 `binding_version`、`binding_manifest_hash` 为 `null`。

## 3. 测试报告上传与进站

- `POST /api/v1/test-results` V1.4 程序字段为 `programcode` / `programversion` / `programplanname`（缺失、空字符串、未知字段均为 HTTP 422；`extra="forbid"` 拒绝旧 `programname`）；写 `test_records` 六程序字段 `program_id/program_code/program_version_id/program_version/program_plan_id/program_plan_name`。`"/"` 表示无值：`programcode="/"` 时其余两个字段也必须为 `/`，落库三个 ID 为 NULL、三个快照为 `/`；`programcode` 非 `/` 时 `programversion` 必须非 `/`，`programplanname` 可为 `/`（有程序无计划）。反查失败/组合不合法返回 HTTP 200 + `code=400`。
- 顶层 `result`、`isfinalreport` 与明细 `TestResult` 只接受 JSON 整数 `1/0`；幂等键为 `barcode|devicecode|testexecutetime`（字段 strip 后拼接，`testexecutetime` 为客户端原样字符串，ADR-0036），写入 `test_records.test_no`；`testlongtime`/`stationunit`/程序字段/明细不参与判重。
- 上传按 `componentcode` / `devicecode` / `programcode+programversion+programplanname` 反查内部键（只要求存在且未删除，不要求 enabled，不校验工序绑定），并按在制产品/流转总览解析当前工艺与工序；当前实现不重新检查整个组件可用工艺条件，但会校验当前工序路线、设备工位范围和该设备型号工位治具配置。
- 新报告成功后，在 `resolved_fixture_id` 与 `fixtureunit` 均存在时对 `fixture_testunit_states` 加 1 次；同一报告幂等重试不加。上传不检查设备、工位、治具、测试单元禁用或使用上限，也不改变看板工位/条码槽位状态。
- `POST /api/workpiece/check-in` 是只读校验，不写当前在制、流转或报告。它按在制当前工艺（否则按组件可用工艺反推）检查组件绑定完整性、路线、设备型号/工位治具、设备/工位/治具/测试单元启停、使用上限、载具型号及联锁；这些禁用/上限只在进站接口拦截。
- 当前上传/联锁的程序可信兼容判定恒通过；工件仍因 FAIL 被锁定，报告上传不会自动清除当前在制。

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
