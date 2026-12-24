# ADR-0028 资源位置编号内部与协议采用 0 基，界面文本序号保持 1 基

## 状态

Accepted

## 背景

设备工位（`station_no` / `stationunit`）、治具测试单元（`fixture_unit_no` / `fixtureunit`）和载具仓位（`tray_slot`）此前在数据库、后端、协议与界面中统一从 1 开始编号，而数组下标、循环索引、SQLite 槽位映射等程序内部逻辑天然从 0 开始，导致代码中频繁出现 `+1` / `-1` 转换和 `or 1` 兜底，容易把合法的 `0` 误判为空值或越界，也容易出现重复平移或漏转换。

另一方面，现场人员、操作员和界面表格习惯把第一台工位、第一个测试单元、第一个仓位称为“1 号”，直接把界面文本全部变成 0 号会降低可读性。因此需要明确区分**机器内部/协议序号**与**人类可读文本序号**。

## 决策

- **内部与协议统一 0 基**：
  - 数据库编号列（`station_no`、`fixture_unit_no`、`tray_slot`，以及 `process_step_resources.station_fixtures_json` 中的 `station_no`）取值从 `0` 开始，范围分别为 `0..station_count-1`、`0..unit_count-1`、`0..capacity-1`，列约束为 `>= 0`。
  - 后端内部逻辑、路径参数（`/stations/{device_id}/{station_no}/...`、`/testunits/{fixture_unit_no}/...`）和 UI 查询/保存接口中的编号字段均使用 0 基。
  - 设备端协议字段 `stationunit`、`fixtureunit`（含 `/api/v1/test-results`、`/api/workpiece/check-in`、`/api/device/heartbeat`、`/api/device/test-start`、`/api/device/test-end`）以及入站请求 `tray_slots` 均使用 0 基值。无治具时 `fixtureunit` 仍传 `/`；无工位指定的心跳不传 `stationunit` 仍兼容刷新全部工位。
  - 前端 JavaScript 内部状态、`data-*` 属性值与发给后端 API 的值保持 0 基。
- **人类可读文本序号保持 1 基**：
  - 页面表格列、卡片标题（如“工位 1”“单元 1”“仓位 1”）、输入框显示值、toast、中文业务报错提示中的工位/测试单元/仓位序号均显示内部值 `+1`；页面工位号输入框接受 `1..limit` 并在存入内部状态时 `-1`。
  - 针对协议字段名本身的格式报错（如 `stationunit 必须为非负整数`、`fixtureunit 0 ...`）保留协议原值，不做 `+1`，避免误导调用方检查请求体。
  - 产品查询页面列表导出与报告模板 CSV 中的人读占位符 `<station_no>`、`<fixture_unit_no>` 输出内部值 `+1`（`NULL` 或空值仍按空值规则输出，负数原样保留）；CSV 表达式（如 `<station_no + 0>` 一类表达式语法）仍基于原始内部值计算。
- **数量字段不变**：`station_count`、`unit_count`、`capacity` 表示数量，继续要求 `>= 1`，默认值仍为 `1`，不参与 `+1` / `-1` 转换。
- **前端防误判规则**：编号为 `0` 是合法值，前后端判断编号是否存在时禁止对编号本身使用 `or 1`、`|| 1`、`if (!stationNo)`；这些兜底只允许用于数量字段。
- **旧库一次性迁移**：
  - `schema_migration_repo.ensure_zero_based_numbering()` 使用 `PRAGMA user_version` 记录迁移版本（`ZERO_BASED_NUMBERING_VERSION = 1`），保证只执行一次。
  - 迁移在旧表结构迁移完成后、状态行补齐前执行：在关闭外键约束并保留索引定义的重建会话中，对包含编号列的既有表（`dashboard_devices`、`dashboard_device_heartbeats`、`device_station_states`、`station_test_states`、`fixture_testunit_states`、`flow_active_components`、`flow_product_route_logs`、`test_records`）重建表，将编号列中 `> 0` 的值减 `1`（`0` 与 `NULL` 不变），并同步平移 `station_fixtures_json` 中的 `station_no > 0` 项。
  - 旧版 `device_heartbeats`（无 `station_no` 或为早期工位表）由随后的 `ensure_device_heartbeat_station_fields()` 单独做 `> 0` 减 1 迁移并用 `INSERT OR IGNORE` 合并，避免被重复减 1。
  - 全新数据库空表平移无副作用；`station_count`、`unit_count`、`capacity` 不修改。
- 本决策更新 ADR-0020、ADR-0021、ADR-0022、ADR-0023 中关于工位/测试单元编号取值范围的约定，其余设备多工位、心跳状态、治具状态与使用次数决策保持不变。

## 后果

- 数组/槽位下标、数据库主外键范围和 API 参数一致，内部逻辑不再需要为下标频繁 `+1`。
- 现场人员看到的工位、测试单元、仓位文本仍然是熟悉的“从 1 开始”。
- 设备端协议接入方需要按 0 基发送 `stationunit` / `fixtureunit`；界面报错中的人类序号与协议字段报错中的原始值需要区分理解。
- 旧库升级通过 `user_version` 保证幂等，只平移一次。
