# ADR-0022 治具命名统一、治具测试单元状态与进站拦截边界

## 状态

Accepted

> 使用次数与次数上限由 ADR-0023 增补。

## 背景

> 编号说明：文中测试单元 `1..N` 编号约定已由 [ADR-0028](./0028-zero-based-resource-ordinals.md) 调整为内部/协议 0 基、界面文本 1 基显示。

- 旧数据库表 `needle_beds` 和列 `needle_bed_*` 与页面和领域术语“治具”不一致。
- 设备工位心跳由看板监控使用，表名 `device_heartbeats` 未体现归属。
- 一个治具可以配置多个测试单元 `fixtures.unit_count`，需要像设备工位一样按测试单元保存全局启停状态。
- 现场对禁用状态的拦截边界有明确要求：设备、工位、治具或治具测试单元被禁用时，只在工件进站校验中拦截，不能阻断测试开始、测试结束和测试报告上传。

## 决策

### 1. 命名统一

- `device_heartbeats` 更名为 `dashboard_device_heartbeats`；旧表数据迁移到新表，心跳接口路径和语义不变。
- `needle_beds` 更名为 `fixtures`，列 `needle_bed_code / needle_bed_name / needle_bed_number / needle_bed_model` 更名为 `fixture_code / fixture_name / fixture_number / fixture_model`。
- `test_records.needle_bed_id` 更名为 `fixture_id`，外键指向 `fixtures.id`；原有 `fixture_code` 快照继续保留。
- `process_step_resources.station_fixtures_json` 内的键 `needle_bed_model` 更名为 `fixture_model`。
- 页面主数据 key、API、UI store/config、种子 JSON、Python 函数与文档统一使用 `fixtures` / `fixture_*`；旧库升级迁移代码可读取旧名称，但不作为新接口别名保留。

### 2. 治具测试单元状态

- 新增 `fixture_testunit_states`：`id, fixture_id, fixture_unit_no, enabled, updated_at`，唯一约束 `(fixture_id, fixture_unit_no)`，`fixture_id` 外键指向 `fixtures.id`。
- 保存治具或初始化迁移时，按 `fixtures.unit_count` 补齐 `1..N` 行，新增测试单元默认启用；`unit_count` 缩小时删除越界记录。
- `fixtures.enabled` 继续作为治具主数据总开关；治具测试单元的有效状态为 `fixtures.enabled AND fixture_testunit_states.enabled`。
- `GET /api/ui/master` 的 fixtures 行返回 `testunit_states: [{fixture_unit_no, enabled}]`；治具列表通过单个“设置单元”按钮弹窗维护测试单元启停，接口为 `PATCH /api/ui/fixtures/{fixture_code}/testunits/{fixture_unit_no}/enabled`。

### 3. 禁用拦截边界

- `/api/workpiece/check-in` 是唯一按设备、工位、治具、治具测试单元禁用状态拦截的接口；请求体增加 `fixtureunit` 字段，无治具时传 `/`。
- `POST /api/device/test-start`、`POST /api/device/test-end` 和 `POST /api/v1/test-results` 不因上述禁用状态拒绝请求，只保留各自的结构和业务校验。
- 工位禁用仍由 `device_station_states` 保存，治具测试单元禁用由 `fixture_testunit_states` 保存；两者与看板隐藏 `dashboard_devices.visible` 保持独立。

### 4. 旧库迁移

- 迁移保留治具主键、测试报告 `fixture_id` 引用和工序资源 JSON 配置；旧 `needle_beds`、`device_heartbeats` 在数据迁移完成后删除。
- 设备工位状态和治具测试单元状态均在初始化和保存时全量补齐，保证数据库能直接查到每个工位/测试单元的启停记录。

## 后果

- 数据库、API、UI 和文档统一使用 fixture 命名；旧库升级由启动迁移自动完成。
- 禁用状态不再影响设备测试开始/结束和报告上传，现场设备必须在测试前调用进站校验以获得正确的禁用拦截。
- 进站校验新增 `fixtureunit` 字段；未配置治具时仍要求 `fixturecode=/` 且 `fixtureunit=/`。

## 替代关系

- 本 ADR 更新 ADR-0020 中保留 `needle_beds` 命名的决定，以及 ADR-0021 中 `device_heartbeats` 命名和“禁用工位不能调用 test-start”的拦截边界；其余决定继续有效。
