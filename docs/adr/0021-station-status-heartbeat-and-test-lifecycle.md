# ADR-0021 工位状态、心跳与测试生命周期解耦

## 状态

Accepted

> 部分更新：`device_heartbeats` 已由 ADR-0022 更名为 `dashboard_device_heartbeats`；禁用状态拦截收敛到 `/api/workpiece/check-in`，`test-start` / `test-end` / 报告上传不再因禁用状态拒绝。

## 背景

> 编号说明：文中 `1..station_count` / `1..N` 的工位与槽位编号约定已由 [ADR-0028](./0028-zero-based-resource-ordinals.md) 调整为内部/协议 0 基、界面文本 1 基显示。

原看板卡片把工位在线/离线与测试进行中/通过/失败混在同一个状态字段中，测试开始只记录在进程内，测试报告上传还会反向影响卡片状态。现场需要把两类状态拆开：

- 工位状态：在线、离线、禁用；
- 条码测试状态：空闲、测试中、通过、失败、取消。

同时，一个工位可能安装多个治具测试单元，状态必须按设备工位和治具单元独立控制。

## 决策

### 1. 工位状态

- 工位状态只由**工位级心跳**和**工位启用状态**决定，优先级为：`禁用 > 离线 > 在线`。
- `POST /api/device/heartbeat` 接收 `device_id` 和 `stationunit`；无 `stationunit` 的旧请求按设备兼容处理，刷新该设备全部现有工位。
- `device_heartbeats` 以 `(device_id, station_no)` 为主键，记录服务端最后心跳时间；旧设备级心跳迁移时复制到该设备全部现有工位。
- 新增 `device_station_states` 保存物理工位的全局启用/禁用状态；设备保存和初始化迁移时为 `1..station_count` 补齐工位行，新增工位默认启用，工位数缩小时删除越界行，读取时缺失记录仍按启用兜底；`devices.enabled=0` 时其所有工位均视为禁用。
- 卡片顶部显示工位状态并提供禁用/启用切换按钮；页面 API：
  - `GET /api/ui/stations/{device_id}/{station_no}/status` 返回 `在线/离线/禁用` 及心跳信息；
  - `PATCH /api/ui/stations/{device_id}/{station_no}/enabled` 切换工位启用状态。
- 设备心跳响应返回工位 `enabled`、`status`、心搏超时和最后心跳时间，设备据此判断是否被禁用；禁用工位不能调用 `test-start`。
- 工位禁用是物理工位级状态，不按工艺分别保存；`dashboard_devices.visible` 仍只负责当前工艺看板显示/隐藏。

### 2. 条码测试状态

- 新增 `station_test_states`，唯一键为 `(device_id, station_no, fixture_unit_no)`，保存条码、状态、开始时间、结束时间和取消原因。
- 条码状态只由以下两个按测试单元粒度的设备接口控制：
  - `POST /api/device/test-start`：`device_id / stationunit / fixtureunit / barcode`，状态变为“测试中”；
  - `POST /api/device/test-end`：同粒度，`result` 取值 `1=通过、0=失败、-1=取消`。结束字段和请求精简规则由 ADR-0026 更新。
- `/api/v1/test-results` 仍负责完整报告、明细、测试履历、工序流转、锁定、KPI 和统计，但**不修改看板工位状态和条码槽位状态**。
- `/api/workpiece/check-in` 保持只读，不自动调用测试开始。
- 卡片监控视图按工艺工位治具的 `unit_count` 生成 `1..N` 个槽位；每槽独立显示空闲/测试中/通过/失败/取消及测试时间，最多同时显示 4 行，超出内部滚动，不足时留空。

### 3. 阈值配置

- 新增全局单行 `dashboard_settings`：
  - `heartbeat_timeout_seconds`，默认 `90`；
  - `idle_threshold_seconds`，默认 `300`。
- 提供 `GET/PUT /api/ui/dashboard/settings`，页面“监控设置”弹窗可配置，修改后立即刷新看板。
- 心跳超时阈值用于判断工位在线/离线；空闲阈值用于把已完成的通过/失败/取消状态在一段时间后恢复为空闲；`测试中`不会因空闲阈值自动超时。

## 后果

- 工位状态和条码状态职责清晰，同一设备的不同工位和不同治具单元可以独立展示。
- 监控状态可在服务重启后从状态表恢复；设备端必须按测试单元调用开始/结束接口，漏调 `test-end` 时槽位会保持“测试中”。
- 测试报告仍是历史追溯、统计、CSV 和工序流转的权威数据源；仅凭报告不会再改变监控卡片。
- 工位禁用会阻止新的测试开始，但不自动取消正在进行的测试；取消由 `test-end(result=-1)` 明确结束。
