# ADR-0035 物理删除旧工序资源宽表

## 状态

Accepted

## 背景

ADR-0033 用 `process_step_device_models`、`process_step_station_fixtures`、`process_step_program_bindings` 和 `process_step_tray_models` 替换了旧的 `process_step_resources` 宽表，并决定先保留旧表兼容。实际运行后，旧表不再被 API、UI、仓储、工作台、设备进站或看板读取；遗留行只是旧配置空值数据。继续保留容易误导后续开发，也无法表达当前结构。

## 决策

- 从数据库模型中移除 `process_step_resources`。
- 新库不再创建该表。
- `db.init_db()` 启动时调用 `drop_legacy_process_step_resources()`，对已有库执行 `DROP TABLE process_step_resources`。
- 旧表数据不迁移、不回填、不转换；如确需历史查询，必须在升级前手工备份 `data/mes.db`。

## 后果

- 已有库启动后旧表消失，旧工序资源配置无法再读取或回退。
- 后续开发必须使用四层新关系表；不能再把旧表或 JSON 字段当作兼容数据源。
- `processes.component_no` 仍保留为废弃列，本次不处理。
