# 避雷点 / 踩坑记录

## 2. Gotcha：程序页面 session-state 结构变更需要迁移旧会话
处理方式：
- 使用 `program_data_version=2` 作为结构版本标记。
- 初始化时保留旧会话中的 programs/program_components，为 programs 补齐 step_no。
- 删除旧 program_mode 和 program_bindings，再写入新版结构。

## 5. Gotcha：停用工序必须保留历史展示解析
工序的 enabled 只应控制“新建配置时的下拉候选”，不能从历史解析中删除。程序运行列表中的所属工序使用全部 steps 解析，否则停用工序后旧程序会显示成“未配置工序”。只有上传程序等新建场景使用 enabled_steps。

## 8. Gotcha：产品流程保存使用整产品替换
product_routes 按 product_model 分组维护。保存时若逐行更新容易残留已删除节点，因此当前实现会先删除该产品的全部旧流程，再写入编辑器返回的新流程。

delete 确认弹窗也会同时清理 products、product_routes、product_step_devices 三处记录，避免孤立数据。

## 9. Gotcha：线体删除必须检查设备引用
线体是 devices.line_id 的外键式引用。删除线体前必须统计 devices 中同 line_id 的记录；存在引用时保留线体并提示引用数量，不能级联删除设备。

空 lines 与空 enabled steps 是两种独立阻塞条件：新增设备按钮需在二者都非空时启用。

## 10. Gotcha：线体筛选不等于线体级分配
当前 product_step_devices 不存 line_id。设备选择时虽按“线体+工序”过滤，但保存会删除该 product_model + step_no 的所有旧设备记录。

因此：
- 在 L1 保存后切到 L2 再保存，会覆盖 L1 的分配结果。
- 若未来业务要求跨线体独立配置，必须先升级 product_step_devices 并修改删除键。

## Gotcha：uv run 在此环境锁定失败
`uv run pytest` 报 `Could not acquire lock ... uv\cache\.lock 拒绝访问`；改用 `.venv\Scripts\python.exe -m pytest` 可正常运行（基线 100 passed）。

## 11. Gotcha：SQLAlchemy 2.1 的 on_conflict_do_update 参数变化
SQLAlchemy 2.1.8 中 `Insert.on_conflict_do_update()` 不再接受 `constraint=` 关键字；改用 `index_elements=["col1", "col2"]`，这样同时兼容 SQLite/PostgreSQL。

## 12. Gotcha：SQLAlchemy 2.x text() 与 ? 占位符、executemany
- 原生 SQL 字符串通过 `text()` 执行时必须用具名参数 `:p0`；老代码 `?` 占位符需要转换。
- `conn.execute(insert_stmt, list_of_dicts)` 是 executemany，访问 `inserted_primary_key` 会抛 `InvalidRequestError`；需要捕获异常或改用 `inserted_primary_key_rows`。
- `union_all(...).order_by(1)` 不被接受；用 `order_by(text('1'))`。
- `String` 在 SQLite 中映射为 VARCHAR，且 primary key 默认 NOT NULL；要逐字对齐旧 schema（TEXT / PK 可空）需用 `Text` + `primary_key=True, nullable=True` + `sqlite_autoincrement=True` + `server_default`。

## Gotcha：FastAPI 未标注类型的 body 参数被当成 query
`@router.post` 中若写 `def f(payload):` 而不标注 Pydantic 类型，FastAPI 会把 `payload` 当作 required query 参数，JSON body 被忽略并返回 422。必须写 `payload: BindingsIn` 等具体模型类。

## Gotcha：pytest 系统临时目录权限
本机 `C:\Users\WL\AppData\Local\Temp\pytest-of-WL` 偶发 `PermissionError [WinError 5]`；用 `--basetemp=<项目内目录>` 可绕过。

## Gotcha：SQLite CHECK 约束变更需重建表
给 variables.type 的 CHECK 增加 float 时，SQLite 不支持 ALTER 修改约束，需建新表→INSERT SELECT→DROP→RENAME（真实 data/mes.db 已迁移，6 行数据保留）。

### 2026-11-18：PowerShell 7 已可用（长期偏好更新）
- 用户长期偏好：**优先使用 PowerShell 7 (pwsh)** 执行 PowerShell 脚本/命令，仅当 pwsh 不可用时回退到 Windows PowerShell 5.1。
- 历史状态：之前 `where pwsh` 指向 WindowsApps 下 0 字节 stub（PS7 实际未装成），当时回退用 5.1。
- **当前状态（2026-11-18 验证）**：PowerShell 7.6.10 已真正安装，`where pwsh` → `C:\Program Files\PowerShell\7\pwsh.exe`，`pwsh -NoProfile -Command '$PSVersionTable.PSVersion.ToString()'` 输出 7.6.10。

### 2026-11-18：pwsh 版本更新（商店版 7.7.0 成为默认）
- 用户长期偏好：**优先使用 PowerShell 7 (`pwsh`)** 执行 PowerShell 脚本/命令，仅当 `pwsh` 不可用时回退到 Windows PowerShell 5.1。
- 2026-11-18 再次验证：直接执行 `pwsh` 时，实际进程是 **商店版 PS 7.7.0**：
  - 真实执行体：`C:\Program Files\WindowsApps\Microsoft.PowerShell_7.7.0.0_x64__8wekyb3d8bbwe\pwsh.exe`
  - `where.exe pwsh` 第一项是 WindowsApps 的别名入口 `C:\Users\WL\AppData\Local\Microsoft\WindowsApps\Microsoft.PowerShell_8wekyb3d8bbwe\pwsh.exe`（0 字节 stub，能正确转发）
  - `pwsh -NoProfile -Command '$PSVersionTable.PSVersion.ToString()'` → `7.7.0`
- 同时机器上还有传统 MSI 安装：`C:\Program Files\PowerShell\7\pwsh.exe` → **7.6.10**（这就是上一条记录里的版本，并非被卸载，只是不再是 `pwsh` 命令默认指向）。

- **关联**：[2026-11-18：PowerShell 7 已可用（长期偏好更新）]

### 2026-11-18：任务完成后自动 /sync-save
- 用户明确要求：**每次完成一个明确的开发/修改任务（代码改动并验证通过后），自动执行 `/sync-save`**（调用 sync_push），无需用户再说 /sync-save。
- 范围：只读操作（查看文件、查询状态等）不触发；必须是改了东西的任务。
- 已同步写入 AGENTS.md 的“长期偏好”段落。

### 2026-11-18：/sync-save 仅用户主动说时执行（更正上一条）
- 用户更正：**不要自动执行 `/sync-save`**。只有用户主动说出 /sync-save 时才调用 sync_push。
- 上一条“任务完成后自动 /sync-save”作废，AGENTS.md 已同步改回。

### 2026-11-18：V1.3 实现踩坑
- `repositories/base.py` 的 `Conn.execute()` 返回项目自定义 `Result`，只支持 `fetchone()/fetchall()`，**没有 `scalar_one()`**；count 查询用 `int(conn.execute(stmt).fetchone()[0])`（参考 binding_repo.binding_count）。
- 删除旧接口会让 15 个业务规则测试失败（它们依赖 `/api/test-result`）；用户选择保留旧接口（方案 B），不要物理删除。

### 2026-11-18：主子表插入时取自增 id
- `repositories.base.Conn.execute()` 返回的包装 Result 没有可靠的 `lastrowid`；SQLAlchemy 2.0 insert 经 Conn 包装后 `result.inserted_primary_key` 也拿不到。
- 解决：插入主表后用 `conn.lastrowid`（Conn 包装类字段），若为 None 则按唯一键（request_id）`select(id)` 查回。
- seed.py 在 py_server 包顶层，内部导入必须用 `from .repositories ...` / `from .engine ...`，不能用 `from ..`。

### 2026-11-18：产品查询展示“还是以前那种”的真实原因
- 现象：代码已改成 JSON 文本框 + details 列表，但页面还是旧表格。
- 根因1：seed 只写 test_reports 主子表，没写 workpieces 主表，导致新演示工件 SN202611180001~0010 不在查询结果列表里；用户实际选中的是旧工件 WP-xxxx，走“旧单条记录兼容表格”分支，看起来没变。
- 修复：seed_test_reports 同步写 workpieces（status/当前设备来自整单）；product_query_repo.list_workpieces 也补入“仅在 test_reports 中”的工件，避免真实上报后查不到。

### 2026-11-18：SQLite 表结构变更必须删库重建
- engine.py 改了 Table 列后，`seed --reset --demo` 只清数据，`create_all()` 不会 ALTER 已有表，旧库仍是旧列 → 报 `table test_reports has no column named componentcode`。
- 处理：先停掉占用 mes.db 的 API/UI 进程，删除 data/mes.db*（db/wal/shm），再跑 seed --reset --demo 重建表。

### 2026-11-18：动态表名安全与 SQLite 表结构变更
- 每产品一张明细表时，表名由 `sha256(barcode)[:16]` 派生（`d_` 前缀），避免条码含特殊字符/超长；不要直接用条码拼 SQL。
- 主库表结构变更后（如删除 test_report_details），必须停服删 mes.db* 再 seed --reset --demo；create_all 不会 ALTER 已有表。
- 独立详情库 changes 不影响主库：seed 重置时调 report_details_store.drop_all_tables()。

### 2026-11-18：SQLite 动态表名不能以数字开头
- 纯 16 位 hash 作表名时，如以数字开头（933786...），SQLite 报 `unrecognized token`。
- 解决：表名用 `SN_<safe条码>_<hash16>`，SQL 中为动态表名加双引号；router 校验 `SN_[0-9A-Za-z_]{1,40}_[0-9a-f]{16}` 防注入。
- SQLite `sqlite_sequence` 由 AUTOINCREMENT 自动创建；用户要求删除，则主键用 `INTEGER PRIMARY KEY`（仍有 rowid 自增）并在重置时 DROP sqlite_sequence。

### 2026-11-18 data 目录清理与动态明细列
- data/ 运行时只应保留两个数据库：mes.db + TestReport.db（各带 -shm/-wal），以及 programs/ 目录。之前表结构重建反复 rename 留下的 details_* / mes_* / TestReport_* 备份文件已清理（16 个）。
- 测试明细页面列不再写死：pd.DataFrame(details) 直接用数据库返回的列；丢弃原 id 列，在最前插入 "序号" 自增列。这样数据库 detail 表加/减字段时页面自动跟随。

### 2026-11-18：多库改造踩坑
- repos 自定义 Row 不是 SQLAlchemy Row，没有 `_mapping`；需用 dict(row) 访问列名。
- 批量替换 `with eg.get_details_engine().begin()` 时误把 drop_all_tables 改成 `_engine_for(engine)`，导致 NameError；drop_all_tables 必须固定用默认 details engine。
- seed 的 station 必须是 devices 表已注册设备，否则 report_route 回退 TestReport.db，不会生成 db_<工序>_<工序名>.db。

### 2026-11-18 产品查询两个交互问题
- 筛选条码后产品流转应自动聚焦该产品：/api/ui/product/flow-overview 增加 barcode 参数；_render_product_flow(wp_id) 接收当前选中条码过滤，单个匹配时自动选中第一行展示流转表。
- 选中 ProductFlow lock 但 mes.db 工件未锁时，页面原解锁判断只看 detail.locked 显示“未锁定”。已改为同时检查 product_flow_overview 的 board_status==lock。
- 解锁用例支持 flow_only：仅当 mes.db 未锁且显式传 target_step 时，跳过领域工件解锁，只写 ProductFlow；否则保持未锁不可重复解锁规则（通过验收测试）。

### 2026-11-18 参数改名要清理全部旧引用
- 将 list_workpieces 的 status 参数改名 device 时，函数体中仍有 status 过滤导致 NameError（500）。参数改名后用 `Select-String '\bstatus\b'` 全文检查并清理旧引用。

## 15. seed 重建分库数据（2026-11-19）
- `report_details_store.drop_all_tables()` 只清默认 details engine（TestReport.db），不会清 `db_<工序号>.db` 分库；seed --reset 重建演示数据时若只调它，分库的 report_index 旧行会残留（出现 id 1-10 旧空值 + 11-20 新数据）。已在 seed_test_reports() 中遍历 `config.data_dir().glob("db_*.db")` 逐个 DROP report_index/SN_表 修复。
- seed 的 report dict 加了 traycode 后，直接传给 report_repo.insert_report 会报 `CompileError: Unconsumed column names: traycode`（主表 test_reports 无该列）；需先用 dict comprehension 剔除 traycode 再写主表。

## 17. 用户协作偏好（2026-11-20）
- **特别大的改动前，先执行 `/sync-save` 并上传/提交 git 作为检查点**（用户怕改废了），再动手重构。
- **上传 git 前先整理文件夹**：删掉 `.pytest_tmp*` 等无用临时目录、检查 .gitignore 覆盖，别把无用文件上传。
- 已清理 45 个 `.pytest_tmpNN` 目录，`.gitignore` 从 `.pytest_tmp/` 改为 `.pytest_tmp*/`。

- 程序注册页当前运行程序列表删除历史版本时，不能只从当前激活版本元数据取 program_id；历史版本可能不是激活版本，必须从该程序名对应的全部程序记录收集 program_id，再按 (program_id, version) 删除 program_versions，避免历史版本删不掉。

- 工位操作台手动入站必须先校验载具是否已占用。演示数据会预先绑定 T02001~T02010；已占用载具不能直接追加新条码，需先在“托盘解绑”或 `/api/ui/workbench/tray-unbind` 解除绑定。
- 手动入站跨 mes.db 与 ProductFlow.db 两个 SQLite 库，不能依赖单事务原子性；服务层先完整校验产品工艺、载具型号、载荷数量、条码重复与占用，再用 application 用例写入。


- 工位操作台页面被 `tests/ui_apps/workbench_app.py` 直接包装测试时不会经过主入口，因此 `render()` 内必须调用 `common.init_session()`；否则 `common.operator()` 为空，解锁接口会因 operator 长度不足返回 422。




- SQLAlchemy `conn.execute(text(...)).fetchone()` 返回 Row；当 SELECT 多列时，不能直接用 `row["column"]` 读取，应使用 `row._mapping["column"]`。2026-11-21 自动解绑逻辑初始化时报 `tuple indices must be integers`，已修正。


- 工位操作台扫码焦点脚本不能在每次 rerun 默认聚焦托盘框，也不能在 3 秒内每 100ms 重复 focus。当前只在 `workbench_inbound_focus_key` 明确的扫码流程状态变化时执行，并且成功聚焦一次后立即 clearInterval；浏览器验证数量输入框可保持焦点 1.2 秒不被抢。

- 产品查询是测试结果/产品解锁视图，不能由托盘操作驱动。手动解绑与自动解绑只清 `product_overview.traycode`，不能写 ProductFlow 明细、不能覆盖 `last_report_device` / `last_report_note`；否则产品查询会错误出现“托盘解绑/托盘自动解绑”。历史数据可用 `POST /api/ui/product/repair-tray-report-fields` 修复，产品解锁记录保持不动。

## 21. Gotcha：本机 pytest-of-WL 临时目录可能权限拒绝
2026-11-23 在 Windows 直接运行 pytest 时，setup 阶段报 `PermissionError: [WinError 5] ... C:\Users\WL\AppData\Local\Temp\pytest-of-WL`。解决：运行 pytest 时传入项目内 `--basetemp`，例如 `--basetemp E:\personal\xqk\my-mini-mes-pyhton\.pytest_tmp_full`。这不是项目代码失败。

## 22. Gotcha：合并测试报告库时必须保留工序来源
原按工序分库的“工序”信息来自物理文件 db_<step>.db。合并到单库后必须新增/使用 report_index.step_no，否则 query_reports(step_no=...) 无法筛选，筛选框选工序 1 会返回所有工序或空结果。迁移历史数据时可按 station 回填（如 TEST-01→1、TEST-02→2、TEST-03→3），新上报由 upload_test_result_v1 和 seed 显式写入 step_no。

- 托盘解绑不能只清空 `traycode`：那会导致条码仍被重复入站校验拦截。当前正确语义是「结束当前流转 + 写解绑流转历史」，保留产品流转明细和测试数据。
- `master_data.json` 是 seed 文件，不是 UI 运行时数据；UI 修改写数据库，不会回写 JSON。测试使用 `MES_MASTER_SEED_FILE` 指向旧 fixture，避免生产种子数据影响测试。

- `x-device-sn` 是设备 SN，与 V1.3 请求体 `station` 一致；不要把请求头设置成 barcode。
- 托盘解绑/扫码解绑以 `mes.db.active_products` 判断当前占用；ProductFlow 历史写一条 `托盘解绑`，当前在制删除，测试报告不清。
- `station_summary` 缺失不能再把卡片置为禁用；统计数据必须来自 TestReport.db。

- 工位操作台同一载具再次扫描时必须重新开启输入批次：移除 `_handle_tray_change()` 中 `INBOUND_TRAY_KEY == actual_traycode` 的提前 return，避免上一批 `submitted=True` 把条码输入框继续锁定。扫描后重新读取 `active_products` 占用与空槽。


SQLite 同库事务组合不要在已开启写事务时再打开第二条连接：会报 `database is locked`。`product_flow_store` 和 `report_details_store` 的写函数现在支持传入同一个 `Conn`/底层连接，station workbench、unlock、V1.3 报告写入都复用同一事务。另：SQLite 不允许 DROP `sqlite_sequence`，重置自增应 `DELETE FROM sqlite_sequence`。

SQLite 结构重建注意：CREATE TABLE IF NOT EXISTS 不会修复已有表的旧列；列顺序/字段变化需显式 PRAGMA table_info 检测、DROP/CREATE 并回填。SQLite 不允许 DROP sqlite_sequence，使用 DELETE FROM sqlite_sequence。


- 统一库启用外键后，写入顺序必须遵守：products/processes/steps/stations/devices/trays 等主数据先于 flow_workpieces/test_records；测试报告主表写入前需确保工件档案存在。

- `grill-with-docs`：本次按用户确认的“不做旧兼容、全部按新版 Excel”落地，新增 ADR `docs/adr/0003-single-unified-database.md`；GLOSSARY 更新了载具占用、工件释放、载具缺失值定义。


- 程序删除报错根因：新版外键下 programs <- program_versions/process_step_resources，program_versions <- bindings/pull_logs/test_records；旧逻辑直接 DELETE programs 且版本接口按程序 id 删除，会触发 FOREIGN KEY constraint failed 或误删程序全部版本。

- 根目录残留 `progdebug_9v3agk3s` 已移动到 `.pytest_tmp/progdebug_9v3agk3s`；`.gitignore` 增加 `progdebug_*/` 与 `mesdebug_*/` 防止未来污染项目根目录。



- heartbeat 后仍显示离线的真正根因：无 station_summary 时 summary 为 None，状态计算拿不到 device_id，导致心跳查询用了空设备号。修复 `services.device_status`：始终把 device_id 注入 summary。重启后实测 heartbeat -> status 返回“空闲”，不再离线；test-start 后仍为“测试中”。

SQLite 表重建迁移时，若表被其他表外键引用，ALTER TABLE RENAME 后引用会指向旧表名；必须同时重建子表（如 test_record_details）并恢复外键，最后 PRAGMA foreign_key_check 校验。

上传测试报告失败根因：迁移 test_records 时 SQLite 把 flow_product_route_logs.test_record_id 外键改成 test_records_old，旧表删除后 insert 报 no such table: main.test_records_old。备份 data/backup_before_route_log_fk_fix_20261202_163753 后重建 flow_product_route_logs，外键恢复为 test_records(id)，保留3条历史，fkcheck=[]，重传成功。

工件解锁 500 根因：重建 flow_product_route_logs 后，flow_product_lock_logs.route_log_id 外键仍指向 flow_product_route_logs_old。备份 data/backup_before_lock_log_fk_fix_20261202_165453 后重建 flow_product_lock_logs，外键改回 flow_product_route_logs(id)，fkcheck=[]。实测 POST /api/ui/unlock 返回 200。

SQLite 表迁移经验补充：凡被其他表外键引用的父表重建（test_records、flow_product_route_logs），必须同步检查并重建所有直接子表外键（test_record_details、flow_product_route_logs、flow_product_lock_logs），否则运行时报 no such table: main.<old>。

Excel 文件写入注意事项：不要用 `openpyxl` 读取修改（当前工程 venv 未安装），直接操作 xlsx zip 时用 `with ZipFile` 读出 infos + contents 后再写，不能在写入循环里同时从同一个 ZipFile 对象 `read()`，否则 ZIP 被关闭/元数据被读空导致文件只剩 22 字节。

flow_product_route_logs 托盘字段已存在；问题是 append_route_log 未写入托盘上下文且 list_flow 读取了错误的 tray_code 列名（实际是 traycode）。历史回填只限当前仍在制且历史托盘三列全空的记录。

查询投影必须保留事实快照字段；工位和治具单元在 test_records 中分别为 station_no、fixture_unit_no，report_query_store 与 CSV 导出都必须投影这两个字段。

- 程序版本上传只接受 `.7z` 且不接收 `manifest_hash`；必须在写最终压缩包和版本记录前完成解压、安全校验与清单计算，失败时清理临时目录、压缩包与版本。
- 发布程序版本时，`program_versions.program_id` 写的是 `programs.program_id` 业务键，不是 `programs.id`；SQL 只能放在 repositories。

- 旧库迁移 `ensure_program_fields()` 会先把 `programs.program_id` 和 `program_versions.program_id` 重命名为 `program_code`，再补 `manifest_hash` / `manifest_json` 并按新顺序重建 `program_versions`；旧的 `manifest_json` 保持 `NULL`，不要回填或迁移旧 PowerShell 结果。

- `program_id` 改 `program_code` 后，程序页混用了旧 session/新数据，直接 `prog["program_code"]` 会 KeyError；所有业务编号读取应使用 `.get("program_code", "")`。


- `/api/ui/master` 总快照里的 `programs` 必须用 `list_program_masters()` 读程序主表；如果用 `list_programs()`（按 program_versions join），没有版本的新程序会被过滤，表现为新增程序后列表不刷新。
- UI 新增程序后仅 `master.reload_key("programs")` 依赖 `/api/ui/master/{key}`；当总快照仍读旧列表函数时，页面 rerun 后仍看不到新程序。

- `program_versions.program_id` 的值必须等于 `programs.program_code`，不是 `programs.id`。旧库可能残留 `program_id='1'` 这类旧主键值，导致按程序号筛历史版本为空。迁移逻辑会把不匹配 program_code 但能匹配 programs.id 的旧值改写为 program_code。

## 23. 2026-12-11 模块拆分别名与相对导入
- 大文件移入更深一层子包后，所有相对导入级别必须增加一层。例如 `ui.workbench_tray_list` 的 `from . import display` 移到 `ui.workbench.tray_list` 时必须改成 `from .. import display`。
- 架构测试会检查旧别名文件不存在、服务子模块存在，以及程序状态/共享选项位于 `program/state.py` 与 `registry/program_options.py`。

## 24. 2026-12-11 演示数据写入与外键修复
- `data/mes.db` 的 `test_records.program_version_id` 曾指向不存在的 `program_versions_old_order`，导致新测试报告插入时报 `no such table`。已在在线备份 `data/backup_before_demo_seed_20261211_161708/mes.db` 后，通过 `writable_schema` 将该外键改为 `program_versions(id)`；`PRAGMA foreign_key_check` 为空。
- 已增量补充演示主数据：产品型号 C100/C101/C102、设备 D100-1/D101-1/D102-1/D103-1/D104-1、监控设备配置，以及 C101/C102 的工艺路线与资源。
- 已通过 `/api/v1/test-results` 写入 60 条 `DEMO3-*` 最终测试报告，覆盖 2026-12-05 至 2026-12-11；同时清理了早期失败上传留下的 97 个无报告临时工件。

- 统计页工序下拉不能直接展示 `steps` 全部内容；必须排除内置流转端点 START/LOCK/END。统一常量位于 `src/py_server/constants.py`，筛选逻辑位于 `dashboard_statistics_repo.statistics_options()`。



- SQLite `ALTER TABLE ADD COLUMN` 会把新列追加到末尾，不能保证与设计字段顺序一致。`test_record_details` 新增 `measure_unit` 采用在线重建表迁移，当前库与 xlsx/ORM 顺序一致。
- 本项目 xlsx 没有 openpyxl 依赖；修改工作表必须按 ZIP/XML 方式重写，并从 `ZipInfo.filename` 建立内容映射，不能把 `ZipInfo` 对象直接当 `dict` key 使用。

- 测试报告明细表按用户要求直接使用数据库列名展示：`test_item`、`test_step`、`standard_value`、`upper_value`、`lower_value`、`measure_value`、`measure_unit`、`test_result`、`test_begin_time`、`test_end_time`。不要再做中文列名映射或额外插入“序号”列。

- 测试记录明细表的 `id` 是当前明细列表的排序编号，必须从 1 开始连续生成；数据库真实主键仍由 API 返回并用于底层关联，不在 UI 直接展示。

CSV 模板行只要引用明细上下文字段（包括 id、record_id 或任一 test_record_details 字段），就必须按每条明细展开；否则会只输出一行或错误使用报告头上下文。模板输出统一为逗号分隔的 UTF-8 BOM CSV，即使源模板使用 Tab 分列；中文测量单位 measure_unit 必须原样输出。

CSV 时间识别必须只接受含 YYYY-MM-DD/YYYY/MM/DD 结构或含冒号的时间串；Python 的 datetime/time parser 可能把裸数字当作日期/时间，导致普通数值加减被误判。时间差输出 HH:MM:SS[.mmm]，超过 24 小时保留总小时数；无效时间运算回退默认值。


并行 pytest 不能让多个 worker 共享同一 pytest basetemp；Windows 上会导致 SQLite mes.db 被占用和 PermissionError。conftest 必须按进程 PID 分配独立 basetemp；若测试仍报数据库锁，先怀疑 worker 临时目录冲突，而不是业务事务。

## 25. CSS Grid 详情面板被宽表格撑破
- 2026-12-15 产品查询测试履历的 16 列测试记录表在 `.detail-stack` / `.detail-panel` 默认隐式 `auto` 轨道中把整个详情区撑宽，产生 72px 页面横向溢出；仅给外层 `.trace-inspector` 设置 `min-width: 0` 不足以约束内部 Grid。
- 修复：给 `.detail-stack`、`.detail-panel`、`.history-record-detail`、`.history-record-panel` 显式设置 `grid-template-columns: minmax(0, 1fr)`，并给网格直接子项和 `.trace-inspector .data-table-block` 设置 `min-width: 0`，让 `.table-scroll` 承担横向滚动。
- 验证：Edge 1440px 选中测试履历后 `document.documentElement.scrollWidth === window.innerWidth`，无页面横向溢出。

## 26. 2026-12-15 原生工艺与资源页面
- 保存程序主数据（`POST /api/ui/master/programs`）时，前端只提交程序主数据行、不携带版本字段；后端 `replace_programs()` 必须保留该程序既有活动版本，不能因整表保存把版本清空。
- 路线行没有可用工序时，前端必须在 `<select>` 中显式渲染空值占位“请选择工序”；否则浏览器会视觉上默认选中第一个启用工序，而草稿仍是空值，保存时出现“请选择工序”但界面看起来已选择。
- `replace_process_step_resources()` 与多选型号依赖 `_first_present()` 保留数组值；若把列表转成字符串，`station_fixtures`、`tray_models` 会在往返中损坏。工位治具配置始终以对象数组保存。
- 程序版本 DELETE 接口在版本未被测试报告引用且是程序最后一个活动版本时，会同时软删除程序；原生页面测试需按此行为断言，而不是假定程序仍存在。
- 无头 UI 验证时，连续操作不要仅凭 toast 文本判断完成；旧 toast 可能仍在 DOM 中导致提前继续。应在每次动作前清空 toast 栈，或等待新的 toast 计数。

## 27. 2026-12-15 原生页面样式与搜索迁移
- 无头 Edge 验证静态 JS 改动时必须禁用缓存或执行 ignoreCache 重载，否则会继续运行旧 JS；曾出现旧版无表单 submit 监听时点击“搜索”触发原生 GET 跳转到 `?`，并非新代码问题。
- 产品查询的快速搜索迁入各自视图后，必须删除原 `heroForm` / `heroInput` 共享同步，并在 `FlowQueryView`、`ReportQueryView` 内分别绑定 `quickForm` 的 submit；否则按 Enter/点击搜索会触发表单默认提交。
- 去掉页面级浅蓝填充时，除大 hero 外还要检查选中行、步骤页签、类型徽标、只读提示、预览代码等使用 `--primary-soft` 或 `info-soft` 的小区域，避免视觉上仍残留浅蓝色块。

## 28. 2026-12-15 状态按钮与可选中行
- 启用状态切换不能调用 `app.reload()`：`refreshAll()` 会重置所有视图草稿，导致其他未保存编辑丢失；应只更新当前 `store.data` 行、当前视图草稿和按钮 DOM。
- 工艺/程序行内含输入框、下拉框和按钮，整行点击选择必须忽略 `input/select/textarea/button/a/label` 上的事件，避免编辑或删除时误切换详情。
- `data-table--selectable` 的行背景有 0.12s transition；无头验证选中行样式时应等待约 250ms，否则会读到过渡初态的透明背景。
- 资源页签、模式页签和步骤页签的 active 态必须使用足够深的实底；仅 `#f1f5f9` 浅灰底在白卡片上对比不足。

## 29. 2026-12-15 切换控件与容器语义色统一
- 工艺与资源切换控件最终对齐产品查询：灰色分段容器 + 白色选中项 + 主蓝文字；此前深蓝灰实底方案已弃用。顶部资源导航不再使用白色外卡。
- 容器顶部三色语义固定为：主蓝 `#2563eb` = 筛选/新增/输入；墨色 `#17212b` = 列表/结果；青绿 `#0f8b7a` = 详情/检查器。开放性变量统计卡也沿用该三色；提示、嵌套树和 API 卡片保持中性。
- 可选中行必须支持再次点击或 Enter/空格取消选中；取消后清空选中态并显示详情占位。产品查询的工件流转/测试报告结果表与工艺/程序列表均已实现。
- 开放性变量的 `.variables-hero` 已删除，但筛选/摘要功能不能丢，已迁入 `.variable-filter-card`，`#variable-filter` 与 `#variable-summary` 保持可用。

## 30. 2026-12-15 开放性变量页面精简与列表对齐
- 开放性变量移除 `#variable-filter`、`#variable-summary`、`#stat-total`/`#stat-groups`/`#stat-updated` 后，必须同步移除 `variables.js` 中对应的 `state.filter`、元素引用、筛选函数和统计渲染函数；否则会留下不可达死代码。
- 只读提示已迁入 `.variable-list-card` 头部，不能再放回新增变量上方；只读角色隐藏新增卡后，第一块内容必须是变量列表。
- 变量列表行内控件居中依赖 `.variable-table td { vertical-align: middle; }`，不要改回 `vertical-align: top`；验证时比较同一行 path/type/input/updated/delete 的中心坐标。
- 2026-12-15 起开放性变量不再提供路径筛选；根 README 和 `ui/README.md` 已同步移除“路径筛选”描述。

## 31. 2026-12-15 原生工位操作台迁移
- 工位操作台权限不是原生配置页的 `admin/engineer` 规则：旧版 `guest` 默认可操作、`operator` 只读；实现必须沿用 `guest/admin/engineer` 可操作，否则现场访客会失去入站能力。
- `InboundView._applyStepSelection()` 在非保留分支会先调用 `_resetBatch()`，该函数会把 `trayMode` / `allowedTrayModels` 清空；重置后必须重新写回本次工序的 `trayMode` 与允许载具型号，否则托盘行一直隐藏。
- 托盘模式在扫描载具前只展示预览容量，槽位输入和启用勾选应保持禁用；扫描有效载具后才启用空仓位，已占用仓位保持锁定并显示占用。
- 确认框取消后扫码字段已被清空，重试扫码解锁需要重新输入/扫描条码；这是旧版的清空语义，不是验证脚本可以复用的状态。
- 现有 `unlock_workpiece()` 对仍有在制行的工件会保留 overview 的 `current_step`（`active_product_repo.upsert()` 不更新 overview），保持旧版行为；原生 UI 仍会把所选 `target_step` 传给 `/api/ui/unlock`。
- `notice-banner` 不在 `shared/theme.css` 中，工位操作台 CSS 必须自行定义；否则只读提示会退化为纯文本。

## 32. 2026-12-16 吸顶切换条与空列表壳
- 三个页面切换条的吸顶位置依赖共享顶栏 `--topbar-height: 68px` 和顶栏 `z-index: 30`；切换条使用 `z-index: 20` 与 `background: var(--bg)`，否则滚动内容会从空隙或半透明区域透出。
- 工艺与资源移动端页签必须保持 `display: grid; grid-template-columns: repeat(4, minmax(0, 1fr))` 才能形成 4+3 两行；不要回退为 `flex: 1 1 calc(50% - 4px)`，否则会变成 2 列 4 行。
- 工件解锁空态不能再调用 `renderEmpty()` 或插入 `.empty-state`；必须保留 12 列表头并在 `tbody` 使用 `.wb-empty-cell` 行，且加载、空、错误三态都要让 `#unlock-selected-button` 保持禁用。
- 工件入站无可用产品时不要重新设置 `workspace.hidden`；只关闭/禁用控件。列数切换按钮在 `!available` 时禁用，但在有可用产品、只读角色下仍可切换布局，不要误加 `!canOperate()`。
- 工位操作台页签保存在 `sessionStorage.mes_workbench_tab`；Edge 无头验证不同空态前要显式设置该键，否则首次加载可能直接激活上次的解锁页签并提前请求 `/api/ui/workpieces/locked`。

## 33. 2026-12-16 入站配置进度与载具载荷
- 不要在 `_applyStepSelection()` 或 `_clearBatch()` 中按允许载具型号预览最大载荷槽位；托盘模式在 `!activeTray` 时必须保持 `capacity = 0`、`slots = []`，真实槽位只在 `_scanTray()` 成功拿到载具后按该载具载荷生成。
- “每行显示 1–4”控件在扫描工作台头部，不在入站参数卡片；实际列数是 `min(this.columns, this.capacity)`，无载具、无可用产品或 `<=760px` 单列布局时不能暴露一个与实际布局不符的可配置控件。
- 进度节点与输入框固定映射：product/process/step/tray 分别对应 `#inbound-product/#inbound-process/#inbound-step/#inbound-tray`；`skipped`（无载具）和待前置节点不可点击。跳转只滚动并聚焦，不要强制打开原生 `<select>`。
- 统一折叠只隐藏 `#inbound-config-body`，`#inbound-config-toggle` 摘要行必须保留且单行省略；折叠后扫描工作台仍在下方可用。无可用产品时摘要显示维护提示、进度为 `0/4`，参数与进度节点保持禁用。
- `docs/GLOSSARY.md` 的规范术语是 **载具载荷**，避免再使用“容量”“载荷数量”作为 UI 文案；旧字段名 `capacity` 可保留在接口和代码中。
- Edge 无头脚本在 `about:blank` 上不能读写 `sessionStorage`，必须先导航到同源页面再设置 `mes_workbench_tab`。

## 34. 2026-12-16 入站紧凑配置头与折叠进度节点
- `.wb-config-card` 第一行必须同时保留 3 个进度节点、`#inbound-tray-summary` 和 `#inbound-config-toggle`；不要再恢复 `.wb-config-summary`、`.inbound-setup`、4 卡竖排或 `#inbound-route-info`/`.wb-field-stack`。
- 当前载具型号不是已扫描载具号：在选中托盘工序时显示路线要求的 `allowedTrayModels`（如 `T100`），未选工序显示 `待确定`，无载具工序显示 `无载具`；无载具/前置不足/忙碌时禁用，点击只跳转到扫描工作台 `#inbound-tray`，不要改变配置折叠状态。
- 折叠状态必须保留第一行中的进度节点且节点可点击；点击可点击节点时先把 `configExpanded` 置 true 并 render，再聚焦对应 select。不要用整块摘要替换进度节点。
- 进度节点为 auto-width 胶囊（约 60–90px），只显示标记和步骤名；连接线依赖 `.workbench-context` 的 14px gap 与 `::after` 14px 宽线。`<=760px` 允许换行并隐藏连接线。
- `.inbound-fields` 桌面为三列；`<=760px` 必须单列。验证网格列数不要直接 split `grid-template-columns`，单列 `minmax(0px, 1fr)` 也含空格；用各 select 的 `top` 统计行数。
- 无载具模式仍由 `trayMode=false` 驱动：隐藏托盘行/每行列数控件，`#inbound-tray-model` 显示 `无载具`，`inbound-tray-summary` 禁用。

## 35. 2026-12-16 进度卡显示选中内容
- 进度卡的值必须与下方下拉框展示一致：从当前选项数据用 `productLabel` / `processLabel` / `stepLabel` 生成，不要只显示内部编码；找不到记录时才回退编码。
- `[data-context-value]` 未选中时必须 `hidden = true`，选中后填写并 `hidden = false`；否则 `::before` 的 `·` 分隔符或空文本会破坏胶囊布局。
- `.wb-context-node__value` 限定 `max-width: 180px` 并省略溢出，完整内容通过 `aria-label`/`title` 提供；不要在卡片里恢复编码+宽状态徽标的多行布局。
- 值为空时卡片仍由 marker + label + 状态色表达进度；选中后显示 `label · value`，卡片保持 auto-width 胶囊，避免撑破头部。

## 36. 2026-12-16 入站草稿与补位/工件释放
- `sessionStorage` 草稿必须在 `setMaster()` 完成主数据校验后再恢复；`render()` 持久化要跳过 `processLoading/routeLoading/trayLoading/submitting`，否则异步加载中的部分状态会覆盖完整草稿。槽位/托盘输入和启用勾选不走完整 render，需在事件内显式 `_persistDraft()`。
- 账号切换：`syncPermissions()` 比较 `currentOperator()`，变化时删除旧账号 key、递增 token 并清空内存状态，避免旧账号草稿或异步请求串入新账号。
- 补位触发只在输入/提交载具码并完成 `active-products?traycode=...` 查询后判断：`activeRows.length > 0 && slots.filter(enabled && !occupied).length > 0`。不要只看 capacity，也不要把用户取消启用或已占用仓位算成可用。
- `_scanTray()` 对同一载具、同容量保留“旧仓位仍空闲且未占用”的 enabled/value 草稿，但旧 occupied=true 的已释放仓位必须恢复为空且启用，避免解绑后的仓位仍被旧条码占用。
- 补位入口在扫描工作台，不在按工件页弹窗；按工件解绑后用户手动切到工件入站，并重新输入载具码触发占用检查。
- 单个工件释放使用 `/api/ui/workbench/workpiece-release`，不是无载具下线 `/workpiece-downline`，也不是整盘 `/tray-unbind`。系统动作“工件释放”在流转日志里以 `event_type=OFFLINE`、`note=工件释放` 体现，`device_code` 为空，断言不要误查 `device_code`。
- 锁定工件按当前决定允许单个释放，但不改变 `flow_workpieces.is_locked`；释放后仍为锁定状态，必须走工件解锁。

## 37. 2026-12-16 在制与载具空列表壳
- 不要在 `ActiveView.render()` 的 loading/empty/error 分支 `return` 或调用 `renderEmpty()`；否则筛选栏和表头会消失。统一走表头 + `emptyTableRow()`。
- 状态判断顺序必须保持：loading（仅无行时）→ error（无行时）→ loaded empty → initial waiting；之前 `loaded` 优先会把刷新失败误显示为空列表。
- 空表 `colspan` 必须取当前视图的表头数：按工件 11 列；按载具编辑态 5 列（只读态 4 列）。不要把 `操作` 列写死到所有角色。
- 空表必须带 `wb-table--empty` 去掉宽数据表最小宽度；否则空列表时仍会出现横向滚动条。800px 下宽表仍由 `.wb-table-scroll` 内部滚动，不要产生页面级横向溢出。
- 按载具视图不显示 workpiece action bar；否则会保留上一个选中工件的操作状态。按工件视图无论有无数据都保留 action bar，但无选中/只读/加载/失败时必须禁用。

## 38. 2026-12-17 工序资源工位治具保存优先级
`replace_process_step_resources()` 优先读取 `station_fixtures`，其次读取 `station_fixtures_json`；`tray_models` 与 `tray_models_json` 同理。通过 `GET /api/ui/master/process_step_resources` 的原始行修改嵌套数组时，必须同步删除对应的 `*_json` 键，否则旧 JSON 值会覆盖修改。旧 `device_models_json` 只用于迁移为工位 `1` 的空治具映射，不再作为当前保存字段。

## 39. 2026-12-17 工艺级监控设备配置
- `dashboard_devices` 使用 `process_id -> processes.id`、`device_id -> devices.id` 两个 `RESTRICT` 外键，并保存 `process_code / device_code` 快照；唯一键是 `(process_id, device_id)`。
- 看板顶部工艺下拉框决定设备卡片和工序汇总范围；顶部 KPI 与统计页仍按全工艺去重统计，不能把 `dashboard_device_config()` 的工艺重复行直接累加进 KPI。
- 监控设备管理弹窗的工艺下拉框独立于顶部选择，但首次打开继承顶部工艺；列表不提供“全部工艺”和名称编辑。
- 选择工艺时自动补齐该工艺当前绑定设备；解绑后保留休眠行，重新绑定时恢复隐藏状态和顺序。旧全局隐藏状态按设计不迁移。

## 40. 2026-12-17 监控配置代理键与 code 快照
- `dashboard_devices.device_id` 是内部整数外键，不是前端使用的设备业务编号；仓储 `_public()` 必须把 `device_code` 映射回对外字段 `device_id`，入参业务编号要解析成内部 ID。
- 关系始终按 `process_id + device_id` 查询、更新和去重；code 快照只在首次插入时写入，不在名称/编号同步时覆盖。
- 外键使用 `RESTRICT`，与主数据软删除兼容；不要改成级联物理删除。
- 迁移上一版工艺级行时按旧 `process_code / device_id` 匹配主数据并保留显示状态、顺序、时间；匹配不到的行丢弃。更早的全局隐藏状态不迁移。

## 40. 2026-12-17 设备多工位、工位治具与迁移
- SQLite `Conn.execute()` 返回的是项目包装 Row，不是 SQLAlchemy 原生 Row；迁移代码不能访问 `row._mapping`，应使用 `dict(row)` 或统一行字典适配器，否则真实旧库升级会在 `process_step_resources` 迁移时报 `AttributeError`。已修复并补充迁移测试。
- `dashboard_devices` 从上一版“工艺 + 设备”结构迁移到“工艺 + 设备 + 工位”时，旧表没有 `station_no`；迁移表达式必须按列是否存在选择 `COALESCE(old.station_no, 0)` 或常量 `0`，不能无条件引用旧表中不存在的列。
- 工序资源保存时，`station_fixtures` 的 `device_model` 必须是已注册设备型号，`device_model + station_no` 在工序内唯一，且 `station_no` 不超过同型号设备的最大 `station_count`；同型号多台设备取最大值校验，运行时仅匹配自身工位数覆盖该工位的设备。
- 设备端 V1.4 上传使用 `stationunit`/`fixtureunit`；进站校验使用 `devicecode/stationunit/fixturecode`；测试开始使用 `device_id/stationunit`。测试报告主表字段为 `station_no` 和 `fixture_unit_no`。
- 看板设备管理、实时状态、统计和失败详情都必须以 `(device_id, station_no)` 为键；只要其中一处退回设备粒度，就会在 `dashboard_live` 或 KPI 去重时重复计数。
- 页面、领域术语和数据库统一使用 fixture 命名：表 `fixtures`、列 `fixture_code/fixture_name/fixture_number/fixture_model`、测试报告 `fixture_id`；旧 `needle_bed` 名称只允许出现在旧库升级迁移代码中。
- 工艺配置“新增设备工位”点击无反应根因：`_bindDetail()` 引用了 `_renderResourceSection()` 局部变量 `deviceOptions`，点击时抛出 `ReferenceError`。绑定逻辑只能使用类/store 可访问的数据；新增工位通过 `stationCountsByModel()` 与 `nextStationFixture()` 计算默认设备型号和下一个未配置工位号。
- 重建被其他表外键引用的父表（`devices`、`test_records`）不能直接 `ALTER TABLE ... ADD COLUMN` 调顺序，也不能在普通事务中 rename 后重建，否则子表外键会指向 `*_old` 或 DROP 失败。必须用 `_sqlite_rebuild_session()`：在事务开始前设置 `PRAGMA foreign_keys=OFF` 和 `PRAGMA legacy_alter_table=ON`，重建完成后执行 `PRAGMA foreign_key_check` 并恢复连接 pragma。
- 工位监控条码槽位数量来自当前工艺对应工位治具的 `fixtures.unit_count`（同型号取最大），前端最多显示 4 行；条码测试状态按当前设备工位的最新 `test_records` 计算，设备处于测试中时已填条码状态覆盖为“测试中”，测试时间优先使用对应测试记录时间，测试中显示测试开始时间。
- 工位监控卡片切换“监控/统计/失败详情/设备控制”时必须保持同一卡片高度：`.device-card__body` 固定 `264px`，监控槽位列表使用 `height: 100%`、`align-content: start`，槽位 `63px` + `4px` 间距正好 4 行；不足 4 行靠空白占位，不额外生成虚假单元槽位，超过 4 行滚动。

## 41. 2026-12-18 工位心跳、禁用与测试生命周期拆分
- 卡片顶部状态只能是工位状态（在线/离线/禁用），条码槽位状态只能是空闲/测试中/通过/失败/取消；不要把 `test_records` 的 PASS/FAIL 直接写回工位顶部状态。
- 工位状态优先级固定为 `禁用 > 离线 > 在线`；`devices.enabled=0` 或 `device_station_states.enabled=0` 都要视为禁用，心跳接口仍应返回 200 和禁用状态供设备判断。
- `dashboard_device_heartbeats` 使用 `(device_id, station_no)` 复合主键。旧设备级 `device_heartbeats` 迁移必须复制到该设备现有全部工位，否则升级后多工位设备会显示离线。
- `/api/v1/test-results` 不能调用监控状态清理逻辑；监控槽位只由 `test-start` / `test-end` 更新。测试报告上传后保留报告历史、KPI、统计和工序流转，但不应改变工位或槽位状态。
- `test-end` 的 `result` 是 `1/0/-1` 三值枚举，不是 `PASS/FAIL` 字符串；`-1` 映射“取消”。重复相同结束结果幂等，已结束单元提交不同结果应报业务冲突。
- `dashboard_settings` 是全局单行配置；离线阈值影响工位状态，空闲阈值只影响已完成条码槽位，测试中不受空闲阈值影响。
- 监控设备配置的 `visible` 只控制卡片显示/隐藏；卡片顶部禁用按钮控制全局物理工位 `enabled`，两者不能混用。
- SQLite WAL 模式下，`data/mes.db-wal` 可能包含尚未 checkpoint 的表结构和最新数据；直接复制或只查看 `mes.db` 主文件会看不到 `device_station_states` 等新表或记录。查看/备份需连同 `mes.db-wal`、`mes.db-shm`，或先执行 `PRAGMA wal_checkpoint(TRUNCATE)`；不要删除 WAL。
- `device_station_states` 在设备保存和初始化迁移时按 `0..station_count-1` 全量补齐，新工位默认启用，工位数缩小时删除越界行；读取时缺失记录仍按启用兜底，不要退回只保存变更项的稀疏逻辑。

## 42. 2026-12-18 fixture 命名、测试单元状态与禁用拦截
- 旧库 `schema_migration_repo.ensure_fixture_schema` 必须保留 fixture 主键、`test_records.fixture_id` 引用和 `station_fixtures_json` 数据；`create_all()` 已先创建空 `fixtures` 表时，应使用 `INSERT OR IGNORE` 迁移旧 `needle_beds`，重建 `test_records` 外键后再删除旧表。
- `fixture_testunit_states` 与 `device_station_states` 同理：保存治具和初始化迁移时按 `0..unit_count-1` 补齐，新增单元默认启用；`unit_count` 缩小时删除越界行；`fixtures.enabled=0` 只影响有效状态，不覆盖单元原始状态。
- 设备、工位、治具或治具测试单元禁用只在 `/api/workpiece/check-in` 拦截，且进站校验请求必须包含 `fixtureunit`；`test-start`、`test-end`、`/api/v1/test-results` 不要加入启停拦截，否则会违背现场只拦截进站的约定。

## 43. 2026-12-18 治具测试单元使用次数与上限
- 使用次数统计必须在测试报告成功插入之后执行，并以 `fixture_id + fixture_unit_no` 为粒度；幂等检查已在插入前拦截重复报告，因此不要按 `details` 或 `fixturecode` 整体计数。
- `usage_limit_reached` 是派生状态，不能写回或覆盖 `fixture_testunit_states.enabled`；否则管理员重置次数或修改上限后无法恢复人工启停语义。
- 使用上限只在 `/api/workpiece/check-in` 拦截；不要把该检查加到 `test-start`、`test-end` 或 `/api/v1/test-results`，报告上传仍需正常写入并继续累计次数。
- `fixtures.unit_count` 缩小时会删除越界测试单元状态及次数/上限，重新增加时按 0 次、不限次数创建；历史测试报告保留在 `test_records`，不回退计数。
- 旧库升级需要调用 `ensure_fixture_testunit_usage_fields()` 重建表补齐新列，再调用 `ensure_fixture_testunit_rows()` 补齐/清理测试单元行；只调用后者无法给旧表增加次数列。

## 44. 2026-12-18 设备/治具汇总状态与最高使用率
- `devices.enabled` / `fixtures.enabled` 是父级总开关，不能在全部子项关闭时自动写成 `0`；否则父级停用后子项弹窗只读，会形成无法重新启用子项的闭环。列表应派生显示 `parent && any(child)`。
- 启用工位数/启用单元数按有效状态计数：父级停用或全部子项关闭时为 `0`；父级重新启用后恢复显示原始子项配置数量。
- 汇总状态按钮不是普通父级开关：汇总为停用且全部子项原始关闭时，点击启用必须同时启用父级和全部子项；若父级关闭但仍有原始启用的子项，只恢复父级，不强制启用其余子项。
- 最高使用率只比较有限上限单元，必须用交叉相乘比较 `usage_count / max_usage_count`，同为无限额时才取使用次数最高单元；已停用单元仍参与比较。
- 父级或子项启停、使用上限修改和次数重置后，要同时刷新列表中的汇总状态、启用数量和最高使用率，不能只更新弹窗。

## 45. 2026-12-18 看板槽位测试时间
- 空闲计时基准只能在页面首次加载和用户手动点击看板“刷新”时重置；WebSocket `dashboard.devices` 每秒推送不能重置，否则无历史结束时间的空闲槽位会一直接近 `00:00:00`。
- 测试时间以服务端时间偏移为准：快照提供 `generated_at_ms`，槽位提供 `started_at_ms / ended_at_ms / last_ended_at_ms`；不要用 `new Date()` 直接解析无时区的业务时间字符串进行比较。
- 超过空闲阈值后槽位显示为空闲，但必须继续把原 `ended_at` 暴露为 `last_ended_at_ms`，否则空闲时间会错误地退化为页面刷新基准。
- `pass` / `fail` / `cancel` 的持续时间固定为 `ended_at_ms - started_at_ms`；只有 `testing` 和 `idle` 每秒递增。`formatDuration` 已向下取整、负数钳为 0，并允许超过 99 小时。

## 46. 2026-12-18 测试结束接口服务端时间与严格字段
- `POST /api/device/test-end` 不再兼容 `ended_at` 和 `reason`；`DeviceTestEndIn` 必须保持 `extra="forbid"`，否则旧字段会被静默忽略，无法暴露协议不一致。
- 结束时间必须由 `record_test_end()` 在服务端取当前业务时间，不能重新加入客户端时间参数；`station_test_states.ended_at` 仍是数据库内部字段，看板计时依赖它。
- `station_test_states.reason` 列暂保留以兼容现有库结构，但设备结束流程固定写入空字符串，不再从请求读取取消原因。

## 47. 2026-12-18 看板卡片统计与失败详情按工艺今日口径
- `device_today_metrics` 的键是 `(process_code, device_code, station_no)`，`dashboard_metrics_snapshot` 必须按 `(process_code, device_id, station_no)` 回填；不要退回 `(device_id, station_no)`，否则同一工位跨工艺会串统计。
- 设备卡片的“今日测试 / 一次通过 / 复测通过 / 今日失败”取今日最终报告（`is_final_report=true`），饼图只展示一次通过/复测通过/失败三类构成。
- 看板 `/api/ui/stations/{device_id}/{station_no}/fail-details` 固定只返回业务时区“今天”的失败明细（按 `test_records.create_time` 判断），并支持可选 `process_code`；`station_repo.list_fail_details` 默认不加日期/工艺过滤以保持旧调用兼容，不要给默认行为加 today 过滤。
- 失败详情两列列表的“失败步骤”优先取 `test_step`（TestStep），为空才回退 `test_item`；接口同时返回 `failed_step`，前端缓存键与卡片 body 签名必须包含 `process_code`，避免切换工艺后显示上一工艺的失败记录。
- 看板顶部五张今日总览 KPI 卡片（含监控工位）已全部移除；`dashboard.js` 不再有 `updateKpis()` / `globalUniqueStations()`。

## 48. 2026-12-24 服务端日志按日期目录切分
- 服务端日志由 uvicorn `--log-config scripts/logging.json` 写文件：`logs/yyyy-MM-dd/api.log` 为访问日志并过滤成功的 `POST /api/device/heartbeat`；`logs/yyyy-MM-dd/api.err.log` 为启动/异常/应用日志；`logs/yyyy-MM-dd/api.console*.log` 只捕获进程级 stdout/stderr（正常为空）。不要把 `start.ps1` 的 stdout/stderr 重定向回 `api.log`/`api.err.log`，否则会与 Python 文件 handler 冲突且无法在跨天时切换目录。
- `DateFolderHandler` 每次 emit 都按业务时区（`MES_TZ`）判断日期并在变化时切换文件，不能只在启动时算一次日期。
- 过期清理只删除 `logs/` 下名称为 `yyyy-MM-dd` 且超过保留期（默认 30 天，保留今天在内最近 30 个日期目录）的目录，不得删除其它目录或文件；`MES_LOG_DIR` 可覆盖日志根目录（测试用临时目录）。
- 心跳过滤依赖 uvicorn 0.54 访问日志 record.args 的顺序 `(client_addr, method, full_path, http_version, status_code)`；升级 uvicorn 后需回归该过滤；仅过滤 2xx 的 `POST /api/device/heartbeat`，失败心跳（4xx/5xx）与非心跳请求照常记录。
- 本次只调整服务端日志；设备端心跳发送频率（当前每 3 秒）未改。

## 49. 2026-12-24 编号 0 基与 1 基文本显示
- 工位、治具测试单元、载具仓位编号内部与 API/协议均为 0 基，`0` 是合法编号：对编号字段禁用 `or 1`、`|| 1`、`if (!stationNo)`，也不要把 `NULL` 默认成 `1`（应为 `0` 或保留 `NULL`）；只有数量字段（`station_count`/`unit_count`/`capacity`）用 `max(1, ... or 1)` 兜底。
- SQLite 列比较注意类型：编号列已统一为整数列，但历史表或字符串入参（如 `tray_slots` 是字符串数组）比较范围或占用时要先转 `int`。
- 界面显示统一在渲染边界 `+1`（文本、表格列、toast、中文业务提示），输入框值在事件处理边界 `-1`；不要把已经 `+1` 的显示值再次传回后端或写进 `row.station_no` 内部状态。
- 协议字段名报错（如 `stationunit`/`fixtureunit` 非整数）保留原始协议值；中文业务提示中的“工位 N / 治具测试单元 N / 仓位 N”用 `内部值 + 1`。
- `repositories/base.py` 的 `Conn.execute()` 返回自定义 `Result`，只有 `fetchone()` / `fetchall()` / `scalar_one()`，没有 SQLAlchemy 的 `scalar()` / `scalars()`；取单值用 `.fetchone()[0]`，取单列列表用 `[r[0] for r in ...fetchall()]`。`Row` 支持 `row[0]` 和 `row["col"]`，但直接 `row == (0, 1)` 元组比较不成立，需逐列比较。
- 0 基迁移只能由 `ensure_zero_based_numbering()` 按 `PRAGMA user_version` 执行一次；新增旧的 1 基重建迁移不要在它之后再次平移同一批列，legacy `device_heartbeats` 单独在心跳迁移里减 1。


### 2026-12-25 设备端统一信封与 FastAPI 响应模型
- 设备端路由需要同时返回成功字典（或 Pydantic 模型）和失败 `JSONResponse` 时，路由装饰器必须显式设置 `response_model=DeviceEnvelope`（或具体响应模型）；不要只依赖 `dict | JSONResponse` 返回注解，否则 FastAPI 会尝试从不支持的联合类型推断响应模型并在应用导入时失败。
- 统一信封 helper 位于 `src/py_server/api/device_response.py`；`/api/ui/open-variables` 仍是页面接口 `{code, data}` 格式，开放性变量页面 `unwrap()` 需要同时识别 `success` 信封和旧 `code` 格式。


### 2026-12-25 测试结果 INTEGER 迁移
- `test_records.result` / `is_final_report`、`test_record_details.test_result`、`flow_product_overview.last_test_result` 现为 `INTEGER` `1/0`；旧库迁移表达式必须同时兼容 `PASS/FAIL`、`true/false` 和已是 `1/0` 的值，无法识别的值由目标 CHECK 约束拒绝，不能静默兜底。
- `_rebuild_table_in_order`、`_rebuild_table_shifted` 和 `ensure_test_record_detail_measure_unit` 在重建旧表时都会调用 `_legacy_result_int_sql` 转换结果列；`ensure_test_result_integer_fields` 放在 schema 迁移末尾，用于捕获列名已一致但类型仍为 TEXT 的旧库。`flow_product_overview` 必须使用 `_sqlite_rebuild_session()` 关闭外键后重建，避免破坏子表引用。
- 上传协议的 `TestResultUploadIn` 使用 `StrictInt` 接收 `result`、`isfinalreport`、`TestResult`；旧字符串/布尔/null 返回 422，整数越界在 application 校验返回业务失败 400。`workpiece_status`、`flow_status` 仍是文本状态枚举，不能跟着改为 `1/0`。

### 2026-12-26 治具模板新建
- 无头 Edge 验证工艺与资源简单资源列表时，可编辑的治具/设备等单元格是 `<input>`，新增行检查不能用 `tr.textContent.includes(code)`，应检查 `tr input` 的 `value`，否则会误判为新增超时。

### 2026-12-26 简单资源创建表单单行列数
- 工艺与资源简单资源创建表单的实际控件数包含模板下拉与提交按钮：设备 7 个、治具 8 个；`enabled-count` 已从 `renderCreateField()` 排除但仍是列表派生列。编写桌面单行网格（≥1366px）时要按实际控件列数配置，否则设备会变成 6+1 换行。

### 2026-12-28 程序计划软删除与唯一约束
- `program_plans` 的 `UNIQUE(program_version_id, program_plan_name)` 覆盖已软删除行，因此“删除后重新添加同名”必须复用并恢复原记录（`deleted=0`），不能直接 INSERT，否则触发唯一约束。
- `program_plans` 只挂 `program_version_id`；`programs`/`program_versions` 软删除后查询需联表过滤 `program_versions.deleted=0 AND programs.deleted=0`，否则已删版本的计划仍会出现在 `/api/ui/master`。
- `programs-view.js` 程序计划弹窗打开后，增删操作会 `await this.app.reload()` 再重渲染弹窗 body；必须重新绑定事件（`_renderProgramPlanModal` → `_bindProgramPlanModal`），不要只在初次打开时绑一次。

## 50. 2026-12-28 工艺资源重构踩坑
- 新关系表唯一约束覆盖软删除行：保存/整表替换必须按自然键查找包含 `deleted=1` 的记录并恢复原行，直接 INSERT 会撞唯一约束。删除路线或设备型号时要同步软删除下层配置。
- 组件绑定的关系键是 `component_id`、`program_plan_id`、`route_step_id` 等代理键；工艺/组件改名若重建主记录会丢绑定。保存时保留已存在 `id`，工艺改名同步 `process_routes.process_code`，组件改名需迁移 `process_step_program_bindings.component_id`。
- `process_routes` 新增 `remark` 需要启动迁移 `ensure_process_resource_schema()`；新表由 `create_all` 创建，旧 `process_step_resources` 不搬迁也不回填。
- 组件可用工艺必须同时满足启用组件、启用工艺、至少一条路线、每个有效工序至少一条有效绑定；绑定计划需关联未删除且启用的程序/版本/计划。模型层绑定存在但无工位治具时仍影响可用工艺，运行到该设备工位时再拦截。
- 不得在旧 `processes.component_no` 或 `process_step_resources` 上做兼容推导；历史旧数据需要用户按新模型重新配置。

## 51. 2026-12-28 服务端程序清单与 .7z 上传
- `src/py_server/domain/program_manifest.py` 必须保持单文件仅标准库、不得导入服务常量或 py7zr；设备端后续直接复用同一算法，根目录 `manifest-sha256.json` 在算法层忽略，嵌套同名文件不能忽略。
- 7z 路径校验先于 `extractall(enable_symlink=False)`：`py7zr.SevenZipFile.list()` 返回的危险路径、符号链接、特殊成员要在解压前拒绝，不能把 py7zr 自带的路径清洗当作唯一安全边界；同时对解压后的真实目录复查链接、路径越界和大小限制，临时目录用上下文管理器确保异常也清理。
- `program_versions.manifest_json` 只供独立清单接口与设备 `/api/program` 使用；`master_data_repo.list_program_versions()` 用 SQLite `json_extract(..., '$.fileCount')` 只取 `file_count`，不能把整个 `manifest_json` 带进 `/api/ui/master`。
- 程序压缩包覆盖保存先用同目录临时文件和备份文件，数据库 upsert 失败时恢复旧文件并删除新文件；同版本重复上传保持原 `program_versions.id` 不变，成功后清理 `.tmp`/`.bak` 残留。

## 52. 2026-12-28 程序版本迁移外键踩坑
- SQLite 在事务中执行 `PRAGMA foreign_keys=OFF` 不会生效；若此时直接 `ALTER TABLE program_versions RENAME`，SQLite 会把 `test_records`、`program_plans` 的外键引用改写成临时表名 `program_versions_old_order`，随后删除临时表就留下悬空外键，启动时 `PRAGMA foreign_key_check` 失败。
- 重建父表必须使用 `_sqlite_rebuild_session()`：在 `BEGIN` 前关闭外键并开启 `legacy_alter_table`，提交前执行外键校验；`ensure_program_fields()` 的列重排已改为该路径。
- 旧库可能已带有 `program_versions_old_order` 悬空引用，`repair_dangling_program_version_refs()` 会在 `db.init_db()` 中检测并重建受影响的已知表，保留数据并恢复为 `program_versions` 外键。
