# ADR-0019 看板监控配置的代理键外键与 code 快照

## 状态

Accepted

## 背景

ADR-0018 将 `dashboard_devices` 调整为按“工艺 + 设备”保存，但仍直接使用业务编号文本关联。项目统一采用 ADR-0004 的模型：外部接口使用业务编号，数据库内部使用 INTEGER 代理键关联，同时保存业务编号快照以便追溯。

直接以 `process_code`、`device_id` 文本作为监控配置关联键，不符合统一主数据引用规则，也无法在数据库层保证工艺和设备记录存在。

## 决策

- 重建 `dashboard_devices`，字段为：
  - `id`：自增主键
  - `process_id`：外键 `processes.id`
  - `process_code`：工艺号快照
  - `device_id`：外键 `devices.id`
  - `device_code`：设备号快照
  - `visible`、`sort_order`
  - `created_at`、`updated_at`
- 唯一约束使用 `(process_id, device_id)`。
- 两个外键均使用 `ON DELETE RESTRICT`；工艺和设备主数据继续使用软删除。
- 关系读写以代理键为准；`process_code` 和 `device_code` 在配置行首次创建时写入，之后不因主数据改名而更新。
- 外部 API 和前端继续使用业务编号：API 的 `process_code` 表示工艺号，`device_id` 表示设备业务编号；仓储层负责解析为内部代理键并转换回业务编号视图。
- 从上一版 `process_code + device_id` 工艺级配置迁移时，按业务编号匹配主数据，转换为代理键并保留 `visible`、顺序、时间及业务编号快照；匹配不到有效工艺或设备的孤立行丢弃。
- 更早的全局每设备隐藏状态仍不迁移。

## 后果

- 数据库层保证监控配置引用的工艺和设备真实存在，并阻止物理删除仍被引用的主数据。
- 主数据改名不影响既有配置关系；code 快照保留配置建立时的业务标识。
- 前端和外部接口不需要感知内部代理键，继续按业务编号读取和操作。
- 迁移会丢弃无法匹配当前工艺或设备的旧配置行，运行前应确认主数据完整。
