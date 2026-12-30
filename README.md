# 旁路式小型 MES

设备乙方内部使用的轻量 MES 工具，聚焦产线测试数据、程序下发、工序联锁、产品流转、功能模块配置与开放性变量。不对接甲方 MES，不处理工单、BOM、物料、排产或完整 RBAC；功能模块配置写接口采用最小服务端管理员会话保护。

---

## 1. 当前功能

| 模块 | 说明 |
| --- | --- |
| 测试数据看板 | 原生 Web 看板（FastAPI 同源托管）：工艺选择、设备工位卡片四视图、工位在线/离线/禁用状态与顶部禁用开关、按治具测试单元显示条码槽位（空闲/测试中/通过/失败/取消及按状态累计的 `HH:MM:SS` 测试时间）、监控设置阈值、按工艺拖拽排序、监控设备工位显示/隐藏、全屏、工序汇总、统计页分钟级自定义区间、小时/每日趋势、KPI 与 6 个详情钻取、CSV 下载、WebSocket 实时刷新；另含登录与管理员账号管理 |
| 工位操作台 | 原生 Web：工件入站（配置进度、载具载荷仓位、空仓位补位、入站草稿跨页面保留）、在制与载具查看、工件解绑/工件释放、无载具工件下线、载具解绑、扫码/批量解锁；按产品型号 + 工序校验载具型号 |
| 产品查询 | 原生 Web：工件流转追溯、测试履历、测试报告查询；选中测试记录或测试报告后按模板下载 CSV |
| 工艺与资源 | 原生 Web：7 个标签页维护工艺、工序、程序、组件、设备、治具、载具；设备支持配置工位数并通过“设置工位”弹窗按工位独立启用/停用，列表汇总有效状态与启用工位数；治具支持配置测试单元数并通过“设置单元”弹窗按测试单元独立启用/停用，同时记录每个测试单元的使用次数、可配置次数上限并支持人工重置，列表汇总有效状态、启用单元数和最高使用率；工艺按“工艺 → 工序 → 设备型号 → 工位治具/组件程序绑定”维护，工序允许载具型号在工序切换下方通过摘要和弹窗维护，页面只展示当前工艺已配置组件在各工序的绑定完整性与可用性；程序支持上传 `.7z`、服务端计算程序清单（压缩包 SHA256 文本框与源文件 SHA 清单弹窗）、备注编辑、按程序版本通过“程序计划设置”弹窗查看纵向列表并新增/改名/删除程序计划（同版本名称唯一）与版本停用/删除，其余资源支持模板新建 |
| 功能模块 | 原生 Web：基础配置 → 功能模块；查看全局/工艺/工序作用域、生效值与继承来源、父能力依赖；管理员即时开关并查看审计历史，工程师只读，操作员不可见入口；后端以服务端 Bearer token 校验管理员写权限 |
| 开放性变量 | 原生 Web：三层变量树、变量定义、JSON 值编辑、层级视图与接口示例 |
| 设备接口 | 程序拉取/下载、程序状态上报、工位心跳、测试开始/结束（按治具测试单元）、V1.4 整单测试上报、进站校验、变量读写 |

技术栈：Python 3.14、FastAPI、原生 HTML/CSS/JavaScript、ECharts、SQLAlchemy Core、SQLite。所有页面由 FastAPI 同源托管。

如果你是第一次了解项目，建议先读 [文档总索引](docs/README.md)，再按顺序阅读 [项目了解路线图](docs/guides/PROJECT_ONBOARDING.md) 和 [代码详解](docs/guides/CODEBASE_GUIDE.md)。
正式架构决策集中在 [docs/adr/](docs/adr/README.md)，新决策按递增编号写入并更新索引；设备端对接接口见 [设备端 API 文档](docs/protocols/设备端API文档.md)。

---

## 2. 快速开始

前置：Python ≥ 3.14、uv。

```powershell
cd E:\personal\xqk\test-line-mes

# 安装依赖
uv sync

# 清空并重建演示数据
.\.venv\Scripts\python.exe -m py_server.seed --reset --demo

# 启动唯一的 FastAPI 服务（UI + API）
.\scripts\start.ps1

# 一键停止服务
.\scripts\stop.ps1
```

脚本也可以直接在 `scripts` 目录中运行：

```powershell
cd scripts
.\start.ps1                 # 启动唯一的 FastAPI 服务，等待 API 与 UI 就绪
.\start.ps1 -Target api     # 同一服务，仅等待 API 就绪
.\start.ps1 -T ui           # 同一服务，仅等待 Web UI 就绪
.\stop.ps1                  # 关闭共享服务
.\stop.ps1 -Target ui       # UI/API 共享进程，同样关闭整个服务
```

UI 与 API 由同一个 FastAPI 进程提供，不会启动第二个实例；`-Target`/`-T` 支持 `all`、`api`、`ui`，默认 `all`。

服务监听地址和端口统一配置在 `scripts/service.json`：

```json
{
  "bindAddress": "0.0.0.0",
  "port": 8000
}
```

`bindAddress` 使用 IPv4 地址：`0.0.0.0` 监听所有 IPv4 网卡，`127.0.0.1` 仅允许本机访问，也可以填写服务器指定网卡的 IP。`port` 由 UI 和 API 共用。`start.ps1` 与 `stop.ps1` 都读取此文件；文件缺失、JSON 格式错误、地址非法或端口超出 `1–65535` 时会直接报错。

访问：

- 原生 Web 看板：<http://127.0.0.1:8000/ui/dashboard/>
- 原生工位操作台：<http://127.0.0.1:8000/ui/workbench/>
- 原生产品查询：<http://127.0.0.1:8000/ui/product-query/>
- 原生工艺与资源：<http://127.0.0.1:8000/ui/process-resources/>
- 原生开放性变量：<http://127.0.0.1:8000/ui/variables/>
- 原生功能模块：<http://127.0.0.1:8000/ui/feature-modules/>
- Swagger：<http://127.0.0.1:8000/docs>
- 健康检查：<http://127.0.0.1:8000/api/health>

原生 Web 页面由 FastAPI 直接托管静态文件，不依赖外网 CDN，看板使用本地 ECharts 与 WebSocket `/ws/dashboard`。

服务日志按业务日期写入 `logs/yyyy-MM-dd/`：`api.log` 为访问日志（不记录成功的设备心跳），`api.err.log` 为启动、异常与应用日志，保留最近 30 天；进程级 stdout/stderr 捕获到同目录 `api.console*.log`。

---

## 3. 目录结构

```text
test-line-mes/
├─ src/py_server/
│  ├─ api/                  # FastAPI app、schemas、routers 与离线 Swagger 静态资源
│  ├─ application/          # 多步业务用例：上报、解锁、入站、程序状态
│  ├─ domain/               # 纯业务规则：程序清单、兼容可信、联锁、工件状态
│  ├─ repositories/         # SQL 与数据库访问；active_product_repo 维护当前在制表
│  ├─ ui/               # 原生 HTML/CSS/JS 前端；FastAPI 同源托管
│  │  ├─ dashboard/         # 测试数据看板、卡片/统计/监控管理
│  │  ├─ workbench/         # 工位操作台：入站扫描、在制载具、工件解锁
│  │  ├─ product-query/     # 工件流转追溯、测试履历、测试报告查询
│  │  ├─ process-resources/ # 工艺、工序、程序、组件、设备、治具、载具
│  │  ├─ variables/         # 开放性变量、JSON 层级视图、接口示例
│  │  └─ shared/            # API、表格、模态框、账号与通用样式
│  ├─ config.py             # 配置与路径
│  ├─ engine.py             # SQLAlchemy Engine 与表定义
│  ├─ db.py                 # 时间工具与初始化入口
│  ├─ services/             # 业务入口包
│  │  ├─ common.py          # 异常、连接与输入清洗
│  │  ├─ programs.py        # 程序与版本
│  │  ├─ operations.py      # 测试、联锁与锁定
│  │  ├─ dashboard.py       # 设备状态与看板
│  │  ├─ variables.py       # 开放变量
│  │  ├─ workpieces.py      # 工件与产品查询
│  │  ├─ workbench.py       # 工位配方与入站
│  │  └─ flows.py           # 解绑、下线与结束在制
│  └─ seed.py               # 演示数据初始化
├─ data/                    # 运行期数据，已 gitignore
├─ docs/                    # 文档总索引与分类资料
│  ├─ README.md             # 文档导航
│  ├─ GLOSSARY.md           # 业务术语表
│  ├─ guides/               # 入门路线与代码详解
│  ├─ adr/                  # 正式架构决策与索引
│  ├─ database/             # 统一库设计与表约定
│  ├─ protocols/            # 设备接口与上传协议
│  └─ report-csv/           # 报告 CSV 模板协议与示例
├─ scripts/                 # 启动/停止脚本、service.json 监听配置与 logging.json 日志配置
└─ tests/                   # 接口、业务规则、架构与原生 Web UI 测试
```

---

## 4. 架构与数据流

```text
设备 ──HTTP/JSON──▶ FastAPI :8000
                     │ routers/device：设备接口
                     │ routers/ui：界面接口
                     │ routers/common：双方共用接口
                     │ services/application：校验与用例编排
                     │ domain：纯业务规则
                     └ repositories：SQL、SQLite 访问

浏览器 ──HTTP/WebSocket──▶ FastAPI :8000（同源托管 ui）
```

约束：

- `domain/` 不依赖 FastAPI、SQLAlchemy 或 sqlite3，保留程序清单算法、联锁放行与工件状态机等纯规则；当前运行期已移除设备-产品程序绑定，兼容程序可信判定固定放行。
- `repositories/` 是唯一允许写 SQL 的目录。
- `ui/` 只通过同源 HTTP/WebSocket 访问 FastAPI。
- 所有业务数据统一存储在 `data/mes.db` 一个 SQLite 数据库中，按 MES 主数据、Flow 流转、Test 测试三个逻辑模块组织，并包含账号、变量、心跳和看板配置等运行表。

---

## 5. 数据与数据库

运行期数据在 `data/`：

| 文件 | 用途 |
| --- | --- |
| `mes.db` | 单一统一库：主数据、Flow 流转、Test 测试、变量、工位状态、治具测试单元状态、条码测试状态、看板阈值与看板设备心跳 |
| `flow_workpieces` / `flow_active_components` / `flow_product_overview` / `flow_product_route_logs` / `flow_product_lock_logs` | Flow 流转模块：工件档案、当前在制、流转快照、流转事件与锁定审计 |
| `test_records` / `test_record_details` | Test 测试模块：测试报告主表与测试步骤明细 |
| `programs/` | 程序文件静态目录 |

新版设计不再使用按工序分库或按工序分表；所有报告写入 `test_records`，明细写入 `test_record_details`。SQLite 使用 WAL；清理或迁移数据时需先停止 8000 服务，查看或备份数据库时需连同 `mes.db-wal`、`mes.db-shm`，或先执行 checkpoint。

重建演示数据：

```powershell
.\.venv\Scripts\python.exe -m py_server.seed --reset --demo
```

该命令会清空并重建统一库，生成一批规则一致的演示数据：主数据、程序版本、前道规则、变量、测试报告、测试明细、工件状态和产品流转记录。

---

## 6. 主要接口

Swagger 文档见 `/docs`。常用接口：

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/health` | 健康检查 |
| GET | `/api/program` | 读取当前启用的程序版本、程序清单、下载地址与压缩包 SHA256 |
| GET | `/programs/{filename}` | 下载 `.7z` 程序压缩包 |
| POST | `/api/program/status` | 兼容上报程序版本/manifestHash/自检结果（当前固定可信） |
| GET | `/api/fixture/code` | 按治具识别编号查询治具码与完整治具信息 |
| POST | `/api/v1/test-results` | V1.4 整单测试上报（机台主接口） |
| GET | `/api/ui/interlock-check` | 工件放行判定 |
| POST | `/api/workpiece/check-in` | 设备进站资格校验（按设备、工位、治具、治具测试单元校验，禁用状态在此拦截） |
| POST | `/api/device/heartbeat` | 设备工位心跳，返回在线/禁用状态 |
| POST | `/api/device/test-start` | 按治具测试单元开始测试 |
| POST | `/api/device/test-end` | 按治具测试单元结束测试（1=通过、0=失败、-1=取消） |
| GET | `/api/open-variables/query` | 按点分路径查询开放变量 |
| PATCH | `/api/open-variables/update` | 批量设置/删除开放变量 |
| GET | `/api/ui/dashboard/settings` | 读取看板离线/空闲阈值 |
| PUT | `/api/ui/dashboard/settings` | 保存看板离线/空闲阈值 |
| PATCH | `/api/ui/stations/{device_id}/{station_no}/enabled` | 启用/禁用物理工位 |
| PATCH | `/api/ui/fixtures/{fixture_code}/testunits/{fixture_unit_no}/enabled` | 启用/禁用治具测试单元 |
| PATCH | `/api/ui/fixtures/{fixture_code}/testunits/{fixture_unit_no}/usage-limit` | 设置治具测试单元使用次数上限（为空表示不限） |
| POST | `/api/ui/fixtures/{fixture_code}/testunits/{fixture_unit_no}/usage/reset` | 将治具测试单元使用次数重置为 0 |
| GET | `/api/ui/master` | 页面主数据快照（含工序设备型号、工位治具、组件程序绑定、工序载具型号） |
| POST | `/api/ui/master/process_step_configuration` | 按工序保存设备型号、工位治具、组件程序绑定和允许载具型号 |
| POST | `/api/ui/program-versions` | 上传 `.7z`、服务端计算程序清单并发布版本 |
| GET | `/api/ui/program-versions/{id}/manifest` | 查看程序版本完整清单（path + sha256） |
| GET | `/api/ui/product/flow-overview` | 工件流转查询（无条件最近 50 条、有条件全库匹配，支持 limit） |
| GET | `/api/ui/product/flow-filter-options` | 工件流转筛选全库去重选项 |
| GET | `/api/ui/product/report-query` | 测试报告查询（无条件最近 50 条、有条件全库匹配，支持 limit 与 step_no 筛选） |
| GET | `/api/ui/product/report-filter-options` | 测试报告筛选全库去重选项 |
| GET | `/api/ui/product/report-details` | 报告明细 |
| GET | `/api/ui/workbench/processes` | 按组件程序绑定反推产品可用工艺 |
| GET | `/api/ui/workbench/recipe` | 工位操作台工艺与载具规则 |
| POST | `/api/ui/workbench/inbound` | 手动入站 |
| POST | `/api/ui/workbench/workpiece-downline` | 无载具工件下线 |
| POST | `/api/ui/workbench/workpiece-release` | 单个工件释放（解绑） |
| POST | `/api/ui/workbench/tray-unbind` | 载具解绑 |

设备端最小 API 集：健康检查、程序元数据、程序压缩包下载、程序状态上报、治具码查询、工位心跳、进站校验、测试开始、测试结束、V1.4 报告上传、变量读写。UI 接口不提供给设备端使用。

程序版本上传只接受 `.7z`，原始压缩包保存到 `data/programs`，命名规则为 `{program_code}_{program_name}_{program_version}.7z`；服务端使用 `py7zr` 在临时目录解压并校验限制（单文件 <=200MB、解压后总大小 <=500MB、文件数 <=2000），随后按统一 Python 算法计算 `manifestHash` 并保存完整 `manifest_json`。压缩包根目录就是程序根目录，不剥离唯一顶层文件夹；页面提示“进入程序文件夹后全选压缩”。旧版本不回填清单，`GET /api/program` 返回 `manifest: null`。生成/校验脚本位于 `scripts/sha256-generator/`，复用 `src/py_server/domain/program_manifest.py`。详见 [ADR-0032](docs/adr/0032-server-calculated-program-manifest.md)。
除程序文件下载外，所有设备端 JSON 接口统一返回 `{success, code, message, data}` 业务信封；业务失败使用 HTTP 200 + `success=false`，请求参数格式错误返回 HTTP 422，MES 内部异常返回 HTTP 500 + `code="500"`。`/api/ui/*` 页面接口不适用该约定。详见 [ADR-0029](docs/adr/0029-device-api-uniform-response-envelope.md)。

V1.4 上报不再使用自定义请求头；业务防重键为 `barcode|devicecode|testexecutetime`（字段 strip 后拼接，ADR-0036），重试时保持这三个字段不变。`result`、`isfinalreport`、明细 `TestResult` 只接受 JSON 整数 `1/0`：`result` 1=PASS、0=FAIL，`isfinalreport` 1=最终报告、0=非最终报告，`TestResult` 1=通过、0=失败；旧字符串返回校验失败。

上传时 MES 会用业务编号反查内部代理键；查不到则上传失败并在 `message` 返回具体字段和值。成功后写入 `test_records` 与 `test_record_details`，同时保存内部 ID 与业务快照，并更新工件与流转快照；每次成功写入新报告时，还会对报告对应的治具测试单元增加 1 次使用次数（`result=1/0` 均计入，重复幂等上传不计）。只有最终报告（`isfinalreport=1`）才推进工序。

`test_records` 使用六程序字段模型：`program_id`、`program_code`、`program_version_id`、`program_version`、`program_plan_id`、`program_plan_name`。上传协议 V1.4 使用 `programcode` / `programversion` / `programplanname`（`programname` 已废弃并被 `extra="forbid"` 拒绝）。服务端反查未删除的程序/版本/计划写入内部 ID 与业务快照；无程序时三个 ID 为 NULL、三个快照为 `/`。旧列 `program_name` 兼容保留但已废弃，新代码不再写入；旧数据不回填，旧记录新字段为 NULL，页面按 `/` 显示。
---

## 7. 关键业务规则

- 当前代码不再维护设备-产品程序绑定表。`POST /api/program/status` 保留为兼容入口，固定返回 `trusted=true`、`can_produce=true`，不写绑定日志；`GET /api/program` 的 `product` 参数仅按 `programs.program_name` 过滤当前启用版本。
- 测试结果上传保存 `program_code` / `program_version` / `program_plan_name` 快照及对应内部 ID，但当前不会因程序版本或指纹不匹配而锁定工件，也不校验工序绑定。
- FAIL 会锁定工件；人工解锁必须填写原因并勾选确认，且写入 `flow_product_lock_logs`。
- 当前放行检查顺序：设备标识与产品匹配 → 工件未锁定 → 人工放行 → 非 FAIL → 前道设备均有 PASS 记录；程序可信兼容项当前恒通过。
- 载具码：测试报告不保存载具字段；当前绑定载具在工位操作台“当前已绑定载具”和载具解绑页展示。
- 载具解绑表示产品下线：写入一条“载具解绑”流转历史，删除 `flow_active_components` 当前在制记录；流转快照、流转日志和测试报告均保留，运行期禁止物理删除。
- 设备主数据配置 `station_count` 个工位；工艺按“工艺 → 工序 → 设备型号 → 组件程序绑定”组织，同一工序可有多个设备型号配置；每个工序设备型号下按“工位号 + 治具型号”配置，同一工位最多一种治具，可为空表示不使用治具。工位号在数据库和协议中为 0 基、界面显示为 1 基。
- 一个组件只有在工艺的每个工序下至少有一条有效组件程序绑定（该工序下至少一个设备型号绑定该组件即可），该工艺才对该组件可用；`processes.component_no` 已废弃，不参与业务判断。程序计划不固定归属组件，存在有效组件程序绑定时禁止删除。
- 产品查询：无条件时测试报告按 `test_execute_time DESC, id DESC`、工件流转按 `updated_at DESC, id DESC` 只取最近 50 条；任一筛选条件或快速搜索生效时在整库范围检索并返回全部匹配项（显式 `limit` 仍生效）。快速搜索支持中文表头与数据库字段别名；`工位`、`治具单元`、`仓位` 中文别名按 1 基界面值解析，原始字段名按 0 基数据库值解析。
- 工位、治具测试单元、载具仓位的编号在数据库、后端接口和设备协议中统一为 **0 基**（`0..station_count-1`、`0..unit_count-1`、`0..capacity-1`），界面表格、卡片、输入框和提示文本显示为 **1 基**（内部值 `+1`）；数量字段 `station_count`/`unit_count`/`capacity` 仍 `>=1`（详见 ADR-0028）。
- 工位入站按产品型号 + 工序校验 `process_step_tray_models` 中允许的载具型号；设备进站、测试开始和测试报告上传都带工位号，测试报告治具单元写入 `fixture_unit_no`（0 基）。测试结束接口只接收 `device_id / stationunit / fixtureunit / barcode / result`，结束时间由服务端接收时间决定，不接受客户端 `ended_at` 或 `reason`。
- 看板按“工艺 + 设备 + 工位”显示、隐藏、排序和统计，同一设备不同工位分别展示。
- 卡片状态分为工位状态（在线/离线/禁用）和条码测试状态（空闲/测试中/通过/失败/取消）；工位状态由工位心跳、启停状态和离线阈值计算，条码状态只由按治具测试单元的 `test-start` / `test-end` 控制。
- 看板条码槽位的测试时间按 `HH:MM:SS` 展示：测试中为当前服务端时间减开始时间，通过/失败/取消为结束时间减开始时间，空闲为当前服务端时间减上次结束时间；从未有结束记录的空闲槽位从页面首次加载或手动刷新基准开始计时，WebSocket 推送不重置基准。
- 工位禁用是物理工位级状态，可在看板卡片顶部和工艺与资源设备列表的“设置工位”弹窗中切换；治具测试单元禁用按治具 + 测试单元全局保存，在治具列表的“设置单元”弹窗中切换。设备或治具主数据停用时，其下工位/测试单元按禁用处理，但不覆盖各自的原始状态；停用设备还会退出看板实时匹配目录，停用单个工位仍保留卡片并显示“禁用”。`dashboard_devices.visible` 只控制看板卡片显示/隐藏，不改心跳、进站、测试上报或统计。
- 工艺与资源列表中的设备状态/治具状态是汇总有效状态：父级总开关启用且至少一个工位/测试单元启用时才显示“启用”，否则显示“停用”；启用数量按当前有效状态计数。全部子项关闭时点击“启用”会同时启用父级和全部子项；父级关闭时点击“启用”只恢复父级及此前保存的子项状态。
- 治具列表“最高使用率”从全部测试单元中选取：有有限上限时取 `usage_count / max_usage_count` 最大者，全部不限时取使用次数最高者；显示为 `usage_count / max_usage_count` 或 `usage_count / 不限`。
- 治具测试单元的使用次数按 `fixture_id + fixture_unit_no` 独立累计，次数上限可空（空值表示不限）；达到上限后不自动修改启停状态，只在 `/api/workpiece/check-in` 拦截，可由 `admin/engineer` 在“设置单元”弹窗中人工重置为 0。
- 设备、工位、治具、治具测试单元的禁用状态以及测试单元达到使用次数上限的派生状态只在 `/api/workpiece/check-in` 拦截；`test-start`、`test-end` 和 `/api/v1/test-results` 不做这些拦截。看板“监控设置”可配置离线阈值和空闲阈值。
- `/api/v1/test-results` 只负责完整报告、测试履历、工序流转、锁定、KPI 和统计，不修改看板工位状态与条码槽位状态。
- 功能模块采用“代码注册表 + 数据库覆盖 + 审计日志”：能力模块只有全局范围，校验/动作支持全局、工艺、工序；优先级为工序 > 工艺 > 全局 > 默认值，父能力关闭时依赖项自动关闭；配置修改同事务写审计，下一次请求即时生效（见 [ADR-0037](docs/adr/0037-configurable-feature-modules-and-scope-policy.md)）。
- `test_report` 能力控制测试报告上传、报告/测试履历查询、看板统计和报告 CSV 导出；关闭时相关页签/入口隐藏或置灰，设备上传与报告/统计/CSV 后端接口返回明确失败。`flow` 关闭但 `test_report` 开启时，测试报告仍可上传并写入 `test_records` / `test_record_details`，`workpiece_id` 为 `NULL`，不读写任何 `flow_*` 表，也不要求流程/工序路线配置；报告查询、看板统计和 CSV 仍可用。治具测试单元使用次数计量只依赖 `test_report`，不依赖 `flow`。
- 整单 `result` 决定工件 PASS/FAIL/锁定/流转推进，明细 `TestResult` 只记录细节；报告、明细、治具计量和已启用流程动作在同一事务提交，任一动作失败整单回滚。 同条码历史补传（`testexecutetime` 解析后早于已有最新 `test_execute_time`）仍保留报告、明细、治具计量和统计，但跳过流程联动，不覆盖当前工件/流转状态。
- 程序管理、程序下载、报告程序校验和下载绑定解析均已接入功能模块；`program_manage` 关闭时程序管理写接口被拒绝，`program_download` 关闭时设备程序获取/文件下载返回明确业务失败而程序管理页面与 API 保留。
- 当前产线占用以 `flow_active_components` 为准，历史流转以 `flow_product_route_logs` 为准，测试报告始终在 `test_records`。
- `test_records.result` / `is_final_report`、`test_record_details.test_result`、`flow_product_overview.last_test_result` 统一存储为 `INTEGER` `1/0`；上传协议和查询 API 也使用 `1/0`，只有页面显示保持原文字，CSV 由模板 `bool:` 把 `1/0` 格式化为文字（详见 ADR-0030）。

---

## 8. 配置

| 环境变量 | 默认值 | 说明 |
| --- | --- | --- |
| `MES_DATA_DIR` | `<项目>/data` | 数据目录 |
| `MES_DB_PATH` | `<data>/mes.db` | 主库 |
| `MES_PROGRAM_DIR` | `<data>/programs` | 程序 `.7z` 压缩包目录 |
| `MES_API_PORT` | `8000` | 直接运行 uvicorn 时的端口；启动脚本以 `scripts/service.json` 为准并覆盖该值 |
| `MES_API_PUBLIC_BASE` | `http://<本机内网IP>:8000` | 设备可访问地址，用于程序下载 URL |
| `MES_TEST_REPORT_CSV_TEMPLATE_DIR` | `<项目>/data/db_to_csv_template` | 测试报告 CSV 模板目录 |
| `MES_UPLOAD_TEST_DATA_FORMAT_PATH` | `<项目>/docs/protocols/mesUploadTestDataFormat.json` | 演示测试上报格式模板 |
| `MES_TZ` | `Asia/Shanghai` | 业务时区（日志日期目录同样按该时区切分） |
| `MES_LOG_DIR` | `<项目>/logs` | 服务端日志根目录；日志按 `yyyy-MM-dd` 子目录写入 |

---

## 9. 测试与验收

```powershell
.\.venv\Scripts\python.exe -m pytest
```

默认使用 `pytest-xdist` 启动 6 个测试进程；当前机器全量耗时约 `27s`，顺序执行约 `84s`。需要单进程调试时运行：

```powershell
.\.venv\Scripts\python.exe -m pytest -n 0
```

当前测试覆盖：接口边界、V1.4 上报、功能模块作用域/依赖/审计与管理员会话、flow 解耦上传与事务回滚、进站校验模块、程序下载解析与报告程序校验、可信性/联锁/解锁、产品查询、报告与履历 CSV 导出、时间运算、工艺与资源、工位操作台、原生 Web 看板/工位操作台/产品查询/工艺与资源/功能模块/开放性变量静态托管、WebSocket、离线 ECharts、账号管理、CSV 模板导出与架构约束。

---

## 10. 常见问题

**页面提示接口超时或显示旧数据？** 确认 8000 服务正常，并刷新原生 Web 页面。

**测试报告查询不到工序数据？** 统一库后工序来源保存在 `test_records.step_no`，确认报告主表存在对应数据。

**怎样新增测试报告 CSV 格式？** 把一个 `*.csv` 模板放入 `data/db_to_csv_template/`，即可在测试报告查询或测试履历中选中记录后的“CSV模板”下拉框中选择。占位符、字段和转换规则见 `docs/report-csv/database-to-csv-protocol.md`；也可用 `MES_TEST_REPORT_CSV_TEMPLATE_DIR` 指向其他目录。

**数据库清理后页面为空？** 运行 `python -m py_server.seed --reset --demo` 重建演示数据，并重启 API 服务。

**修改代码后页面没变化？** 原生 Web 静态资源刷新即可；新增 FastAPI 路由或静态挂载后需要重启 8000。
