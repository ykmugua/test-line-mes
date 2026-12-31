# 进度

- 完成产品流转查询、测试报告查询和测试履历的数据/UI 适配。
- 测试报告支持可配置 CSV 模板、时间运算和按产品条码命名下载。
- 测试履历支持按产品整体下载 `<barcode>_test_history.csv`。
- 统一运行期路径、流程状态、角色、程序发布协议和测试明细字段常量。
- 优化 pytest 并行执行，默认 6 个 worker，全量约 27 秒。
- 将注册配置与工艺配置合并为“工艺与资源”单入口：7 个标签、`/process-resources` 路由、`ui/process_resources/` 包。
- 完成原生 Web 测试数据看板 1A：设备/工序/统计、ECharts、WebSocket 实时推送、`/api/ui/dashboard/live`。
- 完成原生 Web 测试数据看板 1B：监控设备管理、卡片直接拖拽排序、全屏、6 个统计详情、CSV 下载、登录/账号管理。
- 完成原生 Web 产品查询：工件流转追溯、测试履历、测试报告查询、报告模板 CSV 与测试履历 CSV。
- 优化产品查询 UI：快速定位、浅色看板风格、结果台账与详情上下排列、宽表格内部滚动。
- 原生页面侧边栏统一为浅色风格，支持折叠/展开，折叠按钮位于侧边栏顶部；顶栏仅保留移动端抽屉按钮。
- 清理桌面顶栏残余移动端菜单按钮；产品查询工件详情拆分为“工件流转明细 / 测试履历”二级页签，保留 CSV 与测试记录明细。
- 测试履历 CSV 下载改为与测试报告查询一致的模板工具栏；选中测试履历后按模板生成当前测试记录 CSV，并修复详情宽表格导致的页面横向溢出。
- 完成原生开放性变量页面：三层变量列表、路径筛选、JSON 编辑/保存、新增/删除、层级视图、接口示例与权限切换。

- 完成原生 Web 工艺与资源页面：7 个标签页、工艺路线/工序资源、程序版本发布与说明编辑、基础资源 CRUD、只读/工程师权限、侧边栏入口与响应式验证；全量测试 `192 passed`。

- 完成原生页面去浅蓝与工艺与资源 UI 优化：移除三页浅蓝 hero/浅底，产品查询快速搜索迁入筛选条件容器，工艺资源改为带实时数量的资源导航条、路线节点连线和两行新增表单；全量测试 `192 passed`。

- 完成工艺与资源状态切换与选中行统一：新增默认启用、列表启用/停用按钮（单条 PATCH 即时保存、保留草稿）、切换栏高对比、工艺/程序整行选择；全量测试 `194 passed`。

- 完成切换控件与容器语义色统一：工艺与资源切换按钮对齐产品查询、工艺/程序及产品查询可再次点击取消选中、容器顶部蓝/墨/青绿三色区分、开放性变量移除 hero 并迁移筛选卡；全量测试 `194 passed`。

- 完成开放性变量页面精简：删除新增变量上方的标题/筛选/统计 UI，筛选功能移除，只读提示迁入变量列表头部，变量列表行内控件垂直居中；全量测试 `194 passed`。

- 完成原生工位操作台迁移：新增 `/ui/workbench/` 三视图扫描工作台，更新全部原生侧边栏入口；入站自动提交、托盘/无载具模式、在制与载具、无载具下线、载具解绑、扫码/批量解锁与操作员只读已验证；全量测试 `196 passed`。

- 完成页签与空态优化：工艺与资源移除 7 个页签数量并居中，移动端按 4+3 两行排列；产品查询、工艺与资源、工位操作台切换条固定在共享顶栏下方；工件解锁空/加载/失败状态保留表头与空行提示；无可用产品时入站保留双卡禁用骨架；全量测试 `196 passed`，Edge 无头验证通过。

- 完成工件入站配置进度与载荷驱动优化：4 张上下文卡改为可点击 4 步进度节点（点击跳转对应输入框），入站参数与进度卡可统一折叠为单行摘要；移除入站参数中的旧列数控件，扫描前不预生成槽位，扫描载具后按载具载荷生成槽位，扫描工作台可配置每行 1–4 列并由载荷封顶，无载具模式固定 1 槽；统一“载具载荷”术语并更新 GLOSSARY。全量测试 `196 passed`，Edge 无头验证 1440/800/500px、进度跳转、载荷槽位、折叠与无产品骨架通过。

- 完成工件入站配置头紧凑化：将入站参数、产品型号/工艺/工序 3 个横向紧凑进度节点、当前载具型号和折叠开关合并为单卡片第一行，展开后的第二行三列输入框；删除独立摘要栏、4 卡布局和重复路线提示条；折叠后只保留第一行，点击进度节点自动展开并聚焦对应输入框；当前载具型号显示工序要求的载具型号并可跳转载具扫码框；术语表新增“载具型号”。全量测试 `196 passed`，Edge 无头验证 1440/800/500px、折叠/自动展开聚焦、无载具、载荷槽位与无产品骨架通过。

- 完成进度卡选中内容显示：产品型号/工艺/工序 3 张紧凑进度卡在选中后显示当前下拉选项的完整展示文本（如 `产品型号 · C100 MAX`），未选中时隐藏值保持紧凑；值超长时省略并通过 title/aria 保留全文；GLOSSARY 保持“载具型号”。全量测试 `196 passed`，Edge 无头验证选中值实时更新与 1440/800/500px 无溢出通过。

- 完成工位操作台入站草稿保留与按工件释放补位：入站草稿使用 `sessionStorage` 按登录账号隔离，跨页面导航/刷新保留产品、工艺、工序、每行显示列数、折叠状态、载具、仓位草稿和已提交状态；扫描载具码时若载具当前有在制工件且存在非禁用空仓位，触发补位提示并聚焦空仓位，占用仓位自动回填锁定，新入站只需补条码；按工件视图新增“解绑工件”（工件释放）API/UI，释放单个工件后仓位可由新条码补入，同载具其他工件保持。全量测试 `197 passed`，Edge 无头验证跨页面恢复、解绑、补位触发、非启用仓位排除和自动入站通过。

- 完成“在制与载具”空列表壳统一：按工件/按载具在加载、无数据、筛选无结果、读取失败时都保留列表卡片、视图切换、筛选栏和表头，只在表格体显示低干扰提示；按工件保留选择提示和解绑/下线按钮（禁用），按载具保留自身表头和行内解绑列；加载/失败时筛选控件禁用。全量测试 `197 passed`，Edge 无头验证空态、筛选空态、错误态、800px 无溢出和零页面级横向滚动。

## 2026-12-16 程序页面交互优化
- 工艺与资源 → 程序的程序列表：可编辑账号下程序号改为只读文本输入框，保持 `program_code` 业务标识不可变；点击该输入框仍可整行选择程序。
- 新增版本表单：版本说明移动到版本递增之后；表单拆分为配置行和文件行。manifest JSON 与程序压缩包改为统一上传卡片，支持点击/拖拽、显示文件名/类型/大小、更换和清除，同时保留原文件 input id、校验和提交逻辑。
- 已验证桌面与 700px 紧凑布局、文件拖拽及清除行为；全量测试 `197 passed`。

## 2026-12-16 新增版本表单第二轮收口
- 版本递增从单选胶囊改为标准下拉框，选项显示主版本/次版本/修订版本，值保持 `MAJOR/MINOR/PATCH`。
- 第一行调整为程序号、程序版本、版本递增、版本说明、manifest-sha256 五项；第二行放两个上传字段和新增版本按钮。
- 所有表单控件统一 36px 高；上传字段改为输入框式单行控件，桌面端最大宽度 360px，保留拖拽、文件名/大小、更换和清除。
- 桌面与 700px 响应式布局经 Edge 验证，无横向滚动；专项测试通过。

## 2026-12-17 工艺自动补齐监控设备与看板显示
- 重建 `dashboard_devices` 为单设备配置并新增 `visible`；旧表通过 schema migration 自动重建，保留原名称、开启和顺序。
- 监控设备管理仅保留工艺筛选和“全部工艺”，选择工艺自动补齐匹配设备、刷新列表；列表改用显示/隐藏，不提供移除。
- 设备与工序资源的实时归属接入看板快照、指标分组和主数据 WebSocket 失效通知；解除全部绑定后自动休眠并保留配置，重新绑定恢复偏好。
- 看板卡片按 `visible` 过滤，KPI 仍统计全部活跃监控设备；拖拽排序改走不删除休眠行的顺序接口。
- 新增测试覆盖自动补齐、显示/隐藏、解绑休眠、重绑恢复、旧表迁移和前端结构。全量测试 `200 passed`；Edge 实测工艺切换、自动添加、隐藏后 KPI/卡片数量、解绑与重绑均无浏览器报错。

## 2026-12-17 页面入口与依赖收敛

- 删除旧页面实现目录、专用测试与测试适配器、旧页面启动脚本、架构图及相关文档说明。
- 项目只保留 FastAPI 同源托管的原生 Web UI；启动脚本统一为 `scripts/start.ps1`。
- 清理锁文件与依赖，保留运行时必需的 `python-multipart` 和 `tzdata`；全量测试 `147 passed`。

## 2026-12-17 ADR 文档合并

- 正式 ADR 统一收敛到 `docs/adr/`，新增索引及 `0010–0016` 六篇当前有效决策。
- `.context/architecture.md` 重写为当前架构摘要与正式 ADR 索引，不再保存重复的 110 条内部 ADR 流水。
- 新 ADR 从 `0017` 继续编号，既有 `0002–0016` 编号保持稳定。

## 2026-12-17 文档目录重组与内容同步

- `GLOSSARY.md` 移至 `docs/GLOSSARY.md`，并更新 README、指南和上下文引用。
- `docs/` 重组为 `guides/`、`adr/`、`database/`、`protocols/`、`report-csv/`；新增 `docs/README.md` 总索引。
- 合并并删除 `system_design_framework/manual.md`，将架构图和分层原则并回 `CODEBASE_GUIDE.md`。
- 全面更新路线图、代码详解、数据库约定、设备端 API、V1.4 上传协议和 CSV 模板协议：移除旧库名与旧表描述，统一为 `data/mes.db` 及当前表结构。
- 上传格式示例路径同步改为 `docs/protocols/mesUploadTestDataFormat.json`，同步更新常量与引擎注释。
- 文档链接检查无缺失；全量测试 `147 passed`。

## 2026-12-17 文档目录收口与 ADR 长期规则

- README 目录结构移除已删除的目录，保留当前 `src/`、`data/`、`docs/`、`scripts/`、`tests/` 入口并补充 docs 分类树。
- `docs/adr/` 明确为项目正式架构决策的唯一长期来源；新增决策必须新增递增编号 ADR、同步 ADR 索引，并只在 `.context/architecture.md` 保留摘要和链接。
- 同步更新 `AGENTS.md`、`docs/adr/README.md` 与 `.context/architecture.md` 的维护规则。

## 2026-12-17 UI 与 API 路径分离

- 前端实现目录由 `src/py_server/web_ui/` 迁移为 `src/py_server/ui/`，API 继续位于 `src/py_server/api/`。
- 页面入口与静态资源统一迁至 `/ui/...`，API 路径保持 `/api/...`；`/` 和 `/ui/` 均重定向到 `/ui/dashboard/`，旧页面与 `/web/` 入口不再兼容。
- 健康检查接口统一迁至 `/api/health`，启动脚本的 API 就绪检查同步更新，旧 `/health` 不再兼容。
- 新增 `scripts/service.json`，集中配置 UI/API 共用的 IPv4 监听地址和端口；`start.ps1` 与 `stop.ps1` 统一读取并校验配置。
- 同步更新启动脚本就绪检查、页面链接、测试、README、指南与 ADR-0017；全量测试 `149 passed`。

## 2026-12-17 工艺级监控设备配置重构
- 看板顶部新增工艺下拉框并由其过滤设备卡片、工序汇总；KPI 和统计页继续使用全工艺口径。
- 监控设备管理改为独立工艺下拉框，列表仅保留设备编号、所属工序和看板隐藏/显示，移除名称编辑和“全部工艺”。
- 重建 `dashboard_devices` 为 `process_code + device_id` 工艺级配置，移除名称与独立设备开启字段；旧全局显示状态不迁移。
- 删除 `/api/device/enable` 与设备开启管理接口，保留卡片“设备控制”占位视图；解绑保留休眠配置、重绑恢复。
- 新增 ADR-0018，替代 ADR-0009；同步更新术语表、设备端 API 文档和架构说明。全量测试 `149 passed`。

## 2026-12-17 监控配置代理键与 code 快照
- 重建 `dashboard_devices` 为 `process_id + process_code + device_id + device_code`，以代理键外键关联工艺和设备，唯一约束改为 `(process_id, device_id)`。
- 外键使用 `RESTRICT`；code 快照仅在首次建立配置时写入，外部 API 继续使用工艺号和设备业务编号。
- 当前工艺级配置迁移时按业务编号匹配主数据并保留显示、顺序、时间；孤立行丢弃，更早全局状态仍不迁移。
- 新增 ADR-0019，同步更新数据库约定、架构摘要、API 笔记与 gotchas；全量测试 `150 passed`。

## 2026-12-17 设备多工位、工位治具与工位级看板
- `devices` 新增 `station_count`；`process_step_resources` 改为 `station_fixtures_json`，按设备型号 + 工位保存唯一治具型号，保存时校验设备型号存在与工位不超过最大 `station_count`。
- `dashboard_devices` 增加 `station_no` 并以 `(process_id, device_id, station_no)` 唯一；看板卡片、监控设备管理、状态、指标和失败明细改为工位粒度。
- 设备端接口加入 `stationunit`、`fixtureunit` 和治具/工位校验；`test_records` 增加 `station_no`，`unit_no` 更名为 `fixture_unit_no`，产品查询与 CSV 导出同步。
- 新增 ADR-0020，术语统一为“工位 / 治具 / 工位治具配置”；同步更新数据库约定、协议文档、指南、README 和上下文笔记。
- 修复旧库迁移中包装 Row 访问 `_mapping` 引发的真实升级异常；补充设备工位、工序资源、看板配置和测试记录迁移回归测试。全量测试 `156 passed`。
- 修复工艺配置“新增设备工位”点击无反应：移除对渲染局部变量的引用，并按当前设备型号自动选择下一个未配置工位号。
- 工位号改回普通数字输入框，并按设备工位数设置 `max`；输入超过最大值时自动限制，保存前再次校验。`devices` 与 `test_records` 改为按正式列顺序重建迁移，保留子表外键，不再用 `ADD COLUMN` 追加。全量测试 `159 passed`。
- 监控设备管理列表按设备编号升序、同一设备工位号升序显示；排序只影响管理列表，不改变看板卡片拖拽顺序。
- 工位监控视图改为按治具 `unit_count` 生成条码槽位（空槽显示空闲），卡片主体固定 264px 高度，最多显示 4 行，不足 4 行留空，超出在卡片内滚动；槽位高 63px、间距 4px，显示条码、状态（空闲/通过/失败/测试中）和对应测试时间，切换四个标签页时卡片高度不变。全量测试 `162 passed`。

## 2026-12-18 工位状态、心跳与测试生命周期
- 卡片状态拆分为工位状态（在线/离线/禁用）和条码状态（空闲/测试中/通过/失败/取消）。
- 新增工位启停状态、工位级心跳、心跳表 `(device_id, station_no)` 复合主键及旧设备心跳迁移；卡片顶部支持全局禁用/启用物理工位，心跳响应返回禁用状态。
- 新增按治具测试单元粒度的 `/api/device/test-start` 与 `/api/device/test-end`（result 1/0/-1），监控槽位只由这两个接口控制；`/api/v1/test-results` 不再修改监控状态，`check-in` 保持只读。
- 新增 `station_test_states` 持久化单元状态、`dashboard_settings` 页面可配置离线/空闲阈值，并实现“监控设置”弹窗。
- 新增 ADR-0021，更新设备端 API、数据库约定、术语表、README、指南和上下文文档；全量测试 `162 passed`。
- 看板状态徽标按状态区分颜色：工位在线青绿/离线灰/禁用深灰；条码空闲蓝灰/测试中蓝/通过绿/失败红/取消橙，已填槽位边框同步着色。

## 2026-12-18 工艺与资源设备工位启停
- 工艺与资源 → 设备列表保留“设备状态”总开关并新增“工位设置”列，使用单个“设置工位”按钮打开弹窗，在弹窗内按工位号切换启用/停用；设备停用时弹窗内开关只读并显示停用，恢复设备后还原各工位原始状态。
- `GET /api/ui/master` 的 `devices` 行补充 `station_states`；工位启停复用 `PATCH /api/ui/stations/{device_id}/{station_no}/enabled` 与 `device_station_states`，操作权限与工艺与资源编辑权限一致（admin/engineer）。
- `device_station_states` 改为完整落库：设备保存和初始化迁移按 `1..station_count` 补齐行，新工位默认启用；工位数缩小时删除越界行；迁移测试覆盖补齐、保留旧状态、越界删除和幂等。
- 同步更新数据库约定、ADR-0021、UI README、接口笔记和测试；全量测试 `165 passed`。

## 2026-12-18 fixture 命名、治具测试单元状态与进站拦截
- `device_heartbeats` 更名为 `dashboard_device_heartbeats`；`needle_beds` 更名为 `fixtures`，`needle_bed_*` 列全部更名为 `fixture_*`；`test_records.needle_bed_id` 更名为 `fixture_id`，`station_fixtures_json` 键 `needle_bed_model` 更名为 `fixture_model`。
- 新增 `fixture_testunit_states`：按 `fixture_id + fixture_unit_no` 补齐和清理测试单元状态，保存治具与初始化迁移同步；治具列表新增“设置单元”弹窗和单测 PATCH 接口。
- 设备、工位、治具、治具测试单元禁用状态只在 `/api/workpiece/check-in` 拦截，进站请求新增 `fixtureunit`；`test-start`、`test-end`、`/api/v1/test-results` 不做禁用拦截。
- 新增 ADR-0022，更新 glossary、数据库/协议/指南文档、种子、前端和回归测试；全量测试 `173 passed`。

## 2026-12-18 治具测试单元使用次数与次数上限
- `fixture_testunit_states` 新增 `usage_count`（默认 0）和 `max_usage_count`（可空，空为不限）；旧库通过重建迁移补齐约束，单元数缩小时删除越界记录，重新增加时从 0 次、不限开始。
- `/api/v1/test-results` 成功写入新整单报告后按 `fixture_id + fixture_unit_no` 增加 1 次，PASS/FAIL 均计入，一条报告只计 1 次，重复幂等上传不计；达到上限只拦截 `/api/workpiece/check-in`，不拦截 `test-start`、`test-end` 和报告上传。
- 新增上限设置与重置 API；工艺与资源治具列表汇总使用次数及达到上限单元数，“设置单元”弹窗支持显示已用/上限、配置上限（空值不限）和人工重置。
- 新增 ADR-0023，更新术语表、数据库/协议/指南/上下文文档和回归测试；全量测试 `175 passed`。

## 2026-12-18 设备/治具列表汇总状态与最高使用率
- 设备列表调整为“设备状态、工位数、启用工位数、工位设置”；治具列表调整为“治具状态、测试单元数、启用单元数、最高使用率、测试单元设置”，保留标识列、备注和操作。
- 设备/治具状态改为 `父级总开关 && 任一子项启用` 的汇总状态；父级停用或全部子项关闭时显示停用，启用数量按有效状态显示。全部子项关闭时点击启用会同时启用父级和全部子项；父级关闭但保留子项配置时只恢复父级。
- 治具最高使用率从有限上限单元中取 `usage_count / max_usage_count` 最大者，平局依次取使用次数更高、单元号更小；全部不限时取使用次数最高并显示 `usage_count / 不限`。
- 新增 ADR-0024，更新术语表、数据库约定、指南、README 和上下文记录；同步更新工艺与资源回归测试。

## 2026-12-18 看板槽位累计测试时间
- 条码槽位“测试时间”改为 `HH:MM:SS`：测试中显示当前服务端时间减开始时间，通过/失败/取消显示结束时间减开始时间，空闲显示当前服务端时间减上次结束时间；无上次结束记录时从页面加载或手动刷新基准计时。
- 看板快照增加 `generated_at_ms` 和槽位毫秒时间戳；空闲阈值过期槽位保留 `last_ended_at_ms`，WebSocket 推送只校准服务端时钟、不重置空闲基准。
- 新增 ADR-0025，更新术语表、数据库/指南/README/上下文文档和看板回归测试。

## 2026-12-18 测试结束接口服务端时间与严格字段
- `POST /api/device/test-end` 请求精简为 `device_id / stationunit / fixtureunit / barcode / result`；移除 `ended_at`、`reason` 并启用额外字段拒绝，旧请求返回 422。
- 测试结束时间固定使用 MES 收到请求时的服务端业务时间；数据库现有 `ended_at` 保留，`reason` 列保留但固定写入空字符串，不兼容旧设备字段。
- 新增 ADR-0026，更新设备端 API、术语表、数据库约定、README、代码指南和上下文记录。

## 2026-12-18 看板设备卡片 UI 与统计/失败详情口径
- 设备卡片浅色分区样式：顶部状态色条 + 状态着色头部 + 状态条 + 分段视图切换 + 条码槽按状态着色，在线/离线/禁用均不再显示状态提示行，只保留徽标与局部时间小背景框；全局刷新时保留 63px 槽位与固定 264px 卡片主体。
- 设备卡片统计视图改为“今日测试 / 一次通过 / 复测通过 / 今日失败”一行四列，并改用饼图替代条形图；失败详情改为“条码 | 失败步骤”两列列表。
- 看板顶部五张今日总览 KPI 卡片（含监控工位）全部移除，页面直接从视图页签开始；独立统计页保留原有全工艺筛选统计。
- `device_today_metrics` 改为按 `(process_code, device_code, station_no)` 聚合今日最终报告；`/fail-details` 固定今日口径并支持可选 `process_code`，失败步骤优先 `test_step`、回退 `test_item`。
- 新增 ADR-0027，更新 ADR 索引与 0018 部分更新说明、术语表与 API 笔记；新增 2 个回归测试，全量测试 `177 passed`。

## 2026-12-24 服务端日志按日期目录切分
- `logs/` 下按业务日期建 `yyyy-MM-dd` 子目录：uvicorn 访问日志写 `api.log`（成功心跳 2xx 不记录），启动/异常/应用日志写 `api.err.log`，保留最近 30 天；`api.console*.log` 仅承接进程级 stdout/stderr。
- 新增 `py_server/logging_setup.py`（`DateFolderHandler`、`HeartbeatAccessFilter`、过期日期目录清理）与 `scripts/logging.json`；`start.ps1` 传入 `--log-config` 并把重定向改到日期目录下的 console 文件。
- 访问/错误日志加入时间戳；`MES_LOG_DIR` 可覆盖日志根目录；新增 `tests/test_logging_setup.py` 5 个回归测试；全量测试 `182 passed`。

## 2026-12-24 工位/测试单元/仓位内部 0 基与界面文本 1 基
- 数据库、后端内部、UI API（路径参数与请求体）、设备协议（`stationunit`/`fixtureunit`）及前端内部状态统一改为 0 基；`station_count`/`unit_count`/`capacity` 等数量字段保持 `>=1`。
- UI 文本（表格列、卡片“工位 N / 单元 N / 仓位 N”、输入框显示、toast、中文业务提示）、产品查询导出与 CSV 模板 `<station_no>`/`<fixture_unit_no>` 占位符显示内部值 `+1`；工位号输入框范围 `1..limit`，存入 draft 时 `-1`；协议字段名报错保留原始协议值。
- 新增 `schema_migration_repo.ensure_zero_based_numbering()`：用 `PRAGMA user_version`（版本 1）一次性重建并平移 8 张编号表（`>0` 减 1，`NULL`/`0` 不变）及 `station_fixtures_json`，legacy `device_heartbeats` 在心跳迁移中单独减 1 后 `INSERT OR IGNORE` 合并。
- 同步种子 JSON、协议示例、前端 0 基防误判检查与测试断言；新增 ADR-0028 并更新 GLOSSARY、数据库/协议/CSV 文档与 `.context` 笔记。全量测试 `183 passed`。


## 2026-12-24 设备工位卡片移除禁用提示行
- 设备工位卡片移除「• 工位已禁用」常驻提示文案及空的 `.device-card__statusline`/`.device-card__timer`/`.device-card__hint` 容器和样式；在线、离线、禁用三种状态均只保留顶部状态徽标与「启用/禁用」按钮，点击后的 toast 提示保留。
- 新增 `STATION_STATUS_LABELS` 仅用于状态徽标文案；回归测试补充「工位已禁用」与 `.device-card__statusline` 不存在的断言，全量测试 `183 passed`。


## 2026-12-25 设备端治具码查询接口
- 新增 `GET /api/fixture/code`（query 参数 `fixture_number`）及 `services/fixtures.py`、`repositories/master_data_repo.find_fixtures_by_number()`、`api/schemas_fixture.py`、`api/routers/device/fixture.py`，路由已注册到 FastAPI。
- 接口按统一业务信封返回完整治具主数据和测试单元状态；删除/未找到 404、重复识别编号 409、禁用治具仍返回、参数空 422、内部异常 500；`fixture_number` 不加数据库唯一约束。
- 新增 `tests/test_device_fixture_lookup.py` 7 个测试；同步更新设备端 API 文档、GLOSSARY、README 和 `.context/api_notes.md`。全量测试 `190 passed`。


## 2026-12-25 设备端 API 统一业务响应信封
- 新增 `src/py_server/api/device_response.py`，统一构造 `{success, code, message, data}` 信封并映射 `ServiceError`；所有设备端 JSON 路由改为统一响应，`/programs/{filename}` 保持二进制下载例外。
- 业务失败统一 HTTP 200 + `success=false`，参数格式错误 422，内部异常 HTTP 500 + `code="500"`；`test-results` 内部异常同步改为 HTTP 500/code 500；开放性变量设备接口改为新信封，页面 `unwrap()` 兼容页面接口旧格式。
- 新增 ADR-0029 并更新 ADR 索引、`docs/protocols/设备端API文档.md` 通用约定及各接口示例、`MES上传接口文档.md`、README 和架构摘要；新增 `tests/test_device_api_envelope.py` 3 个回归测试并更新既有接口测试。全量测试 `193 passed`。


## 2026-12-25 测试结果字段 INTEGER 编码
- `test_records.result`/`is_final_report`、`test_record_details.test_result`、`flow_product_overview.last_test_result` 改为 INTEGER `1/0`；`is_final_report` 默认 0，所有结果列加 `IN (0,1)` 约束。
- 上传协议 `result`/`isfinalreport`/`TestResult` 改为 StrictInt 强制 `1/0`；旧字符串拒绝，整数越界业务失败；应用层、看板聚合、工位失败明细、上游可信 PASS 判断、产品查询/筛选和种子数据统一使用整数结果，工件/流转状态枚举保持文本。
- UI 产品查询格式化 `1/0` 为原有文字；CSV 模板继续用 `bool:` 映射文字。新增 `ensure_test_result_integer_fields` 启动迁移及旧文本转换逻辑，覆盖 `test_records`、`test_record_details`、`flow_product_overview`。
- 新增 ADR-0030，更新设备端 API/上传接口/数据库/CSV/README/代码指南及 `.context` 文档；补充迁移与协议/查询回归测试。全量测试 `203 passed`。

## 2026-12-26 治具支持从原有模板新建
- 工艺与资源治具页新增“从原有模板中新建”：模板下拉只显示 `fixture_code`，包含全部未删除治具并默认“空白新增”。
- 选择治具模板后清空 `fixture_code` 与 `fixture_number`，预填 `fixture_name`、`fixture_model`、`unit_count`、`remark`；新治具及测试单元仍按默认启用、使用次数 0、上限不限创建。
- 抽离 `_applyCreateTemplate()`：切回“空白新增”会重置表单默认值，统一作用于工序/组件/设备/治具/载具；更新治具创建提示与 `docs/GLOSSARY.md` 的“资源模板”术语。
- 补充 `tests/test_web_process_resources.py` 回归断言；全量测试 `204 passed`，Edge 无头验证模板下拉、预填、清空重置与按模板创建治具通过。

## 2026-12-26 设备/治具创建表单精简与桌面单行
- `renderCreateField()` 排除 `enabled-count`：新增设备/治具不再渲染“启用工位数/启用单元数”输入框；列表汇总列和“设置工位/设置单元”弹窗保留。
- 创建表单增加 `resource-create-form--<key>` 修饰类；`@media (min-width: 1366px)` 下新增设备（7 个控件）与新增治具（8 个控件）单行展示，<1366px 回退自适应换行；创建提示文案保持不变。
- 新建父级与全部工位/测试单元默认启用、模板新建不复制模板子项停用状态均沿用现有后端语义（`sync_device_stations` / `sync_fixture_testunits` 新增行 `enabled=1`）；补充页面源码断言测试。
- 全量测试 `205 passed`；Edge 无头验证 1920/1440/1366 单行、1280 换行、760/390 无横向溢出；停用模板工位/测试单元后新建设备/治具子项仍全部启用。

## 2026-12-28 程序计划主数据与程序页维护
- 新增 `program_plans` 表（`program_version_id` 外键、`program_plan_name`、`deleted`、`UNIQUE(program_version_id, program_plan_name)`）；`engine.py` 建表、`SOFT_DELETE_TABLES` 与演示清库顺序同步；旧库由 `create_all` 自动补建，旧数据不回填。
- 新增仓储及 UI 接口：`list_program_plans`、`add_program_plan`、`delete_program_plan`；`POST /api/ui/program-versions/{version_id}/plans`、`DELETE /api/ui/program-versions/{version_id}/plans/{plan_id}`；`/api/ui/master` 返回 `program_plans`。
- 程序页每个程序版本行新增 `程序计划设置（N）` 按钮与弹窗（列表、逐行删除、新增输入框、即时保存、无改名/无启停、只读不显示）；名称去空格、非空、同版本唯一；删除为软删除，同名重新添加恢复原记录。
- 术语采用“程序计划”（`docs/GLOSSARY.md` 已更新，`_Avoid_`：子程序、测试计划、测序计划、程序方案名、方案）；新增 ADR-0031 并更新 ADR 索引、工艺配置数据库约定、CODEBASE_GUIDE、README。
- 新增 `tests/test_program_plans.py`（4 个测试）与程序页弹窗源码断言；全量 pytest `210 passed`。
- 未做（留待后续）：上传协议改造（`programcode`/`programversion`/`programplanname` 严格必填）、`test_records` 程序六字段与去 `program_name`、CSV/查询适配、`processes.component_no` 类型修复、跨组件复用校验。

## 2026-12-28 工艺资源重构（工艺 → 工序 → 设备型号 → 组件程序绑定）
- 新增四张关系表与 `process_routes.remark`，完成建表/旧库迁移、仓储保存恢复、组件可用工艺反推、程序计划引用删除校验。
- 工作台/手动入站/设备进站/测试结果上传与看板设备工位匹配全部改为新关系；`processes.component_no` 与 `process_step_resources` 保留但不再参与业务。
- 工艺页改造为按工序维护允许载具、设备型号、工位治具和组件程序绑定；新增组件各工序绑定完整性展示，程序计划按程序/版本联动并只显示有效项。
- 更新术语表、ADR-0033、ADR 索引、工艺配置数据库约定、CODEBASE_GUIDE、README、协议/流转/报告数据库文档；新增工艺资源重构回归测试。全量 pytest `220 passed`，`node --check` 通过。

- 最终验证补齐：组件/工艺改名保持代理键绑定的回归测试通过；全量 `.venv\Scripts\python.exe -m pytest` 使用默认 6 个 worker，结果 `221 passed`；修改后的 4 个 JS 文件 `node --check` 全部通过；Kettu 浏览器实测工艺详情、可用性表、设备型号/工位/绑定新增及 `POST /api/ui/master/process_step_configuration` 保存成功。

## 2026-12-28 程序版本 .7z 上传与服务端程序清单
- 程序版本上传改为仅接受 `.7z`，原始压缩包原样保存到 `data/programs`，命名 `{program_code}_{program_name}_{program_version}.7z`，`program_versions.sha256` 保存压缩包 SHA-256。
- 新增纯标准库 `src/py_server/domain/program_manifest.py`（忽略根目录 `manifest-sha256.json`、相对路径 `/`、大写文件 SHA-256、Python 默认 `sorted()`、`path:sha256` 以 `\n` 连接、UTF-8 再 SHA-256 并大写）；上传时用 `py7zr` 在临时目录解压并按单文件 <=200MB、总大小 <=500MB、文件数 <=2000 校验，拒绝 `..`/绝对路径/盘符/符号链接/特殊成员。
- `program_versions` 新增 `manifest_json`，启动迁移 `ensure_program_fields()` 兼容旧库并保持旧数据 `NULL`（不回填旧 `manifest_hash`）；写入完整清单结果 `{fileCount, manifestHash, files}`。
- `GET /api/program` 的 `data` 增加 `manifest`（旧版本或无清单为 `null`）并保留 `manifest_hash`；新增 `GET /api/ui/program-versions/{id}/manifest`；`/api/ui/master` 仅暴露 `file_count`，不携带完整清单。
- 程序页移除 manifest-sha256 输入框与 JSON 上传卡片，上传只接受 `.7z`，版本表新增文件数列与“查看清单”弹窗，页面提示“进入程序文件夹后全选压缩”；保留现有程序计划弹窗与视觉风格。
- 删除旧 `scripts/sha256-generator/sha256-generator.ps1` 与旧示例清单，新增 Python `generate_manifest.py` / `verify_manifest.py` 复用同一算法；新增 ADR-0032 并将 ADR-0007 标记为被替代，同步术语表、数据库约定、代码指南、设备协议、README 与 `.context` 记录。
- 验证：相关专项测试通过；全量 `.\.venv\Scripts\python.exe -m pytest`（默认 6 worker）`220 passed`（28.47s）。

## 2026-12-28 合并程序上传与工艺资源重构
- 合并程序版本 `.7z` 上传/服务端 manifest 与工艺资源四层重构两个子任务，解决 README、ADR 索引、数据库约定、`.context`、`master_data_repo.py` 与样式表冲突。
- 将工艺资源回归测试中的程序版本发布改为 `.7z` 上传并移除旧 `manifest_hash` 字段；同步主工作区 `.venv` 的 `py7zr` 依赖。
- 合并后全量 `.venv\Scripts\python.exe -m pytest`（默认 6 worker）通过：`231 passed`；修改的 JS 文件 `node --check` 全部通过。

## 2026-12-28 启动失败修复：程序版本迁移外键
- 修复 `ensure_program_fields()` 在事务内重命名 `program_versions` 导致 `test_records`/`program_plans` 外键指向 `program_versions_old_order` 的问题；改为在关闭外键且开启 `legacy_alter_table` 的 SQLite 重建会话中执行。
- 新增 `repair_dangling_program_version_refs()` 并在 `db.init_db()` 中调用，自动修复已损坏的旧库；新增迁移与修复回归测试。
- 已对当前 `data/mes.db` 执行迁移，`PRAGMA foreign_key_check` 为空；`scripts/start.ps1` 启动成功，API/UI 均 ready；全量 pytest `233 passed`。

## 2026-12-28 文档全量对齐与 CSV 模板一致性
- 以当前 `engine.py`、统一库与现有运行时为准，审计并修正项目入口、数据库约定、设备协议、代码指南、术语表和 `.context` 记录；明确 `processes.component_no` 与 `process_step_resources` 为兼容废弃结构，补齐四层工艺、程序计划、程序清单、工作台可用工艺反推及看板启停/显示边界。
- 两个报告 CSV 模板改为同一口径：补齐 `station_no`，将无效 `<unit_no>` 改为 `<fixture_unit_no>`，保留 `program_name` / `program_version`，不引入尚未落库的程序六字段；转换协议示例、可用字段与模板保持一致。
- 验证：两个模板字节一致且占位符全部映射到当前字段，`report_csv_export.render_csv` 成功展开明细；相关测试 24 passed；全量默认 6 worker 测试 233 passed。
## 2026-12-28 程序版本历史列表与程序计划列表收口
- 程序版本历史列调整为“版本 / 压缩包SHA256 / 源文件SHA256 / 状态 / 下载 / 程序计划设置 / 备注 / 删除”，移除文件数列；表格表头和所有单元格水平、垂直居中。
- 压缩包 SHA256 改为限定宽度只读文本框，显示 16 位前缀 + `…` 并在 `title` 保留完整值；源文件 SHA256 只显示“SHA清单”按钮，清单弹窗展示完整 `manifestHash` 与逐文件路径/完整 SHA256，SHA256 不换行，窄屏在弹窗内部横向滚动，页面不横向溢出。
- `version_description` 在程序页文案统一显示为“备注”，保存按钮同步改为“保存备注”；数据库字段和 PATCH 接口保持不变。
- 新增 `PATCH /api/ui/program-versions/{version_id}/plans/{plan_id}`：原记录改名并保留 `program_plans.id`，已绑定组件程序引用的计划可改名，删除仍受绑定引用拦截；程序计划弹窗改为纵向列表，每行可修改保存/删除，底部新增；新增 ADR-0034 并同步 ADR-0031/README/数据库约定/CODEBASE_GUIDE/`.context`。
- 验证：相关专项测试 41 passed；全量 `.\.venv\Scripts\python.exe -m pytest`（默认 6 worker）235 passed；JS `node --check` 通过；Kettu 浏览器实测桌面与 390px 移动端页面无横向溢出、清单弹窗局部横向滚动、计划改名保存成功。

## 2026-12-28 工艺页交互修正
- 已先将 `kettu/main` 快进同步到 `main`（7ac58c8，含程序上传 7z/manifest 与程序计划改名改造）。
- 新增工艺表单移除专用四列/备注跨列规则，复用新增工序的 `auto-fit` 表单布局；宽屏下模板、工艺号、工艺名称、备注和新增按钮同一行。
- 组件可用工艺判断只展示当前工艺草稿中至少出现一条组件程序绑定的组件；包含停用组件、缺工序组件和新增中的草稿，完全无绑定时显示空状态。
- 允许载具型号移动到工序切换按钮下方，改为紧凑摘要 + `选择载具型号` 弹窗勾选；全部不选仍表示不使用载具。
- 工位治具与组件程序绑定新增行统一 36px 控件高度，并和删除按钮底部对齐。
- 更新 README、工艺配置数据库约定、CODEBASE_GUIDE、UI README 和前端断言；Kettu 浏览器实测 1280 宽屏新增工艺同排、可用性表仅显示已配置组件、载具弹窗保存与行底对齐均通过。
- 全量 `.venv\Scripts\python.exe -m pytest` 使用默认 6 workers：`235 passed`；修改的 JS `node --check` 与 Python `compileall` 通过。

## 2026-12-28 六程序字段改造
- `test_records` 落地六程序字段模型；新增幂等迁移 `ensure_test_record_program_fields()`（ALTER TABLE 补列，不回填）。
- 上传协议 V1.4：删除 `programname`，新增 `programcode`/`programplanname`，保留 `programversion`；schema `extra="forbid"`；`/` 组合规则按文档执行；服务端反查写内部 ID + 业务快照，不校验工序绑定。
- 产品查询/CSV/文档同步：模板改 `program_code`/`program_version`/`program_plan_name`，两个模板一致；页面显示程序号/程序版本/程序计划，旧数据按 `/` 显示。
- 验证：全量 pytest 251 passed（6 worker）；`node --check` 通过；合并到 main 后由父会话复核。

## 2026-12-28 物理删除旧工序资源宽表
- 移除 `engine.py` 中的 `process_step_resources` 模型定义、相关旧迁移和种子清理引用。
- 新增 `drop_legacy_process_step_resources()` 并在 `db.init_db()` 启动迁移早期执行 `DROP TABLE`；旧数据不迁移、不回填。
- 更新测试、数据库约定、代码指南、ADR-0035 和 `.context`；当前 `data/mes.db` 已确认不再存在 `process_step_resources`。
- 全量 pytest `250 passed`；node/compile 检查通过。

## 2026-12-28 测试报告幂等键改为 barcode|devicecode|testexecutetime
- `upload_test_result_v1.py` 幂等键去掉 `testlongtime`，改为 `barcode|devicecode|testexecutetime`；落库仍是 `test_no`，响应语义不变。
- 新增 ADR-0036；ADR-0005 标记被替代；ADR-0020 仅注明幂等键由 0036 更新。
- 同步数据库约定、MES 上传协议、设备端 API、README 与 `.context`。
- tests/test_upload_v1.py 新增 6 个幂等键测试（新格式、testlongtime 不同判重、明细/程序不同判重、barcode/device/time 不同可成功、stationunit 不同判重、旧 test_no 不回填）。
- 验证：test_upload_v1 + test_acceptance 41 passed；全量 pytest 待本条记录后执行。

## 2026-12-29 测试报告/工件流转查询修复
- 测试报告与工件流转无条件默认最近 50 条，分别按 `test_execute_time DESC, id DESC` 与 `updated_at DESC, id DESC` 排序；任一筛选/快速搜索覆盖整库并返回全部匹配，显式 `limit` 继续生效。
- 快速搜索支持中文表头/raw 字段别名、结果显示值/数据库原值、数组展示文本，以及工位/治具单元/仓位的中文 1 基与 raw 0 基隔离语义；未知字段与非法表达式返回 400。
- 报告/流转筛选项改为全库去重接口；flow 新增 `/api/ui/product/flow-filter-options`，前端下拉不再从当前结果推导。
- 新增报告/流转 >50 条、早期记录命中、AND 组合、排序、值转换、筛选项和前端提示/请求断言测试；完整 pytest（默认 6 worker）261 passed，修改 JS `node --check` 通过。

## 2026-12-29 统计页明细表 10 行滚动展示
- `renderDataTable` 新增可选 `maxVisibleRows`（默认 0 不限制）；统计页 `_renderDetailTable` 的 6 个详情钻取表统一传入 10，表体固定最多约 10 行高度并在内部纵向滚动，表头 sticky，滚动容器可键盘聚焦。
- 仅限制前端可见区域，不修改统计接口返回范围、表格搜索和 CSV 导出；超过 10 行的记录通过滚轮在表体内查看。
- 同步 `docs/GLOSSARY.md` 新增“统计页 / 不良数量 / 不良数量明细”术语；新增统计页详情表源码断言测试。全量 pytest 262 passed，修改 JS `node --check` 通过。

## 2026-12-29 功能模块化与可配置校验/动作首批垂直切片
- 新增纯领域功能模块注册表与作用域解析：能力模块只有 global；校验/动作支持 global/process/step；优先级工序 > 工艺 > 全局 > 默认；依赖递归强制关闭；首批只注册 15 个真实实现模块，其余在 ADR-0037 列为后续接入点。
- 新增 `feature_module_settings`、`feature_module_audit_logs`、`user_sessions`；覆盖写入与审计同事务；配置读取按请求即时解析。新增服务端会话 token（仅存 SHA-256），功能模块写接口校验存在/启用/role=admin，前端 API 自动携带 Bearer。
- 新增 `/ui/feature-modules/` 页面与基础配置导航；支持作用域选择、生效值/来源/依赖展示、父模块关闭置灰、管理员即时保存、审计历史；工程师只读、操作员入口隐藏；现有页面/导航按能力隐藏或置灰。
- 上传报告重构：整单 `payload.result` 驱动 PASS/FAIL/锁定/流转推进，明细只记录；报告、明细、治具计量与已启用流转动作同事务，动作失败整单回滚；移除逐明细 `report_one` 调用；flow 关闭时报告仍可写、`workpiece_id` 为 NULL、不读写 `flow_*` 且不要求流程路线；`test_records.workpiece_id` 增加幂等可空迁移。
- 治具计量与进站拆分：`fixture_usage.track` 只依赖 `test_report`（独立于 flow）；`checkin.flow_route` / `checkin.fixture_usage_limit` 独立且支持 flow/track 依赖强制关闭；两项全关时格式校验后放行，保持只读。
- 程序与下载：`program_manage` / `program_download` 能力门禁；`/api/program` 新参数、`program_code/program_plan_name` 响应、移除 `last_pull_at`、绑定解析顺序与无匹配/多匹配错误；文件下载仅允许未删除且启用版本；报告程序三项校验按默认/启用/绑定模块接入；`/api/program/status` 保持兼容成功。
- 文档同步：新增 ADR-0037 与 `docs/database/功能模块配置数据库约定.md`，更新 GLOSSARY、设备端 API、上传接口、数据库约定、README、CODEBASE_GUIDE、PROJECT_ONBOARDING 和 `.context` 相关条目；未执行 `/sync-save`。
- 验证：完整 pytest 默认 6 worker `293 passed`；修改/新增 JS `node --check` 通过；Python 修改文件 `py_compile` 通过；Kettu 浏览器在临时数据库上检查功能模块页渲染、管理员登录、flow 关闭后依赖项/导航置灰与审计记录刷新，控制台无错误；未修改运行中的 `data/mes.db`，未 commit/push。

## 2026-12-29 父会话复核修正
- 恢复历史补传保护：同条码本次 `testexecutetime` 解析后早于已有最新 `test_execute_time` 时，仍写入报告/明细、累计治具使用次数并计入统计，但跳过 `_apply_flow_actions`，不覆盖当前 workpiece_status/is_locked/flow_product_overview/route log/active product；时间比较使用解析后的 datetime，支持未补零日期字符串；历史补传不创建新的 flow 工件，仅复用已有工件关联。
- 补齐 `test_report` 全链路门控：产品查询的 report-index/report-csv/templates、report-csv、report-details、report-traycodes、report-filter-options、report-query，以及看板 statistics/statistics/options 后端接口均返回明确 403；flow 关闭时 workpieces/workpiece detail/history/route 等流程查询接口也返回 403。
- 前端门控：产品查询报告页签、流程详情测试履历页签、看板统计页签绑定 `test_report`；报告关闭时自动落到可用页签且不请求 report-index/templates/csv，flow 与 test_report 都关闭时显示不可用状态且不发起请求；看板统计关闭时回到设备页且不调用 statistics.ensureLoaded()。
- 更新 `test_report` 模块描述、ADR-0037、GLOSSARY、API notes、architecture、gotchas、数据库/协议/README 指南；`tests/test_database_split.py` docstring 按父会话语义修正为 34 张表。
- 验证：完整 pytest 默认 6 worker `296 passed`；Python `py_compile` 36 个文件通过；UI JS `node --check` 32 个文件通过；未修改运行中的 `data/mes.db`，未 commit/push，未执行 `/sync-save`。

- 2026-12-29: 工位操作台在制/载具/解锁列表统一为勾选框多选，新增全选（全选与批量操作只作用于当前筛选结果，切换筛选清空不在筛选内的选中项）；在制批量按行状态分流解绑/下线，失败继续并汇总提示。

- 2026-12-29: 工位操作台新增批量端点（unlock/release/downline/tray-unbind 各自 /batch，单次上限 500、逐条独立事务、失败继续并汇总 results）；前端批量操作改为单次请求；工位操作台三个列表统一固定约 11 行滚动（header 37px + row 39px × 11）。

- 2026-12-29: 修复 active.js _pruneState 引用未定义 filteredRows 导致在制列表报错；前端批量操作（解锁/解绑/下线/载具解绑）改为 chunkList 按 500 条自动分片顺序请求，服务端单批上限保持 500。

- 2026-12-29: /ui/ 静态资源与页面 HTML 统一 Cache-Control: no-cache（NoCacheStaticFiles + ui_page_response）；工位操作台批量操作分片执行时显示进度（解锁中/处理中/解绑中 已完成 x / 总数）。

- 2026-12-29: 性能优化：list_active 重写（设备映射一次查询消灭 N+1、筛选下推 SQL 保持子串包含/空载具语义）+ 三个 flow 查询索引（幂等迁移 ensure_flow_query_indexes）+ 工位操作台勾选/全选改局部 DOM 更新。主库实测：barcode 筛选 0.78s→0.003s，全量 0.78s→0.21s；单个解锁从秒级降至毫秒级。

- 2026-12-29: 解锁路径第二热点修复：get_overview_by_barcode 快路径（等值查询 + 最新日志 LIMIT 1），字段派生提取为 _assemble_overview_item 与全量路径共用（改派生逻辑必须走这一处）；新增索引 flow_product_route_logs.workpiece_id。主库实测 0.284s→0.002s；批量解锁单片 500 条从 3 分钟降至秒级。uvicorn 访问日志在响应完成时才写，长时间请求期间日志无输出不代表未到后端。

- 2026-12-29: 文档同步完成——新建 ADR-0038（批量操作语义 + 流转查询快路径纪律 + 方言点 + 索引清单）；产品流转数据库约定补索引章节；设备端API文档排除清单补批量端点；CODEBASE_GUIDE 补 8.7 小节；CSV 协议与测试报告数据库约定对齐当前 test_records 实际 schema（补全字段清单、test_no 幂等键说明、program_name 废弃标注）。

- 2026-12-29: 上传报告在制写入改为动作开关门控（用户反馈三开关全关仍进在制）；新增 5 个门控回归用例，全量 320 passed，合并推送 1416789（由功能模块化子会话实现）。

- 2026-12-29: 测试数据看板 UI 优化：dashboard-tabs-bar 按 query-tabs-bar 改 sticky 置顶（整条栏含全屏按钮），按键样式对齐产品查询（128px/700/#f1f5f9）；设备卡片失败详情只取最近 7 条（limit:7 + 渲染截断）。全量 320 passed，合并推送 c7044d2。

## 2026-12-30 统计页自定义时间区间精确到分钟 + 小时趋势横轴
- 统计页起止控件改为 `datetime-local step=60`，快捷预设填完整日期时间（今日/昨日 00:00–23:59，近7天/近30天截止今日 23:59），自定义保留用户输入；meta 展示 `YYYY-MM-DD HH:mm`。
- 统计接口新增 `start`/`end`，保留旧 date 参数兼容；新增 `trend_granularity`，≤24 个自然整点小时桶时返回补零 `hourly` 序列（跨日标签带日期），否则 `hourly=[]`；无数据保持空态。生产总览趋势图按粒度切换，详情趋势继续使用 `daily`。
- 新增分钟闭区间、start==end、倒置/非法格式 400、旧参数整天 24 桶、部分首尾小时、跨日标签、>24 桶天模式、无数据空态及前端静态断言测试；全量 pytest 325 passed，`node --check` 修改 JS 通过；未 commit/push，未执行 /sync-save。

## 2026-12-30 统计页四张钻取趋势图统一小时/天粒度
- 后端 `devices[]` 新增 `hourly`：小时模式按与全局一致的自然整点桶聚合补零，天模式或该设备无数据为 `[]`；`products[]` 不新增。
- 前端总生产/合格/不良详情单线图按 `trend_granularity` 复用全局 `stats.hourly`/`stats.daily`；设备多线图按粒度切换 `device.hourly`/`device.daily`，统一 labels 对齐并缺值补 0。4 张趋势图标题/副标题/设备空态随粒度切换；KPI 与明细表仍按天口径。
- 新增/补充 `devices[].hourly` 补零、跨日标签、天模式空数组和前端静态断言测试；全量 pytest 325 passed，`node --check src/py_server/ui/dashboard/statistics.js` 通过。
- 已按脚本重启 8000 服务并实测：今天 00:00–23:59 返回 200、`trend_granularity=hour`、`hourly` 24 桶（00:00–23:00），设备小时桶数量如 24,0,0,0,0；跨两天 48 桶返回 `day`、`hourly=[]`。未 commit/push，未执行 /sync-save。

## 2026-12-30 产品查询测试记录明细改为弹窗查看
- 测试报告查询与工件流转→测试履历两处的页面内联测试记录明细表替换为“查看测试记录明细”按钮（`report-details-button` / `flow-history-details-button`），页内保留记录总览与 CSV 模板工具栏。
- 明细改为点击按钮才请求 `/api/ui/product/report-details`，在弹窗中只展示明细表（含搜索/条数/下载 CSV）；标题 `测试记录明细 · <工件条码> · 工序 <step_no>`；加载/失败态在弹窗内显示。
- `common.js` 新增 `openDetailsModal`；`shared/theme.css` 新增 `modal--detail`（宽屏 min(1280px,100%)、≤640px 近全屏、表区内部滚动、表头 sticky）；移除选中行预取明细及相关状态。
- 全量 pytest 326 passed（6 worker）；worker 另用无头 Edge 做弹窗/按需请求/搜索/空态/失败态/sticky/390px 窄屏冒烟。未 commit/push，未执行 /sync-save。

## 2026-12-30 修复测试报告查询记录总览与 CSV 工具栏间距
- `product-query.css` 新增 `.detail-section { display: grid; grid-template-columns: minmax(0,1fr); gap: 12px; }`（与测试履历面板 `.history-record-panel` 一致），删除 `.detail-section .detail-actions { margin-top: 10px; }`，记录总览标题/信息卡片/CSV 工具栏/查看测试记录明细按钮统一 12px 间距。
- 仅改测试报告查询 `#report-detail-card` 内部；全量 pytest 326 passed。已提交 `b3a7a7f` 并 fast-forward 到 main（未 push，main ahead origin/main 2）。

## 2026-12-30 设备端首次入站 API

- 新增 `POST /api/workpiece/inbound`（`api/routers/device/workpiece_inbound.py`、`api/schemas_workpiece_inbound.py`、`services/workbench.py::device_inbound`），支持载具有 `/` 仓位占位、载荷严格相等、设备端首次入站 409、条码任意在制 409、无载具任意长度、`flow` 门控、统一信封与整单事务回滚。
- 更新 `docs/protocols/设备端API文档.md`：总览、6.2 接口章节、业务码 403、推荐调用顺序与工位补位关系。
- 新增 `tests/test_workpiece_inbound_api.py`（20 个用例）；全量 pytest 6 worker 结果为 346 passed。未 commit/push，未执行 /sync-save。

## 2026-12-30 设备端在制工件上下文只读 API
- 新增 `GET /api/workpiece/context`：`barcode` 与 `traycode` 二选一，受 `flow` 门控；成功返回 `traycode/componentcode/processcode/stepon/barcodes`，业务失败 HTTP 200 信封（400/403/404/409），内部异常 HTTP 500 信封。
- 服务层仅调用 `active_product_repo.list_active` 读取；按载具查询校验多行型号/工艺/当前工序一致，并按 `tray_slot`、条码确定性排序；接口无写入、无 dashboard notify。
- 新增 `tests/test_workpiece_context_api.py` 覆盖成功、排序、不一致、未找到、参数校验、flow 关闭、只读、无载具与内部异常；同步设备端 API 文档。全量 pytest 342 passed。

## 2026-12-30 进站校验拆分与 check-in 程序字段
- 删除 `checkin.flow_route` 总开关，新增 `checkin.product_route`、`device_station`、`fixture`、`tray`、`interlock` 与三个 `checkin.program.*`；保留 `checkin.fixture_usage_limit` 的原依赖。应用层按固定顺序执行显式校验单元并 fail-fast，所有路径只读；成功响应始终返回 `_discover_context` 的 `processcode`/`stepon`。
- `POST /api/workpiece/check-in` 新增可选 `programcode`/`programversion`/`programplanname`，缺省、空串、null 按 `/`；`checkin.program.registered`/`enabled`/`binding_match` 独立于上传侧 `program.report.*`，并分别校验存在/从属、启用/未删除、组件程序绑定。
- 新增幂等启动迁移 `migrate_checkin_flow_route_settings()`：把旧总开关覆盖复制到五个基础模块同作用域配置，沿用原值/时间/操作人，已有目标配置不覆盖。
- 文档新增 ADR-0039 并同步索引、设备端 API、CODEBASE_GUIDE、数据库约定及 `.context`；测试更新旧模块断言并新增 `tests/test_checkin_validation_split.py`。验证：`.venv\Scripts\python.exe -m pytest` 默认 6 worker，`375 passed`。

## 2026-12-30 pytest 提速（worker 级模板库）
- `tests/conftest.py`：每个 xdist worker 仅建一次模板库（`blank`/`master`/`demo`/`bench`/`checkin`），每个测试复制模板 sqlite DB（+ programs 目录）到独立 `tmp_path`（仍每测试独立 DB）；`test_checkin_validation_split`、`test_feature_modules_checkin`、`test_workpiece_check_in` 的 `_seed_resources` 全部改走 `checkin` 模板（新增 `checkin_seeded` fixture）。
- 全量 `375 passed`：C: 工作树 pytest ~21–22s（墙钟 ~22–23s），main（E:）~29–30.5s（墙钟 ~30.6–34.5s）；优化前 ~63s。AGENTS.md 的 pytest 耗时基线已更新。
- 相关提交：ed29e79（模板库）、8ed34d6（进站测试模板化）、3fa52f4（入站 API）、34e64f9（context API）、a8517c5（进站校验拆分+程序字段）、80d7a76（合并）；737bcce 为更早的 context 合并。

## 2026-12-30 设备端 context API 迭代（双参 / `/` 跳过 / 整盘条码）
- `GET /api/workpiece/context`：`barcode` 与 `traycode` 可只传一个或都传；都传时以 `barcode` 为主并校验在制绑定 `traycode` 一致（不一致 409；barcode 无在制 404）。
- 参数缺省或传 `/` = 不检查该参数；显式空字符串/全空白 → 400；两者都不检查 → 400。
- `barcodes` 返回：在制有载具时返回该载具全部在制条码（按 `tray_slot` 排序→条码）；无载具返回 `[该条码]`。
- 相关提交：35ee134、740b182、7be0c88、9c56d9f；全量 390 passed。

## 2026-12-31 数据库自动备份 + 统计页改版

### SQLite 定期备份（e5fd6c0）
- 新增 `src/py_server/backup.py`（`python -m py_server.backup`）：SQLite 在线备份 API 生成一致快照；日级 `data/backups/mes-YYYYMMDD-HHmmss.db` 滚动保留 30 天（`MES_BACKUP_KEEP_DAYS`）；月级 `data/backups/monthly/YYYY-MM/`（`mes.db` + `programs/` + `db_to_csv_template/`）当月首次备份时创建、永久保留；`PRAGMA quick_check`；日志 `logs/<date>/backup.log`；失败非 0 退出；`MES_BACKUP_DIR` 可配。
- 脚本：`scripts/backup.ps1`（薄封装，无定时）、`scripts/backup-task.ps1`（`-Action install|enable|disable|remove|status`，`-At` 默认 02:00，`StartWhenAvailable`）；文档 `docs/guides/BACKUP.md`；测试 `tests/test_backup.py`。每日 02:00 计划任务需要手动执行 `scripts/backup-task.ps1 -Action install` 才生效。
- 统计页改版（475652a + 6e29780）：总览 KPI 去掉“合格率/目标 98%”卡；合格/不良数量卡加独立醒目“合格率/不合格率”行（19px，与备注分离；产量 0 显示 `--`）；总览 KPI 3 列铺满（`stats-kpi-grid--3`，详情页仍 4 列）；总生产/合格/不良三个详情页图表行改 3 列（`detail-chart-grid--3`）并新增“各设备(工位)占…比率”饼图；`renderPieChart`/`renderHorizontalBar` 过滤值 ≤ 0 的项（折线图保留 0 点）；新增工位级/设备级切换（页头右侧“统计维度”，短标签 设备/工位）：`GET /api/ui/dashboard/statistics` 增加 `unit=device|station`、`station_no`，响应新增 `stations`/`failure_by_station`/`station_production_rows`、`failure_records[].station_no`，`/statistics/options` 新增 `stations`；新增 `tests/test_dashboard_statistics_units.py`、更新 `tests/test_web_dashboard.py`；全量 404 passed。

## 2026-12-31 统计页信息架构与不良多维分析
- 统计页总览收敛为 3 张 KPI 与 2 个构成分组：生产构成仅保留跟随全局设备/工位维度的产量排行柱图；不良构成展示按失败步骤计数的 TOP 8 原因。
- 详情收敛为 3 个父页：总生产数、合格数量、不良数量，均使用内置子页签；生产/合格明细为设备或工位 × 产品型号聚合表，不良详情保留失败记录并明确区分不良最终报告数与失败步骤次数。
- 不良数量详情页签最终为 总览 / 按不良原因 / 多维分析 / 不良记录；按不良原因只保留全局原因排行、占比和表格；原按设备/工位与按产品型号页签合并为多维分析。
- 多维分析新增 `POST /api/ui/dashboard/statistics/multidim`：支持组件/产品型号、设备、工位、治具、治具测试单元、程序六维任意组合；同维多值 OR、跨维 AND；程序按 `program_code + program_version`，工位按设备+工位、治具单元按治具+单元唯一标识；缺失值按未记录分组；只展示实际组合，图表 TOP 10 + 其他、表格保留全量。
- 验证：E: 环境全量 pytest 411 passed、7 warnings（38.19s）；8000 服务已重启并验证多维接口、按不良原因旧图移除、多维四图、设备/工位切换保留维度、390px 无横向溢出。
- 相关提交：2fbb838（多维分析重构）、e082c7d（合入）；此前统计信息架构 aba6e9c/d210670、总览生产构成简化 b0bb789/b22ed37。
