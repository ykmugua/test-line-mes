# 接口行为说明

### V1.3 上传接口要点（2026-11-18）
- 路径：`POST /api/v1/test-results`（机台）；旧 `/api/test-result` 保留供内部。
- 请求头必填：x-device-sn（须==payload.barcode）、x-timestamp、x-request-id（幂等键，重试复用）。
- 明细字段名是 `LowerValue`（JSON 示例为准）。
- 业务码：0 成功 / 40001 参数错误 / 40003 SN 不匹配 / 409 冲突 / 50000 内部错误。
- 服务端不解析数值/布尔/时间字符串（协议层）；内部入库仍复用 services.report_test_result 做可信性判定。


- 主数据种子文件支持环境变量 `MES_MASTER_SEED_FILE` 覆盖；测试用 `tests/fixtures/master_data.json`，生产/开发默认用 `src/py_server/master_data.json`。

- 新增只读设备接口 `/api/workpiece/check-in`：device router 接收严格小写字段 `barcode/devicecode/stationunit/fixturecode/traycode`；application/workpiece_check_in.py 编排只读校验；repositories/workpiece_checkin_repo.py 承载所有 SQL。业务失败为 HTTP 200 + success=false/code=400，参数格式错误 422，内部异常 500。复用 InterlockPolicy、ProgramTrustPolicy 和现有程序绑定/前道 PASS 规则。接口不写 active_products、不写 ProductFlow、不改测试报告。

- 测试报告上传的工序切换只由 `isfinalreport=true` 触发；`false` 只入报告/结果，不改变产品当前工序或流转状态。终态切换按 `process_routes.success_next_step/fail_next_step`，成功切到下一工序时 `active_products.current_step` 同步为下一工序；终态则自动解绑整盘。

- 最终报告 `isfinalreport=true` 才触发工序切换；成功后 `active_products.current_step` 更新为路线 `success_next_step`，同时按“新的当前工序”再查下一次成功下站写入 `next_step`。例如 MAX-TEST 工序 1 通过后应为 `current_step=2, next_step=END`；`isfinalreport=false` 不切换工序。

- 工件解锁不再无条件 upsert `active_products`：只有产品原本就在当前在制表中时才同步更新；已因 FAIL/LOCK/END 下线的工件解锁后仍保持不在制，只更新工件锁状态和 ProductFlow 历史。新增 `active_product_repo.get_active()` 精确查询。

- `product_flow_store.create_inbound()` 对已有 `product_overview.barcode` 改为更新而非重复插入，修复解锁后重新入站触发唯一索引 500。回归覆盖“失败下线 → 解锁 → 重新入站”。全量测试 136 passed。

UI 解锁数据链路：`GET /api/ui/workpieces/locked` 现在合并 ProductFlow `workpieces` 工件锁与 `product_overview.board_status='lock'` 流转锁；两类锁定都可执行解锁，并写 `unlock_logs` + `product_route_log`。`GET /api/ui/product/active-products` 读取 `ProductFlow.db.active_products`，不再读取 `mes.db`。

GET /api/ui/product/flow-details 现在使用 barcode 查询参数（原 flow_table 已删除），返回字段不含 flow_table。

V1.3 测试终态（isfinalreport=true 且 LOCK/FINAL）现在只释放条码对应的当前在制工件；同载具其他工件不受影响。手动载具解绑仍然是整盘动作。

TestReport.db 新表字段使用用户指定大小写（Id/TestNo/...），查询仓储把新字段映射为 UI 既有小写结构，避免改 UI/API 入参。旧表数据按用户要求直接删除，不做迁移。

GET /api/ui/product/report-query 仍接受 step_no 参数，但 TestRecord 不再存储 StepNo；筛选由查询层从明细 TestStep（如 S1_01）推导。

POST /api/device/test-start 接收 `device_id + stationunit`，状态不再写入数据库，仅在当前 FastAPI 进程内按设备工位记录，并影响 `/api/ui/stations/{device_id}/{station_no}/status` 显示；服务重启后该状态清空。

- 旧别名 `with_product_flow_conn` / `with_report_conn` / `get_details_engine` / `get_product_flow_engine` / `get_report_engine` 已从生产代码移除，统一使用 `with_conn` / `with_read_conn` / `get_engine`。

- UI 适配新版统一库：测试报告查询/详情与履历统一改用 test_records 新字段（id/barcode/component_code/process_code/step_no/device_code/station_no/fixture_code/fixture_unit_no/program_name/program_version/test_execute_time/test_long_time/result/is_final_report/fail_count/fail_test_steps），明细改用 test_record_details 的 snake_case 字段；report-filter-options 不再返回 db_name / 默认库，改为 source_table 与新筛选键。

- 工艺路线收敛为串行有序工序：API `/api/ui/master` 的 process_routes 仅返回 id/process_code/sequence_no/step_no/created_at，不再返回 success_next_step/fail_next_step；UI 工艺详情改为“顺序号 + 工序”，下一工序由 sequence_no 顺序推导。

- 设备状态接口说明（2026-12-18 已由下方新约定替代）：工位状态只看心跳和工位启停（禁用 > 离线 > 在线）；条码测试状态只看 test-start/test-end。


- 产品查询适配新版表：工件流转查询列表改为 flow_product_overview 新字段展示（barcode/product_model/process_code/flow_status/current_step/next_step/tray_code/tray_slot/last_test_result/last_test_device_id/last_test_at/last_event_type/last_event_note/updated_at），隐藏 id/workpiece_id；筛选条件改为 barcode/product_model/process_code/tray_code/tray_slot/flow_status/current_step/last_test_device_id。测试报告筛选与列表沿用 test_records 新字段。

- 产品查询明细适配完成：flow-details 仅返回 flow_product_route_logs 新字段；report-index/report-query 返回 test_records 正式字段并额外带 record_id 供详情接口调用，不在 UI 表格显示；report-details 仅返回 test_record_details 正式字段。

- flow_product_overview 快照来源按新版 Excel 修订：last_test_result/last_test_device_id/last_test_at 取该工件最新 test_records（按 create_time + id 排序），last_event_type/last_event_note 取最新 flow_product_route_logs（按 occurred_at + id 排序）。测试报告上传后与写入流转事件后均刷新快照；不改表结构、不重建现有数据。

step_no/from_step/to_step 语义补全：test_records.step_no 优先取当前在制 current_step，其次 flow_product_overview.current_step，再按产品默认工艺第一道工序；入站事件 from_step=START，to_step=首工序；测试成功 to_step=下一工序或 END，测试失败 to_step=LOCK，from_step=当前工序。START/END/LOCK 作为内置流转工序自动写入 steps（enabled=0、remark=内置流转标记，不显示），并从 list_steps 中过滤。历史数据不回填。

- `GET /api/program` 返回 `manifest_hash`、`manifest`（`{fileCount, manifestHash, files}` 或 `null`）、压缩包 `sha256` 与 `download_url`；不返回 `manifest_url`。
- `POST /api/program/status` 以 `manifest_hash`/`manifestHash` 作为程序指纹上报；`sha256_ok` 仅表示设备自检/下载完整性结果。
- `POST /api/ui/program-versions` 请求字段：`program_code`、`program_version`、`version_description`、`enabled`、`file`；不再接收 `manifest_hash`，只接受 `.7z`，服务端计算并返回 `manifest_hash` 与 `file_count`。
- `GET /api/ui/program-versions/{id}/manifest` 返回完整程序清单；版本不存在或旧版本无 `manifest_json` 时返回 404。
- `/api/ui/master` 的 `program_versions` 只含 `file_count`，不携带完整 `manifest_json`。


- 2026-12-11 起 API 路由直接导入服务子模块：联锁/测试使用 `services.operations`，设备控制/看板使用 `services.dashboard`，程序使用 `services.programs`，业务异常从 `services.common` 导入。全量测试 157 passed。

- `/api/ui/dashboard/statistics` 新增字段：`range_metrics`、`products`、`failures`、`failure_records`、`failure_by_device`、`production_rows`；`devices[*].daily` 与 `products[*].daily` 提供子维度每日趋势。全量测试 158 passed。

- `/api/v1/test-results` 明细新增可选 `MeasureUnit`，默认 `/`；服务端原样保存为 `test_record_details.measure_unit`。`/api/ui/product/report-details` 返回同名字段。回归：`160 passed`。

- 原生工艺与资源页面新增 `PATCH /api/ui/program-versions/{version_id}`（请求体 `ProgramVersionPatch`：`version_description`、`enabled` 可选），用于保存版本说明或启用状态；现有 `DELETE /api/ui/program-version/{version_id}` 保持停用被引用版本、未被引用时删除版本的行为。
- `POST /api/ui/master/programs` 只保存程序主数据时保留既有活动版本；`POST /api/ui/master/program_versions` 的版本行可携带 `version_enabled`，`replace_programs()` 会恢复被软删除的版本。
- `process_routes` 与 `process_step_resources` 按 `(process_code, step_no)` 业务键关联；原生页面保存路线只写路线表，不删除已有资源行。

- 新增 `PATCH /api/ui/master/{key}/enabled`，请求体 `MasterEnabledPatch`：`record_id`、`enabled`；`key` 支持 `steps/devices/trays/fixtures/programs/components/processes`，返回 `{key, record_id, enabled}`，记录不存在返回 404。程序版本继续使用 `PATCH /api/ui/program-versions/{version_id}`。

## 2026-12-17 设备工位、治具与监控接口
- `/api/v1/test-results` 顶层字段包含 `stationunit`、`fixturecode`、`fixtureunit`；`fixturecode` 无值传 `/`，`fixtureunit` 无值传 `/`。幂等键仍为 `barcode + testexecutetime + devicecode + testlongtime`。
- `/api/workpiece/check-in` 请求字段为 `barcode/devicecode/stationunit/fixturecode/fixtureunit/traycode`；校验顺序依次包含设备工位范围、设备/工位启用状态、设备型号 + 工位的治具型号、治具/测试单元启用状态和载具型号。
- `/api/device/test-start` 请求字段为 `device_id`、`stationunit`、`fixtureunit`、`barcode`。（2026-12-18 起改为按治具测试单元粒度；旧 `workpiece` 已移除。）
- `GET /api/ui/dashboard/devices?process_code=...` 返回该工艺的“设备 + 工位”配置，字段包含 `device_id / device_code 映射后的设备业务编号 / station_no / visible / sort_order / active / fixture_models / steps`。
- `POST /api/ui/dashboard/devices/process` 接收 `{process_code}`，自动补齐该工艺当前工序资源匹配的设备工位。
- `PUT /api/ui/dashboard/devices/order` 接收 `{process_code, stations: [{device_id, station_no}]}`，仅调整当前工艺顺序，不删除休眠配置。
- `PATCH /api/ui/dashboard/devices/{device_id}/stations/{station_no}/visible?process_code=...` 切换指定工艺、设备、工位的看板显示状态。
- `GET /api/ui/stations/{device_id}/{station_no}`、`/status`、`/barcodes`、`/fail-details` 均按设备工位读取；`/fail-details` 可选 `process_code` 查询参数，并固定返回业务时区“今天”的失败明细（`barcode`、`failed_step` 等）。
- 工序资源保存接口 `POST /api/ui/master/process_step_resources` 接收 `station_fixtures: [{device_model, station_no, fixture_model}]`；同一工序内设备型号 + 工位唯一，`station_no` 为 0 基，保存时校验设备型号存在且 `0 <= station_no < station_count`。
- 旧 `/api/ui/dashboard/devices/process` 和工艺监控配置继续使用 `process_code`；`dashboard_devices` 唯一键为 `(process_id, device_id, station_no)`。

## 2026-12-18 工位状态、心跳与测试生命周期
- `POST /api/device/heartbeat` 请求 `{device_id, stationunit}`；不传 `stationunit` 时兼容刷新设备全部工位。响应返回工位 `enabled`、`online`、`status`（在线/离线/禁用）、`heartbeat_timeout_seconds`、`last_seen_at`。
- `POST /api/device/test-start` 请求 `{device_id, stationunit, fixtureunit, barcode}`，按单个治具测试单元把槽位置为“测试中”。
- 新增 `POST /api/device/test-end`：请求只允许 `{device_id, stationunit, fixtureunit, barcode, result}`，`result` 为 `1=通过 / 0=失败 / -1=取消`；`ended_at`、`reason` 及其他额外字段返回 422。结束时间取服务端收到请求的当前业务时间，重复相同结果幂等且不刷新首次结束时间，不同结果冲突。
- `/api/v1/test-results` 不修改监控工位状态和条码槽位；只写测试报告、测试履历、流转、锁定、KPI 和统计。
- `GET /api/ui/dashboard/live` 的设备行现在包含 `status`（工位状态）、`enabled`、`online`、`last_seen_at`、`heartbeat_timeout_seconds`、`barcode_slots`（测试单元状态）；`barcode_slots` 的 `test_status` 为 `idle/testing/pass/fail/cancel`。
- `PATCH /api/ui/stations/{device_id}/{station_no}/enabled` 请求 `{enabled: bool}`，切换物理工位全局启停状态；禁用状态优先于在线/离线，禁用工位不能调用 `test-start`。
- `GET/PUT /api/ui/dashboard/settings` 读写 `{heartbeat_timeout_seconds, idle_threshold_seconds}`；修改后广播 devices 刷新。
- `GET /api/ui/stations/{device_id}/{station_no}/status` 返回工位状态（在线/离线/禁用）、启用状态、最近心跳和当前离线阈值。
- 空闲阈值只把已完成状态（通过/失败/取消）恢复为空闲；`测试中`不会因空闲阈值自动超时。
- `GET /api/ui/master` 的 `devices` 行新增 `station_states: [{station_no, enabled}]`，按 `0..station_count-1` 返回原始工位状态；工艺与资源设备列表通过单个“设置工位”按钮打开弹窗，并在弹窗内通过 `PATCH /api/ui/stations/{device_id}/{station_no}/enabled` 切换工位；设备级 `devices.enabled=0` 只作为父级停用，不覆盖工位原始状态。
- `POST /api/ui/master/devices` 和初始化迁移会按 `0..station_count-1` 补齐 `device_station_states`，新工位默认启用；`station_count` 缩小时删除超出范围的旧记录，重新增加时新工位默认启用。

## 2026-12-18 fixture 命名统一、治具测试单元状态与进站拦截
- `device_heartbeats` 更名为 `dashboard_device_heartbeats`；`needle_beds` 更名为 `fixtures`，`needle_bed_code/name/number/model` 更名为 `fixture_code/name/number/model`；`test_records.needle_bed_id` 更名为 `fixture_id` 并外键引用 `fixtures.id`。
- `process_step_resources.station_fixtures_json` 内部键 `needle_bed_model` 更名为 `fixture_model`；`/api/ui/master` 返回 `fixtures` key 和 `fixtures[].testunit_states`，设备/工序/程序/UI 均使用 fixture 命名。
- 新增 `fixture_testunit_states`：按 `fixture_id + fixture_unit_no` 保存治具测试单元启停；按 `fixtures.unit_count` 补齐 0..unit_count-1 行，新单元默认启用，缩小时删除越界行；`fixtures.enabled=0` 时有效状态为禁用但不覆盖原始单元状态。
- `PATCH /api/ui/fixtures/{fixture_code}/testunits/{fixture_unit_no}/enabled` 切换治具测试单元，返回 `fixture_enabled / testunit_enabled / enabled`。
- 禁用状态只在 `POST /api/workpiece/check-in` 拦截；该接口新增必填 `fixtureunit` 字段，无治具时传 `/`。`POST /api/device/test-start`、`POST /api/device/test-end`、`POST /api/v1/test-results` 不因设备/工位/治具/测试单元禁用而拒绝。

## 2026-12-18 治具测试单元使用次数与上限
- `fixture_testunit_states` 新增 `usage_count`（默认 0）和 `max_usage_count`（可空，空为不限）；每次成功写入新的 `/api/v1/test-results` 整单报告，对 `fixture_id + fixture_unit_no` 加 1，PASS/FAIL 都计入，一条报告只计 1 次，重复幂等上传不计。
- 达到上限属于派生状态 `max_usage_count IS NOT NULL AND usage_count >= max_usage_count`，不自动覆盖 `enabled`；只在 `POST /api/workpiece/check-in` 拦截，`test-start`、`test-end`、`/api/v1/test-results` 不拦截。
- 新增 `PATCH /api/ui/fixtures/{fixture_code}/testunits/{fixture_unit_no}/usage-limit`（body `{max_usage_count: int | null}`）和 `POST /api/ui/fixtures/{fixture_code}/testunits/{fixture_unit_no}/usage/reset`；重置为 0 时保留启停状态和上限。
- `GET /api/ui/master` 的 `fixtures[].testunit_states` 返回 `usage_count / max_usage_count / usage_limit_reached`；工艺与资源治具列表和“设置单元”弹窗同步展示并支持维护。

## 2026-12-18 看板条码槽位累计时间字段
- `/api/ui/dashboard/live` 和 WebSocket `dashboard.devices` 增加 `generated_at_ms`，供前端按服务端时钟计算当前时间。
- `barcode_slots[]` 保留 `test_time` 字符串快照，并增加 `started_at / ended_at / last_ended_at` 与对应的 `*_ms` 毫秒时间戳。
- 测试中槽位返回 `started_at_ms`；通过/失败/取消返回 `started_at_ms + ended_at_ms`；超过空闲阈值转成空闲后清空条码但保留 `last_ended_at_ms`；从未结束过的空闲槽位三个时间戳均为 `null`。

## 2026-12-24 编号 0 基与界面 1 基显示
- 工位 `station_no`/`stationunit`、治具测试单元 `fixture_unit_no`/`fixtureunit`、载具仓位 `tray_slot`（含入站请求 `tray_slots` 与路径参数 `{station_no}`、`{fixture_unit_no}`）在数据库、后端、API 协议和前端内部状态中统一为 0 基：`0..station_count-1`、`0..unit_count-1`、`0..capacity-1`；数量字段仍为 `>=1`。
- UI 表格、卡片文本（工位 N / 单元 N / 仓位 N）、输入框显示值、toast、中文业务提示中的序号统一为内部值 `+1`；工位号输入框输入 `1..limit`，保存时 `-1`。协议字段名类报错（如 `stationunit 必须为非负整数`）保留协议原值。
- 编号 `0` 合法，禁止对编号用 `or 1` / `|| 1` / `!stationNo` 兜底。
- 旧库由 `ensure_zero_based_numbering()` 按 `PRAGMA user_version=1` 一次性把正整数编号减 1（`NULL`/`0` 不变）并重建相关表索引；legacy `device_heartbeats` 在随后心跳迁移中单独减 1 并 `INSERT OR IGNORE` 合并。详见 ADR-0028。


## 2026-12-25 设备端治具码查询接口
- 新增只读设备接口 `GET /api/fixture/code?fixture_number=...`；按去除首尾空格的治具识别编号精确匹配未删除治具，返回统一业务信封 `{success, code, message, data}`，与 `check-in` / `test-results` 一致。
- 成功 HTTP 200、`code="200"`，`data` 返回 `fixture_code / fixture_name / fixture_number / fixture_model / unit_count / enabled / remark / testunit_states`；`testunit_states` 按 0 基 `fixture_unit_no` 返回 `enabled / usage_count / max_usage_count / usage_limit_reached`。
- 未找到或已删除返回 HTTP 200 + `success=false, code="404"`；命中多个未删除治具返回 HTTP 200 + `success=false, code="409"`；参数缺失/空/全空白返回 422；内部异常返回 HTTP 500 + `success=false, code="500"`。
- 已禁用治具仍正常返回并带 `enabled=false`，不在本接口拦截；设备/治具/测试单元禁用与使用上限仍只在 `/api/workpiece/check-in` 拦截。`fixtures.fixture_number` 暂不增加数据库唯一约束。


## 2026-12-25 设备端 API 统一业务响应信封
- 除程序文件下载 `GET /programs/{filename}` 外，所有设备端 JSON 接口统一返回 `{success, code, message, data}`；业务失败 HTTP 200 + `success=false`，参数格式错误 HTTP 422，内部异常 HTTP 500 + `code="500"`。
- 统一覆盖 `/api/health`、`/api/program`、`/api/program/status`、`/api/v1/test-results`、`/api/workpiece/check-in`、`/api/open-variables/query`、`/api/open-variables/update`、`/api/device/heartbeat`、`/api/device/test-start`、`/api/device/test-end`、`/api/fixture/code`。
- 公共信封构造与 `ServiceError` 映射集中在 `src/py_server/api/device_response.py`；业务状态码为字符串：`200` 成功、`400` 校验失败、`404` 不存在、`409` 冲突、`500` 内部异常。
- `POST /api/v1/test-results` 的内部异常由原 HTTP 200/code 400 改为 HTTP 500/code 500；重复和校验失败仍为 HTTP 200/code 400。
- `/api/ui/open-variables` 保持页面接口的 `{code: 0, data}` 格式；开放性变量页面 `variables.js` 的 `unwrap()` 同时兼容设备端新信封与页面旧格式。
- 新增 ADR-0029，并同步设备端 API 文档、MES 上传接口文档、README、架构摘要和全量测试。


## 2026-12-25 测试结果字段 INTEGER 编码
- `POST /api/v1/test-results` 请求的 `result`、`isfinalreport`、明细 `TestResult` 改为严格 JSON 整数 `1/0`：`result` 1=PASS/0=FAIL，`isfinalreport` 1=最终报告/0=非最终报告，`TestResult` 1=通过/0=失败；旧字符串/布尔/null 返回 422，整数越界返回业务失败 400。
- 数据库 `test_records.result`/`is_final_report`、`test_record_details.test_result`、`flow_product_overview.last_test_result` 改为 `INTEGER` 并约束 `IN (0,1)`；`is_final_report` 默认 0。旧库启动迁移自动转换旧文本值，保留 ID 和外键，未知值迁移报错中止。
- 查询/筛选 API：`/api/ui/product/report-query` 返回整数 `result`/`is_final_report`，只接受 `0/1` 筛选参数；`/api/ui/product/report-details` 与测试履历返回整数 `test_result`/`TestResult`；工件/流转状态枚举仍保持文本。
- UI 展示层用 `formatResult`/`formatFinalReport` 把 `1/0` 映射为原有文字；CSV 模板继续用 `bool:` 把 `1/0` 显示为通过/失败、是/否。`workpiece_status`、`flow_status`、看板槽位状态不变。
- 新增 ADR-0030，并同步数据库/协议/CSV/README/指南文档及迁移测试。

## 2026-12-28 程序计划（program_plans）主数据与程序页维护
- 新增 `program_plans` 表：`id` / `program_version_id`（FK → `program_versions.id`）/ `program_plan_name` / `deleted`，`UNIQUE(program_version_id, program_plan_name)`；不存 `program_id` 与组件号，旧数据不回填。
- 新增 `POST /api/ui/program-versions/{version_id}/plans`（body `{program_plan_name: str}`）：去首尾空格后非空、同版本内唯一（区分大小写）；名称已存在且未删除返回 400，同名已软删除记录会被恢复并返回原 `id`；版本不存在/已删除返回 404。
- 新增 `DELETE /api/ui/program-versions/{version_id}/plans/{plan_id}`：软删除返回 `{id, program_version_id, program_plan_name, deleted: 1}`；计划不属于该版本或不存在返回 404。
- `GET /api/ui/master` 新增 `program_plans` 数组（含 `program_code`/`program_name`/`program_version` 联表字段），只返回计划、所属程序与程序版本均未删除的行；`GET /api/ui/master/program_plans` 可取同一列表。
- 程序页版本行操作列提供 `程序计划设置（N）` 按钮，弹窗 `程序计划设置 · {程序号} {版本}` 内支持新增/删除（即时生效、删除有确认、无改名、无启停），只读角色不显示操作列。

## 2026-12-28 工艺资源重构接口
- `GET /api/ui/master` 移除 `process_step_resources` 和工艺行 `component_no`，新增 `process_step_device_models`、`process_step_station_fixtures`、`process_step_program_bindings`、`process_step_tray_models`；`processes[].available_component_codes` 是按工序绑定即时计算的只读派生字段。
- 新增 `POST /api/ui/master/process_step_configuration`：`rows[]` 每行按 `process_code/step_no` 接收 `tray_models` 与 `device_models[{device_model, station_fixtures[{station_no, fixture_model}], program_bindings[{component_id, program_plan_id}]}]`，原子替换传入工序并允许未完成配置；另可分别 POST 四张新关系表。
- `DELETE /api/ui/program-versions/{version_id}/plans/{plan_id}` 在计划仍被有效组件程序绑定时返回 400，错误中包含引用工艺、工序、设备型号和组件；解除绑定后可软删除。
- 工作台 `/api/ui/workbench/processes`、手动入站和设备进站按组件程序绑定反推组件可用工艺；进站优先使用在制产品的当前工艺。看板设备工位匹配改用新设备型号层和工位治具表，不再解析旧 JSON。

- 补充保护：包含被有效组件程序绑定程序计划的程序版本，`DELETE /api/ui/program-version/{version_id}` 也返回 400 并列出引用位置，避免删除版本使有效计划悬空。
