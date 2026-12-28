# ADR-0020 设备多工位、工位治具配置与工位级看板

## 状态

Accepted

> 命名更新：`needle_beds` / `needle_bed_*` 已由 ADR-0022 更名为 `fixtures` / `fixture_*`；其余决策继续有效。

## 背景

> 编号说明：工位号 `1..N` 的取值约定已由 [ADR-0028](./0028-zero-based-resource-ordinals.md) 调整为数据库/接口/协议 0 基（`0..N-1`）、界面文本 1 基显示。

同一台测试设备可能同时安装多个工位和多个治具。原工序资源只按设备型号、针床型号和载具型号保存平铺列表，无法表达“哪个设备型号的哪个工位使用哪种治具”，也无法区分同一台设备不同工位的看板状态、测试上报、失败明细和统计指标。旧术语“针床”还与现场统一使用的“治具”不一致。

## 决策

- `devices.station_count` 表示设备工位数，默认 `1`、至少 `1`，工位号固定为 `1..N`，不另建工位表。
- `process_step_resources` 每个工序保存 `station_fixtures_json`，每项为 `{device_model, station_no, needle_bed_model}`；同一工序内同一设备型号的同一工位只能配置一种治具型号，治具型号可为空表示不使用治具。
- 工序资源保存时校验设备型号已注册且工位号不超过该型号设备的最大工位数；同型号存在多台设备时按最大工位数校验，运行时只匹配自身工位数覆盖该工位号的设备。
- 看板、监控设备管理、设备卡片、失败明细、设备状态和今日指标均以“工艺 + 设备 + 工位”为基本单元；`dashboard_devices` 增加 `station_no`，唯一约束改为 `(process_id, device_id, station_no)`，继续使用代理键外键和 code 快照。
- 设备端接口按工位传递参数：V1.4 测试报告上传使用 `stationunit`、`fixtureunit`；进站校验使用 `devicecode`、`stationunit`、`fixturecode`；测试开始使用 `device_id`、`stationunit`。
- 测试报告主表增加 `station_no`，原 `unit_no` 更名为 `fixture_unit_no`；查询、CSV 导出和测试履历均以这两个字段表达工位和治具单元。
- 页面和领域术语统一使用“治具”；数据库表 `needle_beds` 与协议字段 `fixturecode` 作为既有存储和兼容命名保留。
- V1.4 上传业务幂等键保持不加入 `stationunit`（幂等键组成由 [ADR-0036](./0036-test-record-idempotency-key.md) 更新）。
- 旧版工序资源的 `device_models_json` 迁移为该设备型号工位 `1` 的映射，治具型号留空；旧 `needle_bed_models_json` 不自动配对，需要按工位重新配置。

## 后果

- 工艺配置可以表达一台设备多工位以及每个工位的治具型号；同一工艺模板可复用到同型号的多台实物设备。
- 看板卡片、监控管理和统计数据从设备粒度细化到工位粒度，同一设备不同工位可以独立显示、隐藏、排序和统计。
- 设备端必须明确上报工位号，治具单元只有在治具型号已配置时才需要；不配置治具的工位要求 `fixturecode`、`fixtureunit` 上报 `/`。
- 旧数据迁移后治具映射为空，需在工艺与资源页面按设备工位补充，系统不会猜测旧型号列表与工位的对应关系。
