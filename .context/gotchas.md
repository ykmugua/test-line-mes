# 避雷点 / 踩坑记录

本文件只保留与当前代码、数据库和测试环境仍相关的踩坑。已废弃架构仅在本节末尾标注，不能据此实现新功能。

## 1. 环境、测试与数据库

- 优先使用 PowerShell 7 (`pwsh`)；当前机器实测 C:/Program Files/PowerShell/7/pwsh.exe 为 7.6.10。若该路径不可用才回退 Windows PowerShell 5.1。
- `/sync-save` 仅在用户主动要求时执行，不要因任务完成自动上传上下文。
- 全量 pytest 默认使用 `pytest-xdist` 6 个 worker（pyproject 的 addopts 已设置），直接运行 `.venv\Scripts\python.exe -m pytest`，不要改成 `-n auto`；排查并发问题时用 `-n 0`。
- 并行 worker 不能共享同一个 `--basetemp`；测试夹具必须按进程 PID 使用独立 `.pytest_tmp/run-<pid>`。Windows 下共享 SQLite 临时文件会导致 PermissionError。
- `uv run pytest` 在部分环境会遇到 uv cache 锁权限；优先使用项目虚拟环境 Python 运行 pytest。
- SQLite 使用 WAL；查看、复制或备份 `data/mes.db` 时必须同时处理 `mes.db-wal`、`mes.db-shm`，或先执行 `PRAGMA wal_checkpoint(TRUNCATE)`。不要只复制主文件，也不要随意删除 WAL。
- 当前只有一个运行库 `data/mes.db`。旧的 `TestReport.db`、`ProductFlow.db`、`db_<工序>.db`、按产品动态明细表和多数据库适配器均已移除，只能在旧库迁移背景中理解。
- `data/mes.db` 被 `.gitignore` 忽略；worktree 中可能是空文件，文档/测试事实源应使用 `engine.py` 与启动迁移后的完整库，不要把空 worktree 文件当成 Schema。

## 2. Schema 重建与迁移

- `create_all()` 只建缺失表/列，不会自动修改旧列类型、约束或列顺序；已有库变更需在 `schema_migration_repo.py` 中提供幂等启动迁移。
- SQLite 外键父表重建前，必须在事务开始前关闭 `PRAGMA foreign_keys` 并启用 `legacy_alter_table`；当前统一使用 `_sqlite_rebuild_session()`。重建后必须执行 `PRAGMA foreign_key_check`，否则会留下指向 `*_old` 的悬空外键。
- 重建被其他表外键引用的父表（如 `test_records`、`flow_product_route_logs`、`program_versions`）时，要同步检查直接子表的外键引用。旧库可能已有 `program_versions_old_order` 悬空引用，启动由 `repair_dangling_program_version_refs()` 修复。
- `ALTER TABLE ADD COLUMN` 新列总在末尾，不能保证正式列顺序；需要列重排时使用重建表，不要只 ADD。
- `test_records` 六程序字段迁移只做 `ALTER TABLE ADD COLUMN`（`ensure_test_record_program_fields`），并且 `ensure_test_record_station_fields` 改为只在列集合（而非列顺序）不一致时才重建，避免仅为新列触发高风险表重建。SQLite 对已有表补外键约束只能靠重建；旧库 `program_id`/`program_plan_id` 为普通 INTEGER 列。
- `test_records.result` / `is_final_report`、`test_record_details.test_result`、`flow_product_overview.last_test_result` 是 INTEGER `1/0`；迁移必须兼容旧的 `PASS/FAIL`、`true/false` 和已是 `1/0` 的值，无法识别的值不能静默兜底。
- 迁移函数必须幂等，读取旧库列时按实际是否存在分支处理；不要无条件引用旧表/旧列。

## 3. 程序版本、清单与程序计划

- 程序上传只接受 `.7z`，不接收客户端 `manifest_hash`，不做旧 ZIP/JSON 上传兼容。
- 程序清单算法位于 `src/py_server/domain/program_manifest.py`，必须保持单文件、标准库，不导入业务常量或 py7zr。算法只忽略压缩包根目录的 `manifest-sha256.json`，嵌套同名文件必须保留；路径统一为 `/`，按 Python 默认 `sorted()` 排序，文件摘要和最终 `manifestHash` 均大写。
- `.7z` 校验必须先用 `SevenZipFile.list()` 拒绝 `..`、绝对路径、盘符、符号链接和特殊成员，再调用 `extractall(enable_symlink=False)`；解压后还要复查真实路径、链接、文件数和大小限制，并用上下文管理器确保临时目录清理。
- 程序压缩包保存和数据库版本 upsert 必须可回滚：新包写入临时文件，版本失败时恢复旧包，成功后清理 `.tmp`/`.bak`；同版本重复上传保持 `program_versions.id` 不变。
- `program_versions.program_id` 是 `programs.id` 的整数外键，不是业务号字符串；脚本和旧文档中的旧 `program_id` / `program_code` 语义不可混用。
- `program_versions.manifest_json` 只供设备 `GET /api/program` 的 `manifest` 和独立清单接口使用；`/api/ui/master` 的版本列表只通过 `json_extract` 返回 `file_count`，不能把完整 manifest 泄漏到总快照。
- 旧版本没有 `manifest_json` 时返回 `manifest: null`，迁移不回填旧的值；`manifest_hash` 是内容指纹，`sha256` 是压缩包下载完整性校验值。
- `program_plans` 的唯一约束覆盖软删除行；同名重新添加必须恢复原行，不能直接 INSERT。计划只挂程序版本，不冗余程序 ID 或组件 ID。
- 程序计划原地改名必须保留 `program_plans.id`，且检查同版本内任何同名记录（包括软删除占位）并拒绝；不要通过恢复旧占位或删除重建绕过唯一约束，否则会破坏组件程序绑定。
- 计划存在有效组件绑定、或版本包含被引用计划时禁止删除；改名允许作用于已引用计划（绑定使用 `program_plan_id`，名称由联表实时展示），先解除绑定再删除，错误中保留引用工艺/工序/设备型号/组件。
- 程序版本表仍保留 API 的 `file_count` 字段，但 UI 不显示文件数列；该字段只用于判断旧版本是否禁用“SHA清单”按钮，不能因为隐藏列把版本清单接口逻辑一起删掉。

## 4. 工艺资源四层模型

- 当前模型是 `processes -> process_routes(remark) -> process_step_device_models -> process_step_station_fixtures / process_step_program_bindings`，另有 `process_step_tray_models`。
- `processes.component_no` 只为兼容旧库保留，当前 API、UI、仓储、迁移之外不得读写；旧 `process_step_resources` 已物理删除，不能当作回退数据源。
- 新关系表的唯一约束覆盖软删除行：保存整表/工序配置时必须先按自然键查找包含 `deleted=1` 的行并恢复原记录，直接 INSERT 会撞唯一约束。删除路线、设备型号或计划时要同步处理下层软删除和引用边界。
- 组件/工艺改名要保持代理键绑定：保存时保留既有 `id`；工艺改名同步 `process_routes.process_code`，组件改名迁移 `process_step_program_bindings.component_id`，不能先删后建。
- 组件可用某工艺必须同时满足：组件/工艺启用，工艺至少一条有效路线，每个有效工序下至少一条有效组件程序绑定，计划所属程序/版本启用且未删除。模型配置存在但缺少工位治具时仍可算可用工艺，运行到具体设备工位时再由进站/上传校验拦截设备型号与工位治具。
- `available_component_codes` 是即时派生字段，不落库；工作台、手动入站和设备进站依赖该反推。测试报告上传沿用在制工艺/当前工序并校验路线与当前工位治具，不额外执行整套可用性判断。
- `process_step_device_models.device_model` 必须存在于设备主数据；工位号 0 基且必须小于使用该型号设备的最大 `station_count`。

## 5. 看板匹配、启停与状态边界

- 看板实时目录只匹配启用且未删除的设备实例，再通过四层配置匹配设备型号和工位治具；没有工位治具行的型号不会形成可展示工位。`dashboard_devices` 可保留休眠行，`active` 必须每次按当前关系重新计算。
- `dashboard_devices` 采用代理键外键 `process_id/device_id` 和 code 快照；对外 API 继续用 `process_code/device_code`。唯一键为 `(process_id, device_id, station_no)`，不能退回工艺+设备粒度。
- `visible=false` 只隐藏当前工艺下的卡片，不影响 `active`、心跳、进站、测试上报、统计或全局工艺匹配。
- 设备主数据 `enabled=0`、物理工位 `device_station_states.enabled=0`、治具 `enabled=0`、治具测试单元 `enabled=0` 和达到使用上限是独立边界：对设备请求的拒绝只发生在 `/api/workpiece/check-in`，`test-start`、`test-end`、`/api/v1/test-results` 不因它们拒绝；设备停用还会使设备退出看板实时目录，工位禁用仍保留卡片并在顶部显示“禁用”，但都不覆盖子项原始状态和 `visible` 偏好。
- 工位状态只有在线/离线/禁用，优先级为禁用 > 离线 > 在线；条码槽位状态只有空闲/测试中/通过/失败/取消。不要把测试报告 PASS/FAIL 回写成工位状态。
- `dashboard_device_heartbeats` 是 `(device_id, station_no)` 复合主键；旧设备级心跳迁移时要展开到设备全部工位。无 `stationunit` 的兼容心跳会刷新全部工位。
- `device_station_states` 和 `fixture_testunit_states` 都按数量字段全量补齐 0..N-1；数量缩小时删除越界行，重新增加时新行默认启用、使用次数 0、上限为空。读取缺失状态时仍按启用兜底，不能退回稀疏存储。
- `dashboard_settings` 是固定 `id=1` 的单行配置；离线阈值影响工位在线状态，空闲阈值只影响已经结束的 pass/fail/cancel 槽位，testing 不会自动超时。

## 6. 测试生命周期、进站与使用次数

- `station_test_states` 由 `test-start` / `test-end` 驱动，`stationunit`、`fixtureunit` 均为 0 基；同一 `(device_id, station_no, fixture_unit_no)` 同一时刻只有一条状态，`test-start` 可开启新一轮，`test-end` 重复相同结果幂等、不同结果冲突。
- `test-end` 请求严格只收 `device_id / stationunit / fixtureunit / barcode / result`，额外字段返回 422；结束时间固定取服务端业务时间，客户端不能覆盖，`reason` 列保留但固定写空串。
- `/api/v1/test-results` 不修改看板工位/条码状态；`fixture_usage.track` 开启时成功写入新报告后按 `fixture_id + fixture_unit_no` 给 `fixture_testunit_states.usage_count` 加 1，PASS/FAIL 都计、重复幂等上传不计，达到上限不阻止报告上传；该计量独立于 `flow`。
- `usage_limit_reached` 是 `max_usage_count IS NOT NULL AND usage_count >= max_usage_count` 的派生值，不能回写 `enabled`；人工重置只清零次数，保留启停和上限。
- `GET /api/fixture/code` 按去首尾空格的 `fixture_number` 精确查询未删除治具；不设唯一约束，命中多条返回 409，已禁用仍返回但不拦截。

## 7. 编号、接口与 CSV

- `station_no`、`fixture_unit_no`、`tray_slot` 在数据库、后端内部、API 和设备协议中统一 0 基；UI 文本和 CSV 单字段占位符显示 +1。不要在代码里用 `or 1`、`|| 1` 或 `if (!stationNo)` 把合法 0 改成 1；数量字段才用 `max(1, ... or 1)`。
- 原有 `station_fixtures_json` 迁移必须沿用旧库兼容逻辑；新功能不得解析 JSON 或在新表中复制宽表字段。
- 设备端 JSON 响应必须用 `DeviceEnvelope` 统一信封；路由注解同时出现 dict/JSONResponse 时要显式声明 `response_model`，否则 FastAPI 可能在导入时响应模型失败。
- `/api/program` 默认（`program.download.resolve_by_binding` 关闭）仍是旧行为：`device_id` 必填回显，`product` 仅按 `programs.program_name` 过滤；模块开启后才按显式程序标识/组件程序绑定/barcode 当前流程/唯一绑定解析。`/api/program/status` 与联锁程序可信兼容项恒为可信，不能重新假设存在设备-产品绑定表。
- 报告 CSV 模板目录为 `data/db_to_csv_template/`；`docs/report-csv/示例模板.csv` 是仓库参考，两个文件字段必须一致。模板使用当前 `test_records` / `test_record_details` 字段，序号字段按 1 基显示；明细行只要引用任一明细字段就按每条明细展开，空模板保留空行，输出统一为逗号分隔。
- CSV 时间解析必须只接受含日期的字符串或含冒号的时间串，避免把普通数值误判为日期；时间差输出 `HH:MM:SS[.mmm]`，超过 24 小时保留总小时位。
- 数据表组件/接口代码中不要把模板空占位符误当作合法业务键；该系统的缺失值常量是 `/`，正常空字符串与 `/` 在模板层都按空值处理。

## 8. 前端与验收经验

- 工艺与资源页面中，启用状态切换不能调用整个 `app.reload()`；应只更新当前数据/视图草稿和按钮 DOM，避免重置未保存编辑和弹窗状态。
- 工艺与资源行内含输入框、下拉框或按钮时，整行点击必须忽略 `input/select/textarea/button/a/label`，否则编辑或删除会误切换详情。
- 看板卡片主体固定高度下按治具 `unit_count` 生成槽位；不足 4 行留空，超过 4 行在卡片内滚动，切换监控/统计/失败详情/设备控制时高度保持一致。
- 工艺与资源简单资源列表的单元格是可编辑输入框，不能用 `tr.textContent` 判断新增设备/治具是否出现；应读输入框的 `value`。桌面当前设备创建表单 7 个控件、治具 8 个控件，断点为 1366px。
- 旧“总览”页 Topbar 今日 KPI 卡片已移除；独立统计页仍有区间 KPI 与 6 个详情钻取。设备卡片的今日统计和失败明细按选中工艺、设备工位、业务时区今日口径聚合。
- 当前设备/治具列表汇总状态是 `父级总开关 AND 任一子项启用`；全部子项关闭时点击启用要同时启用父级和全部子项，父级关闭但保留子项配置时只恢复父级，不能自动回写子项状态。

## 9. 历史废弃项（仅迁移背景）

- 旧 V1.3 自定义请求头、旧 `/api/test-result`、旧 40001 等业务码、旧按工序数据库和非统一响应格式均已废弃；当前以 V1.4 `POST /api/v1/test-results` 与统一业务信封为准。
- 旧 `processes.component_no` 直接绑定组件、`process_step_resources` 宽表（启动迁移物理删除）、`station_fixtures_json` / `tray_models_json` 运行时解析、设备-产品程序绑定和“程序不可信自动锁定工件”均已被当前四层工艺模型与兼容程序接口取代。
- 旧产品流转双库适配器、`ProductFlow.db` 和动态按产品明细表不再存在；当前所有事实统一落在 `data/mes.db`。

## 53. 2026-12-28 旧工序资源宽表物理删除
- `process_step_resources` 已从模型和新库建表流程中移除；`db.init_db()` 在早期调用 `drop_legacy_process_step_resources()` 对已有库执行 `DROP TABLE`。
- 旧表数据不迁移、不回填；需要历史查询必须在升级前手工备份 `data/mes.db`。当前库已确认表中不再存在。

## 2026-12-28 test_no 幂等键改造（ADR-0036）
- `test_no` 新格式为 `barcode|devicecode|testexecutetime`；不要再把 `testlongtime` 加进防重键，旧 ADR-0005 的四字段口径已废弃。
- 旧数据不回填：历史 `test_no` 保持旧格式，判重只看新格式键；同键重复上传响应语义不变（HTTP 200 + code="400"、message="测试报告重复"）。
- 本机沙箱内跑 pytest 会卡死：FastAPI TestClient 需要 asyncio socketpair（127.0.0.1），必须在沙箱外/授权后运行 pytest。

## 54. 2026-12-29 产品查询搜索语义
- `quick_search` 表达式中的中文 `工位`、`治具单元`、`仓位` 是 UI 1 基语义，匹配前需减 1；使用 raw 字段名 `station_no`、`fixture_unit_no`、`tray_slot` 时直接按数据库 0 基值比较，不能同时匹配两种含义。普通模糊搜索则同时匹配显示文本与数据库原值。
- `flow_store.list_overview()` 默认无条件是最近 50 条；内部需要全量流转快照的调用（如 `product_query_repo`、锁定工件聚合）必须显式传 `default_limit=None`，否则会被默认 50 截断。
- 测试报告/流转筛选项必须调用全库去重接口，不能由前端当前 50 条结果生成；快速搜索 placeholder/hint 只能展示中文表头示例。


## 55. 2026-12-29 功能模块与解耦上传

- 功能模块只注册真实实现处理器：首批 15 个 key 在 `domain/feature_modules.py`；不要在 UI 暴露 `program_status`、`station_monitor`、`workbench`、`open_variables` 等尚未接入的开关。
- 依赖强制关闭必须递归求值，并按 `工序覆盖 > 工艺覆盖 > 全局覆盖 > 默认值` 取基值；依赖判断发生在基值之后，返回给页面的 `blocked_by` 是直接依赖，`effective_source` 为 `dependency`。
- `flow_store.get_overview_by_barcode()` 通过 `_overview_items()` 用最新流转事件的 `to_step` 覆盖快照 `current_step`；上传失败时不要把 `LOCK` 写进事件 `to_step`，否则后续按 overview 解析会得到非法工序。失败事件保留当前工序为 `to_step`，`next_step` 仍可保存 `LOCK`。
- `test_records.workpiece_id` 的 NOT NULL 约束不能靠 ALTER TABLE 取消；迁移必须在关闭外键的 rebuild session 中按 `test_records` 元数据重建并复制数据。新库直接可空，旧库迁移幂等。
- `program.download.enabled_only=false` 只放宽 `/api/program` 查询选择；`GET /programs/{filename}` 仍必须拒绝停用/删除版本，避免把停用版本文件直接交给设备。
- 流关闭上传报告仍要写 `test_records` 并保留 `test_record_details`；不要因为 `workpiece_id` 为空而跳过明细或让报告查询/CSV 依赖 `flow_workpieces`。
- `test_report` 能力不只门控上传，还覆盖报告索引/查询/明细/筛选项、看板统计接口/选项和报告 CSV；对应 UI 页签必须同步置灰，前后端都不能只检查上传。
- 历史补传判断必须逐个解析同条码已有 `test_execute_time` 后再比较 datetime，不能直接比较未补零字符串；历史补传仍写报告、明细、治具计量和统计，但跳过 `_apply_flow_actions`，且当前工序配置不可用时应走只读上下文兜底而不是拒绝报告事实。

- 前端 ES 模块缓存混用踩坑：浏览器单独缓存每个 JS 模块，部署后可能出现新页面 JS + 旧依赖模块的混合版本，导致按钮事件丢失、接口参数旧格式等诡异问题；已在 /ui/ 静态资源与页面 HTML 统一加 Cache-Control: no-cache 解决，后续新增页面路由也要用 ui_page_response。

## 56. 2026-12-30 统计接口分钟级区间上线后浏览器报 422
- 原生 UI 静态资源是 no-cache（每次请求读磁盘），但 8000 的 uvicorn 未开 `--reload`；改动 Python 路由/参数签名后必须执行 `scripts/stop.ps1` + `scripts/start.ps1` 重启才生效。否则浏览器已加载新前端（只传 `start`/`end`）、旧后端仍要求 `monthly_start_year`/`monthly_end_year`/`daily_start_date`/`daily_end_date`/`hourly_date` 必填，页面会显示“读取统计数据失败：[{"type":"missing",...}]”。
- 涉及前后端接口契约的改动，交付前必须重启测试环境服务并实测 `/api/ui/dashboard/statistics?start=...&end=...` 返回 200 后再交付。

## 57. 2026-12-30 设备端入站实现踩坑

- `application/station_workbench.manual_inbound` 写流转日志时实际读取 `row["last_report_device"]` 作为设备编号来源，`row["device"]` 不会被使用；设备端入站必须在行字典里填 `last_report_device=devicecode`。
- `trays.capacity` 有数据库 CHECK 约束 `capacity IS NULL OR capacity > 0`，测试无效载荷数量时应把 capacity 置为 NULL，不能置 0；服务层会把 NULL 归一为 0 并返回 400。
- 测试使用 `seed.seed(reset=True, with_demo=False)` 时仍会通过 `seed_test_reports()` 写入 10 条演示流转数据；零写入/零新增断言应比较操作前后计数或按目标 barcode/workpiece_id 过滤，不能直接断言 flow 表计数为 0。

## 58. 2026-12-30 进站校验拆分与程序停用顺序
- 组件可用工艺由有效组件程序绑定反推，且绑定查询要求程序/版本启用；因此停用已绑定程序或版本后，`checkin.product_route` 会先因“工艺不可用或未启用”失败，未必执行到 `checkin.program.enabled`。验证进站程序启用模块时需单独关闭 `checkin.product_route`，不能依赖正常可用工艺上下文。
- 进站五个基础模块不能把上游缺失一概当作本组失败：`device_station` 只在工序配置存在时检查工位治具分配，否则关闭 `product_route` 后会因无上下文误报设备工位失败；`fixture`/`tray` 同样仅在对应分配或工序配置可取得时执行其局部规则。
- 旧 `checkin.flow_route` 覆盖行必须保留并按相同作用域复制到五个基础 key；迁移必须逐 key `NOT EXISTS` 判断，目标配置已存在时不得覆盖，重复调用返回新增数 0。

## 59. 2026-12-31 统计页联调注意
- E: 主仓库当前 uvicorn 进程不自动重载后端 Python；新增或修改统计后端字段/路由后，需要执行 `scripts/stop.ps1` + `scripts/start.ps1` 重启 8000，否则旧进程会返回缺少新字段的响应（例如多维分析字段或 failure_reason_by_*）。前端静态文件刷新即可加载。
- Windows EF 仓库 `core.autocrlf=true` 时，后端读取静态 JS 文本为 CRLF；测试中对多行 JS 源码做精确断言前需先 `.replace("\r\n", "\n")`，否则在子工作树（LF）通过但主仓库（CRLF）失败。
