# ADR-0033 工艺 → 工序 → 设备型号 → 组件程序绑定

## 状态

Accepted

## 背景

原工艺模型把组件直接写在 `processes.component_no`，工序资源又以 `process_step_resources` 宽表保存程序号、程序版本、程序方案名 JSON 文本以及 `station_fixtures_json`、`tray_models_json`。该结构无法表达“同一组件可通过多个工艺生产”“同一工序兼容多个设备型号”“同一组件在不同工序或不同设备型号绑定不同程序计划”，也无法通过外键保证程序计划引用完整性。

ADR-0031 已引入程序计划主数据，但仍将程序计划与组件的对应关系留给 `processes.component_no` 和 `process_step_resources.program_plan_name` 文本字段，并明确该部分留待后续收敛。本次工艺资源重构解决这一边界问题。

## 决策

1. **工艺不再直接绑定组件**
   - `processes.component_no` 列保留用于兼容旧库，但废弃：API 不读写，UI 不展示，业务判断不使用，也不自动回填或迁移旧值。
   - 组件是否可用某工艺，完全由该工艺各工序下的有效组件程序绑定反推。

2. **拆表表达四层关系**
   - `process_routes` 保留工序路线节点，并新增 `remark` 保存工序备注；旧宽表备注不再使用。
   - 新增 `process_step_device_models`：`id`、`route_step_id`、`device_model`、`deleted`；`UNIQUE(route_step_id, device_model)`，外键指向 `process_routes.id`。同一工序可以有多个设备型号配置。
   - 新增 `process_step_station_fixtures`：`id`、`step_device_model_id`、`station_no`、`fixture_model`、`deleted`；`UNIQUE(step_device_model_id, station_no)`，外键指向 `process_step_device_models.id`。`station_no` 保持 0 基并校验设备型号最大工位数；空 `fixture_model` 表示不使用治具。
   - 新增 `process_step_program_bindings`：`id`、`step_device_model_id`、`component_id`、`program_plan_id`、`deleted`；`UNIQUE(step_device_model_id, component_id)`，外键分别指向 `process_step_device_models.id`、`components.id`、`program_plans.id`。同一工序设备型号下，一个组件最多绑定一个程序计划；不同工序或设备型号可绑定不同计划。
   - 新增 `process_step_tray_models`：`id`、`route_step_id`、`tray_model`、`deleted`；`UNIQUE(route_step_id, tray_model)`，外键指向 `process_routes.id`，用于替换旧 `tray_models_json`。

3. **程序计划引用与删除边界**
   - `process_step_program_bindings` 只保存代理键 `component_id`、`program_plan_id`，不保存组件号、程序号、版本、计划名或程序号快照；展示名称通过关联查询取得。
   - 绑定必须指向未删除且有效的组件与程序计划，程序计划所属程序和版本也必须有效。
   - 程序计划不固定归属组件，不校验跨组件复用，也不要求一个计划只能被一个组件使用。
   - 程序计划存在有效组件程序绑定时禁止软删除，返回包含引用工艺、工序、设备型号和组件的明确错误；解除引用后才允许软删除。包含被引用程序计划的程序版本也禁止删除。

4. **组件可用工艺规则**
   - 组件必须在工艺的每个有效工序下至少有一条有效组件程序绑定（该工序下至少一个设备型号配置绑定该组件即可，不要求每个设备型号都绑定），该工艺才对该组件可用。
   - 允许保存未完成配置；但工作台工艺列表、手动入站、设备进站、测试结果上传等运行时入口不得把未满足全部工序绑定的组件视为可用工艺。
   - 工位操作台按组件可用的启用工艺选择；设备进站优先使用在制产品记录的工艺，并校验其仍满足绑定规则。

5. **旧资源表与旧列废弃**
   - `process_step_resources` 与 `processes.component_no` 保留在数据库中，但不自动迁移、不回填旧数据，新代码不读取或写入旧表/旧列参与业务判断。
   - 新表由 `create_all` 和启动迁移自动补建；旧库的 `process_routes` 自动补 `remark` 列。
   - 看板、进站和上传不再解析 `station_fixtures_json`、`tray_models_json`、`program_plan_name` 等旧宽表字段。

6. **不引入工艺设备允许/禁用清单**
   - 设备是否启用继续由设备主数据总开关、工位禁用、看板显示等现有手动机制控制，不新增 `process_devices` 或类似工艺级设备允许/禁用配置。

7. **接口与页面同步**
   - `/api/ui/master` 返回 `process_step_device_models`、`process_step_station_fixtures`、`process_step_program_bindings`、`process_step_tray_models` 列表，不再返回 `process_step_resources`，工艺行不再返回 `component_no`。
   - 页面按工序维护允许载具型号、设备型号、工位治具配置和组件程序绑定；程序绑定先选程序/版本再选有效程序计划，并展示每个组件在各工序的绑定完整性与可用性。
   - 看板按工序设备型号层和工位治具表匹配设备工位，不再依赖旧 JSON 配置。

## 后果

- 工艺模型能够表达多工艺、多设备型号和跨工序/型号差异绑定；组件可用性由关系完整推导，避免双写组件号造成不一致。
- 新外键和唯一约束保证引用有效；软删除记录继续占用唯一键，保存逻辑通过恢复原记录实现重建。
- 旧库可直接启动，新表自动创建且不搬迁旧配置；旧工艺需要按新模型重新配置后才会被视为组件可用。
- 程序计划删除前必须解除所有有效绑定；程序计划名称展示依赖联表查询，改名会实时反映在绑定列表。
- 编号 `0032` 预留给尚未合并的程序上传 `.7z`/manifest 改造，本 ADR 与上传协议改造互不替代。
