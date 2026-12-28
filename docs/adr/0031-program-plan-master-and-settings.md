# ADR-0031 程序计划主数据与程序页维护

## 状态

Accepted（工艺资源与程序计划引用部分已由 [ADR-0033](./0033-process-step-device-model-component-program-binding.md) 更新，程序计划改名由 [ADR-0034](./0034-program-plan-inline-rename.md) 更新，本文件保留历史决策背景）

## 背景

同一程序版本内可能包含多个程序计划，靠 `program_plan_name` 区分；每个程序计划对应一个组件号。此前 `program_plan_name` 只是 `process_step_resources` 上的自由文本字段，没有程序计划实体：无法知道某个程序版本包含哪些程序计划，也没有维护入口。

讨论中曾考虑把程序计划名称清单放在 `program_versions` 的 JSON 列里，也考虑过用独立表的 `program_id` + `program_version_id` 双外键；最终选择独立表、只挂程序版本外键，以获得版本级唯一约束、软删除和后续引用能力。

## 决策

- 新增 `program_plans` 表：`id` 主键、`program_version_id` 外键（`program_versions.id`，`ON DELETE RESTRICT`）、`program_plan_name`、`deleted`；`UNIQUE(program_version_id, program_plan_name)`。
- `program_plans` 只归属程序版本（不再冗余 `program_id`），也不保存组件号；程序计划与组件的对应关系仍由工艺（`processes.component_no`）与工序资源里的 `program_plan_name` 决定，本次不做跨组件校验。
- `process_step_resources` 本次不改动，继续保留 `program_code`、`program_version`、`program_plan_name` 文本字段；不新增 `program_plan_id`，也不对其程序方案名做存在性校验。
- 程序页在每个程序版本行提供 `程序计划设置（N）` 按钮，打开弹窗手工维护该版本的程序计划：列表、逐行删除、底部输入并新增；增删即时生效；不支持改名（改名 = 删除后重新添加）；无启停开关；只读角色不显示该操作。
- 程序计划名称新增时去首尾空格、非空、同版本内唯一（区分大小写）；不限制数量；删除为软删除，删除后允许重新添加同名并复用原记录。
- 已删除程序或程序版本下的程序计划不出现在主数据快照中；旧数据不做回填，不从旧 `process_step_resources.program_plan_name` 生成程序计划。
- 上传协议、`test_records` 程序字段、CSV/查询和 `processes.component_no` 类型修复留待后续决策，不在本 ADR 范围内。

## 后果

- 程序版本可以维护自己的程序计划清单；名称在同版本内唯一，由应用校验与数据库唯一约束双重保证。
- 旧库启动时由建表流程自动补建 `program_plans` 表，旧数据保持原样。
- 后续上传协议和 `test_records` 变更可以直接引用 `program_plans.id` 与 `program_plan_name`（另行记录）。
- 工序资源暂时仍以文本引用程序方案名，存在与程序计划清单脱节的可能，留待后续批次收敛。
