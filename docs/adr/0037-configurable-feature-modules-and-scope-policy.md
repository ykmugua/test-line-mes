# 可配置功能模块与作用域策略

- 状态：已接受
- 日期：2026-12-29

## 背景

业务校验与联动动作原先直接写死在调用路径中，无法按产线/工艺/工序启用或关闭；同时测试报告、工件流转、程序管理与程序下载之间存在硬编码耦合，导致关闭某一业务能力时需要改代码或留下部分写入风险。系统需要一个可审计、可即时生效、但不引入脚本化规则引擎的功能模块配置边界。

## 决策

采用“代码注册表 + 数据库覆盖 + 审计日志”的功能模块模型，并把模块分为三层：

- **能力模块 Capability**：全局总开关，控制一类业务能力（`test_report`、`flow`、`program_manage`、`program_download`）；只有 `global` 作用域。 其中 `test_report` 覆盖测试报告上传与落库、报告/测试履历查询、看板统计以及报告 CSV 导出；关闭时相关页签/入口隐藏或置灰，设备上传与报告/统计/CSV 后端接口均返回明确失败，不能只在页面隐藏。
- **校验模块 Validation**：只读判定，命中即拦截；支持 `global`、`process`、`step` 三种作用域。
- **动作模块 Action**：核心业务事实写入成功后执行的可选联动；支持 `global`、`process`、`step` 三种作用域。

模块定义（key、名称、类别、父模块/依赖、默认值、支持作用域、说明）在代码中注册；每个模块的实际处理器仍是显式代码，不保存或执行脚本规则。

生效优先级固定为：`step 覆盖 > process 覆盖 > global 覆盖 > code 默认值`。模块可声明依赖；父能力或依赖模块生效值为关闭时，依赖它的子模块生效值强制为关闭。读取在每次请求时实时解析，配置修改在同一数据库事务中更新配置表与审计表，下一次请求立即生效，不需要重启。

配置表保存 `module_key / scope_type / scope_id / enabled / updated_at / updated_by`，通过唯一约束防止同一模块同一作用域重复覆盖；审计表记录旧值、新值、操作人、时间和作用域。数据库不保存模块定义，也不在前端暴露没有真实处理器的开关。

能力关闭时：

- 设备端 API 返回明确的业务失败信封（`success=false`、清晰 `code/message`），不得产生部分写入；
- UI 入口隐藏或置灰，但后端仍要校验，页面隐藏不是权限边界；
- 依赖子模块自动视为关闭。

不可关闭的核心底线包括：请求/协议字段格式与必填项、`1/0` 与 `/` 组合规则、测试报告幂等防重、`test_records` / `test_record_details` 事实落库、程序管理开启时的 `.7z` 校验和 `manifestHash` 计算、模块配置审计。业务校验和联动动作关闭表示跳过该规则/动作，不反转语义。

首批注册的模块范围固定为：`test_report`、`flow`、`program_manage`、`program_download`、`checkin.flow_route`、`checkin.fixture_usage_limit`、`fixture_usage.track`、`program.report.registered`、`program.report.enabled`、`program.report.binding_match`、`program.download.resolve_by_binding`、`program.download.enabled_only`、`upload.fail_lock`、`upload.fail_offline`、`upload.pass_advance_step`。其他能力/校验/动作只在各设计目录中列为后续接入点，不在首批 UI 暴露空开关。

测试报告与工件流转解耦：在 `test_report` 开启的前提下，`flow` 关闭时报告仍可上传并写入 `test_records` / `test_record_details`，`test_records.workpiece_id` 存 `NULL`，不创建/更新任何 `flow_*` 表，也不要求流程路线配置；报告查询、看板统计和 CSV 仍可用。`flow` 开启时，工件状态、流转事件、流转快照和当前在制属于核心账本，始终写入；失败锁定、失败标记离线、PASS 推进工序/终站完成才由动作模块控制。治具测试单元使用次数计量只依赖 `test_report`，不依赖 `flow`。同一条码的历史补传（本次 `testexecutetime` 解析后早于已有最新 `test_execute_time`）仍写入报告和明细、累计治具使用次数并计入统计，但跳过流程联动，不覆盖当前 `workpiece_status` / `is_locked` / `flow_product_overview` / 流转事件 / 当前在制；仅当本次时间不早于已有最新时间时才执行流程联动。

程序获取采用两个独立规则模块：`program.download.resolve_by_binding` 默认关闭以保持旧 `device_id + product` 行为；开启后按“显式程序标识 → 设备型号 + 组件 + 工艺/工序绑定 → barcode 当前流程（需 flow）→ 设备型号/组件唯一绑定”解析，无匹配或多匹配明确失败，不静默选择最新版本。`program.download.enabled_only` 默认开启，控制程序查询只返回未删除且启用的程序/版本；程序文件下载接口仍必须校验文件属于未删除且启用的程序版本。

配置写接口采用最小服务端管理员会话：登录接口签发服务端会话 token，前端同源 API 客户端通过 `Authorization: Bearer` 携带；写接口校验 token 对应的有效账号存在且角色为管理员。其他既有接口不在本决策范围内整体改造。

## 理由

- 由显式代码处理器承担业务规则，避免配置变成无边界的脚本引擎，便于测试和审计。
- 按全局/工艺/工序分层继承，能表达全局默认与局部产线差异，同时保留清晰的继承来源。
- 以数据库事务和审计同时落盘，保证配置变更可追溯、下一次请求即生效。
- 测试报告、流转核心账本、治具计量和可选动作分层后，关闭流转不会阻塞报告统计，也避免“部分写入后失败”的设备重试语义。

## 后果

- 新增 `feature_module_settings`、`feature_module_audit_logs`、`user_sessions` 三张表；`test_records.workpiece_id` 改为可空，并提供幂等迁移保留旧数据。
- 设备报告上传、进站校验、程序下载/校验和 UI 导航都需通过统一模块解析入口读取生效值，不能各自硬编码开关。
- 新增模块必须同时补齐代码注册表、处理器、测试、文档和必要的 UI 说明；没有真实处理器的模块不得出现在可编辑目录中。
- 后续可继续把工位监控、工位操作台、开放性变量、进站其他校验、`program_status` 新校验与进站程序可信等按同一机制接入，但需单独设计处理器和兼容策略。
