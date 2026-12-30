# 进站校验拆分与进站程序字段

- 状态：已接受
- 日期：2026-12-30

## 背景

`POST /api/workpiece/check-in` 原先只有 `checkin.flow_route` 与 `checkin.fixture_usage_limit` 两个可配置校验模块。其中 `checkin.flow_route` 将产品工艺路线、设备工位、治具测试单元、载具和联锁全部放在一次总开关内，任一局部规则需要调整时只能整组关闭，无法按全局、工艺或工序精确控制，也不便于独立测试失败边界。

同时，进站请求没有上报程序字段，无法在进站阶段按显式程序校验主数据、启用状态或当前工序的组件程序绑定；上传侧的 `program.report.*` 又不能替代进站校验，因为两条接口的协议字段和职责不同。

## 决策

采用显式代码校验单元与功能模块注册表结合的方式，沿用 ADR 0037 的 global/process/step 覆盖、依赖强制关闭和审计机制。删除 `checkin.flow_route` 总开关，不设置任何进站校验总开关；接口始终存在，固定顺序执行以下 9 个 `checkin.*` 校验模块：

1. `checkin.product_route`：产品存在、可用工艺、当前工序、工艺路线与工序配置；
2. `checkin.device_station`：设备注册/启用/型号、工位范围/状态及工位治具分配；
3. `checkin.fixture`：治具要求、注册、型号、启用及治具测试单元范围/状态；
4. `checkin.tray`：载具注册、型号及与在制绑定载具一致性；
5. `checkin.interlock`：锁定、FAIL、前道放行；
6. `checkin.fixture_usage_limit`：治具测试单元使用次数上限；
7. `checkin.program.registered`：进站上报程序、版本、计划存在且从属一致；
8. `checkin.program.enabled`：进站上报程序/版本启用且未删除、计划未删除；
9. `checkin.program.binding_match`：进站上报程序标识与当前工艺、工序、设备型号、组件程序绑定一致。

除 `checkin.fixture_usage_limit` 继续依赖 `fixture_usage.track` 外，前五项基础校验声明依赖 `flow`；`checkin.program.registered` 与 `enabled` 依赖 `program_manage`，`binding_match` 依赖 `program_manage`、`flow`。请求格式（`stationunit` 与 `fixtureunit`）仍不可关闭，且必须先于业务模块。

模块按上述固定顺序执行，仅执行解析后生效的模块，遇第一个失败立即返回，不再继续后续校验。关闭模块表示跳过其全部规则，不反转语义；全部业务模块关闭时，格式校验通过即成功，但成功响应仍返回 `_discover_context` 得到的 `processcode`/`stepon`（不可得时为空串）。

进站请求新增可选的 `programcode`、`programversion`、`programplanname` 字符串字段；缺省、`null` 或空串统一按 `/` 处理。程序校验独立于上传侧 `program.report.*`，不复用报告落库语义，也不新增 `manifest_hash`。`programcode` 为 `/` 时注册与启用模块跳过，绑定匹配模块仍按“无程序标识无法匹配绑定”失败。

旧数据库中的 `checkin.flow_route` 覆盖行在启动迁移时按相同 `scope_type`/`scope_id` 复制到五个基础校验模块，沿用原 `enabled`、`updated_at`、`updated_by`；目标模块同作用域已有配置时不覆盖。旧行保留但不再被注册表解析，迁移重复执行保持幂等。

## 理由

- 将一票全包的流程路由开关拆为可组合模块，使产线可以只关闭明确的局部规则，并按工艺或工序继承配置。
- FAIL-fast 固定顺序让多个同时命中的错误具有稳定、可测试的返回优先级，且处理器均为显式代码，不引入脚本规则引擎。
- 程序主数据、启用状态和组件程序绑定属于不同严格级别，分别默认关闭或开启可兼容既有设备请求，同时支持按场景收紧。
- 迁移旧总开关覆盖可保持已有配置意图，且保留原表行便于追溯，无需破坏性删除历史数据。

## 后果

- `checkin.flow_route` 从代码注册表和进站处理器中删除；旧配置行只在迁移时作为来源存在。
- 进站接口请求体增加三个可选程序字段，成功响应始终携带已发现上下文；现有调用方无需新增字段即可保持默认行为。
- 进站校验新增模块必须补齐独立处理器、固定执行顺序、依赖声明、测试与设备协议说明；不可关闭的格式底线仍由应用层先行处理。
- 上传侧 `program.report.*` 与进站侧 `checkin.program.*` 是两套独立模块，修改任一侧的协议或默认值不得隐式影响另一侧。
