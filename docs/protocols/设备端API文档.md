# 设备端 API 文档

本文档只描述设备端需要调用的 FastAPI 接口。`/api/ui/*` 是原生 Web 页面专用接口，不应由设备端调用。

服务默认地址：`http://<MES服务器IP>:8000`。Swagger：`/docs`。

---

## 1. 设备端接口总览

| 分类 | 方法 | 路径 | 用途 |
| --- | --- | --- | --- |
| 连通性 | GET | `/api/health` | 检查 API 服务是否在线 |
| 程序下发 | GET | `/api/program` | 获取程序元数据和下载地址 |
| 程序下发 | GET | `/programs/{filename}` | 下载程序文件 |
| 程序状态 | POST | `/api/program/status` | 兼容上报程序版本、清单指纹与自检结果（当前固定可信） |
| 治具查询 | GET | `/api/fixture/code` | 按治具识别编号查询治具码与完整治具信息 |
| 测试上报 | POST | `/api/v1/test-results` | 上传 V1.4 整单测试报告（不修改看板监控状态） |
| 进站校验 | POST | `/api/workpiece/check-in` | 扫描产品后的只读进站资格校验 |
| 产品入站 | POST | `/api/workpiece/inbound` | 设备首次扫描载具/条码，建立当前在制记录 |
| 工件上下文 | GET | `/api/workpiece/context` | 按条码或载具只读查询当前在制工件上下文 |
| 开放变量 | GET | `/api/open-variables/query` | 按点分路径读取三层开放变量 |
| 开放变量 | PATCH | `/api/open-variables/update` | 批量设置/删除三层开放变量 |
| 设备状态 | POST | `/api/device/heartbeat` | 上报工位心跳并获取在线/禁用状态 |
| 测试生命周期 | POST | `/api/device/test-start` | 按治具测试单元上报测试开始，槽位显示测试中 |
| 测试生命周期 | POST | `/api/device/test-end` | 按治具测试单元上报测试结束：1=通过、0=失败、-1=取消 |

除程序文件下载外，所有设备端 JSON 接口统一返回业务信封 `{success, code, message, data}`；请求参数格式错误返回 HTTP 422，MES 内部异常返回 HTTP 500（仍为业务信封），业务失败返回 HTTP 200 + `success=false`。程序文件下载成功返回二进制流，失败沿用 HTTP 错误状态。

---

## 2. 通用约定

- Content-Type：`application/json; charset=UTF-8`。
- 内网免认证，不携带 `Authorization`。
- 上传测试报告不再使用 `x-device-sn`、`x-timestamp`、`x-request-id` 三个自定义请求头。
- 设备号在设备入站、测试报告上传和进站校验接口中用 `devicecode` 表达；心跳、测试开始、测试结束接口使用 `device_id`。工位序号统一用 `stationunit`，治具测试单元序号统一用 `fixtureunit`，均不是工件条码 `barcode`。
- **协议序号从 0 开始**：`stationunit` 取值范围为 `0..station_count-1`，`fixtureunit` 取值范围为 `0..unit_count-1`（无治具时传 `/`）。例如界面上的“工位 1、测试单元 1”对应协议里的 `"stationunit": "0"`、`"fixtureunit": "0"`（心跳/测试开始/结束接口为整数 `0`）；`station_count`、`unit_count` 等数量字段仍从 1 起步。
- 普通字段空值传 `/`；测试报告上传的 `devicecode`、`barcode`、`result`、`isfinalreport`、`testexecutetime` 等关键字段不允许 `/`。

### 2.1 统一响应信封

除程序文件下载外，所有设备端 JSON 接口统一返回：

```json
{
  "success": true,
  "code": "200",
  "message": "成功",
  "data": {}
}
```

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `success` | bool | 业务是否成功 |
| `code` | string | 字符串业务状态码 |
| `message` | string | 人类可读提示；失败时给出原因 |
| `data` | 任意 JSON 值或 `null` | 接口数据；具体结构由各接口定义，客户端需容忍未知字段 |

业务状态码：

| code | HTTP 状态 | 含义 |
| --- | --- | --- |
| `"200"` | 200 | 业务成功 |
| `"400"` | 200 | 参数或业务校验失败 |
| `"403"` | 200 | 功能模块关闭，业务被禁止 |
| `"404"` | 200 | 业务资源不存在 |
| `"409"` | 200 | 业务冲突 |
| `"500"` | 500 | MES 内部异常 |

- 业务失败使用 HTTP 200 + `success=false`，设备只以 `success` 判断业务成败，再按 `code` 和 `message` 处理。
- 请求体或查询参数格式校验失败由 FastAPI 返回 HTTP 422；MES 内部异常返回 HTTP 500，响应体仍使用统一信封且 `code="500"`。
- 程序文件下载 `GET /programs/{filename}` 是二进制流接口：成功返回文件流，失败沿用 HTTP 错误状态，不使用业务信封。
- `/api/ui/*` 是 Web 页面接口，不属于设备端统一响应约定范围。

---

## 3. 连通性

### GET `/api/health`

检查 API 服务是否在线，同时返回当前主库路径。

响应示例：

```json
{
  "success": true,
  "code": "200",
  "message": "服务在线",
  "data": {
    "status": "ok",
    "time": "2026/11/27 09:00:00.000",
    "database": "E:\\personal\\xqk\\test-line-mes\\data\\mes.db"
  }
}
```

---

## 4. 程序下发

### 4.1 GET `/api/program`

读取设备可下载的程序版本及其程序清单。`device_id` 必填；`product` 保留旧兼容筛选；`program_manage` 关闭时 `program_download` 自动关闭，本节两个设备程序获取接口都返回明确业务失败。

| 参数 | 位置 | 必填 | 说明 |
| --- | --- | --- | --- |
| `device_id` | query | 是 | 设备号；兼容模式下用于回显，绑定解析模式下用于查设备型号 |
| `product` | query | 否 | 旧兼容参数；`program.download.resolve_by_binding` 关闭时按 `programs.program_name` 精确过滤，取最新启用版本 |
| `component_code` | query | 否 | 组件型号；绑定解析模式使用 |
| `process_code` | query | 否 | 工艺编号；绑定解析模式使用 |
| `step_no` | query | 否 | 工序号；绑定解析模式使用 |
| `barcode` | query | 否 | 工件条码；绑定解析模式在 `flow` 开启时读取当前流程上下文 |
| `program_code` | query | 否 | 显式程序号；绑定解析模式下优先使用 |
| `program_version` | query | 否 | 显式程序版本 |
| `program_plan_name` | query | 否 | 显式程序计划名称 |

解析规则：

- `program.download.resolve_by_binding` **默认关闭**：保持旧 `device_id + product` 行为，`product` 过滤 `programs.program_name`，按 `program_versions.id` 取最新版本；新参数不改变旧逻辑。
- 模块开启时按顺序解析：
  1. 显式程序标识（`program_code` / `program_version` / `program_plan_name`）；
  2. 设备型号 + `component_code` + `process_code` + `step_no` 的组件程序绑定；
  3. `barcode` 当前流程上下文（需要 `flow` 开启）；
  4. 设备型号 + 组件的唯一程序绑定。
  无匹配或匹配到多个候选时返回明确业务失败，不静默选择最新版本。
- `program.download.enabled_only` **默认开启**：查询只返回未删除且启用的程序/版本，程序计划排除已删除；关闭后允许查询到停用版本，但程序文件下载接口仍拒绝停用或已删除版本。
- `program_manage` / `program_download` 关闭时返回 HTTP 200 + `success=false`、`code="403"`，不产生任何程序文件或数据库写入。

响应示例：

```json
{
  "success": true,
  "code": "200",
  "message": "查询成功",
  "data": {
    "device_id": "TEST-01",
    "product": "P-1001",
    "program_code": "1",
    "program_plan_name": "MAIN-PLAN",
    "program_version": "v1.2.0",
    "download_url": "http://192.168.1.50:8000/programs/1_TEST_MAIN_v1.2.0.7z",
    "sha256": "压缩包SHA256（仅用于下载完整性校验）",
    "manifest_hash": "程序内容指纹（大写 SHA256）",
    "manifest": {
      "fileCount": 1,
      "manifestHash": "程序内容指纹（大写 SHA256）",
      "files": [
        {
          "path": "folder/a.tfs",
          "sha256": "文件内容的大写 SHA256"
        }
      ]
    },
    "server_time": "2026/11/27 09:00:01.000"
  }
}
```

说明：

- `program_code` 在能够确定程序时返回；`program_plan_name` 在显式指定、绑定解析或版本只有一个未删除计划时返回，无法确定时为空字符串。
- 响应已移除 `last_pull_at`；保留 `server_time` 与原有版本、下载地址、`sha256`、`manifest_hash`、`manifest` 字段。
- 程序版本上传只接受 `.7z`；压缩包根目录就是程序根目录，不剥离唯一的顶层文件夹。`manifest` 计算规则沿用服务端统一算法，忽略根目录 `manifest-sha256.json`。
- 旧版本或没有程序清单的版本返回 `manifest: null`，同时保留可能已有的 `manifest_hash`；当前启动迁移不回填旧版本清单。
- 旧兼容模式没有匹配时仍返回 `success=true`、`code="200"` 和空字段；绑定解析模式无匹配/多匹配返回业务失败。
- `sha256` 是上传压缩包本身的 SHA-256，仅用于下载完整性校验；`manifestHash` 用于判断程序内容是否变化。

主要错误：

- 参数缺失或格式错误：HTTP 422
- 能力关闭：HTTP 200 + `success=false`、`code="403"`
- 绑定解析无匹配/多匹配或程序管理校验失败：HTTP 200 + `success=false`、`code="400"`（或对应业务码）
- MES 内部异常：HTTP 500 + `success=false`、`code="500"`

设备端更新判断：

1. 比较本地程序内容指纹与 `manifest_hash`（或 `manifest.manifestHash`），相同则不下载。
2. 不同则按 `download_url` 下载 `.7z` 压缩包，并用 `sha256` 校验压缩包是否完整。
3. 解压到程序根目录后，使用与 `src/py_server/domain/program_manifest.py` 相同的算法计算本地 `manifestHash`；不要把压缩包内可选的 `manifest-sha256.json` 作为计算输入。`sha256` 不用于判断程序内容版本。

### 4.2 GET `/programs/{filename}`

下载 `.7z` 程序压缩包。`filename` 取 `/api/program` 返回的 `download_url` 文件名部分。服务端必须校验文件属于未删除且启用的程序版本，不能提供已删除或停用版本的文件。

响应：二进制文件流，`Content-Disposition` 带原文件名。能力关闭时返回 HTTP 403 业务失败信封；文件不存在或版本不可用返回 HTTP 404。

主要错误：

- `403`：`program_download`（或其父能力 `program_manage`）已关闭
- `404`：程序文件不存在，或所属程序/版本已删除/停用

### 4.3 POST `/api/program/status`

设备下载/加载程序后可继续上报当前程序状态，以兼容既有设备客户端。当前代码已移除设备-产品程序绑定表，评估函数固定返回可信，不比较 `program_version`、`manifest_hash` 或 `sha256_ok`，也不写绑定状态日志。 本批不新增 `program_status` 校验、进站程序可信或程序拉取/状态历史日志表；`GET /api/ui/program/pulls`、`GET /api/ui/program/status-logs`、`GET /api/ui/program/drift` 继续保持无副作用兼容空壳或兼容行为。

请求体：

```json
{
  "device_id": "TEST-01",
  "product": "P-1001",
  "program_version": "v1.2.0",
  "manifest_hash": "manifestHash",
  "sha256_ok": true
}
```

字段说明：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `device_id` | string | 是 | 设备号 |
| `product` | string | 否 | 产品型号兼容字段，会回显到响应 |
| `program_version` | string | 否 | 当前加载版本；兼容 `version` / `reported_version` |
| `manifest_hash` | string | 否 | 当前程序 manifestHash；兼容 `manifestHash` / `reported_manifest_hash` |
| `sha256_ok` | bool | 否 | 自检结果兼容字段；当前不参与判定，兼容 `checksum_ok` / `verified` |
| `reported_at` | datetime | 否 | 上报时间兼容字段；当前不参与判定，兼容 `timestamp` / `loaded_at` |

响应示例：

```json
{
  "success": true,
  "code": "200",
  "message": "程序状态上报成功",
  "data": {
    "device_id": "TEST-01",
    "product": "P-1001",
    "trusted": true,
    "can_produce": true,
    "reason": "",
    "binding_version": null,
    "binding_manifest_hash": null,
    "reported_version": "v1.2.0",
    "reported_manifest_hash": "MANIFESTHASH",
    "checked_at": "2026/11/27 09:00:02.000"
  }
}
```

> 当前 `POST /api/v1/test-results` 和联锁放行不会依据该接口的历史可信结论拒绝；工件仍会因测试 FAIL 被锁定，前道/人工解锁规则仍按现有联锁执行。

---

## 5. 测试报告上传

### POST `/api/v1/test-results`

上传 V1.4 整单测试报告。接口不使用自定义请求头，只要求标准 `Content-Type: application/json`；`result`、`isfinalreport`、`TestResult` 只接受 JSON 整数 `1/0`；旧字符串、布尔值或 `null` 返回 HTTP 422，超出 `0/1` 范围的整数返回业务失败 `400`。请求字段格式、必填项与 `/` 组合规则不可关闭；`test_report` 能力关闭时返回 HTTP 200 + `success=false`、`code="403"`，不得部分写入。

- 报告主表、明细表、已启用的治具测试单元计量和已启用的流转动作在同一数据库事务中提交；任一已启用动作失败则整单回滚，设备可按同一幂等键重试。
- 整单 `result` 决定工件 PASS/FAIL/锁定/流转推进；明细 `TestResult` 只记录细节与失败步骤，不再直接改工件状态。
- `flow` 能力关闭时报告仍可完成并写入 `test_records` / `test_record_details`，`workpiece_id` 为 `NULL`，不创建/更新任何 `flow_*` 表，也不要求流程/工序路线配置；报告查询、看板统计和 CSV 仍可用。
- `flow` 开启时，工件状态、流转事件、流转快照和适用时的当前在制始终写入；`upload.fail_lock`、`upload.fail_offline`、`upload.pass_advance_step` 分别控制失败锁定、失败标记 OFFLINE、PASS 推进/终站完成。失败标记离线保留载具与在制位置。
- 治具测试单元计量由独立 `fixture_usage.track` 控制，只依赖 `test_report`，不依赖 `flow`；每次成功写入新报告（PASS/FAIL）计 1 次，重复幂等上传不计。
- 程序字段由 `program.report.registered`（默认开启）、`program.report.enabled`（默认关闭）和 `program.report.binding_match`（默认关闭，依赖 `flow`）校验；`program.report.required` 不在首批开关范围。
- 本接口不改变看板卡片上的工位状态或条码槽位状态，也不因设备、工位、治具、治具测试单元禁用或达到使用次数上限而拦截；监控状态由 `test-start` / `test-end` 控制。

业务防重键：

```text
barcode|devicecode|testexecutetime
```

客户端超时重试时复用同一组字段；服务端用该组合去重。

请求体示例：

```json
{
  "barcode": "71202011752609010004567V8083",
  "componentcode": "L120201091",
  "devicecode": "39C0-L2-1F-DIP16-FCT01",
  "stationunit": "0",
  "fixturecode": "F1002",
  "fixtureunit": "0",
  "programcode": "ICT_Program",
  "programversion": "v1.0.0",
  "programplanname": "ICT-PLAN",
  "testexecutetime": "2025/4/22 13:55:35.123",
  "testlongtime": "00:00:06.300",
  "result": 0,
  "details": [
    {
      "TestItem": "测试温度",
      "TestStep": "SOC_HW_ID1",
      "StandardValue": "1.10",
      "UpperValue": "1.20",
      "LowerValue": "0.90",
      "MeasureValue": "1.12",
      "MeasureUnit": "℃",
      "TestResult": 1,
      "TestBeginTime": "13:55:35.123",
      "TestEndTime": "13:55:37.123"
    }
  ],
  "isfinalreport": 0
}
```

顶层字段：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `barcode` | string | 是 | 工件条码 |
| `componentcode` | string | 是 | 产品型号/组件号 |
| `devicecode` | string | 是 | 设备编号，写入 `test_records.device_code` |
| `stationunit` | string | 是 | 设备工位序号（0 基），写入 `test_records.station_no`；整数且必须满足 `0 <= stationunit < station_count` |
| `fixturecode` | string | 是 | 治具编号；未配置治具或空值用 `/` |
| `fixtureunit` | string | 是 | 治具测试单元序号（0 基），写入 `test_records.fixture_unit_no`；有治具时须在 `0..unit_count-1` 内，无治具用 `/` |
| `programcode` | string | 是 | 程序号；无程序传 `/` |
| `programversion` | string | 是 | 程序版本 |
| `testexecutetime` | string | 是 | 测试开始时间，`yyyy/M/d HH:mm:ss.SSS` |
| `testlongtime` | string | 是 | 总耗时，`HH:mm:ss.SSS` |
| `result` | integer | 是 | 整单结论：`1=PASS`，`0=FAIL` |
| `details` | array | 是 | 测试明细，至少 1 条 |
| `isfinalreport` | integer | 是 | 是否最终报告：`1=最终报告`，`0=非最终报告` |

明细字段：

| 字段 | 说明 |
| --- | --- |
| `TestItem` | 测试项目名称 |
| `TestStep` | 测试步骤/子项名称 |
| `StandardValue` | 标准值，字符串原样 |
| `UpperValue` | 上限值，字符串原样 |
| `LowerValue` | 下限值，字符串原样 |
| `MeasureValue` | 实测值，字符串原样 |
| `MeasureUnit` | 测量单位；无单位传 `/` |
| `TestResult` | 单项判定，整数：`1=通过`，`0=失败` |
| `TestBeginTime` | 步骤开始时间 `HH:mm:ss.SSS` |
| `TestEndTime` | 步骤结束时间 `HH:mm:ss.SSS` |

成功响应：

```json
{
  "success": true,
  "code": "200",
  "message": "测试报告上传成功",
  "data": null
}
```

失败响应：

```json
{
  "success": false,
  "code": "400",
  "message": "componentcode 未注册：XXX",
  "data": null
}
```

业务码：

| code | 含义 | 是否重试 |
| --- | --- | --- |
| `"200"` | 成功 | 否 |
| `"400"` | 参数、业务编号、明细或幂等校验失败，message 返回具体原因 | 否，修正数据后重传 |
| `"500"` | MES 内部异常，HTTP 500，响应体仍为统一信封 | 可按同一业务防重键重试 |

字段顺序与 `docs/protocols/mesUploadTestDataFormat.json` 保持一致。完整约束见 [MES上传接口文档.md](MES上传接口文档.md)。

---

## 6. 入站与放行判定

### 6.1 POST `/api/workpiece/check-in`

设备扫描产品条码后调用。本接口始终存在，不设置进站校验总开关；只查询和校验，不执行真正进站，不修改任何业务状态。可配置校验包括五个基础模块（`checkin.product_route`、`checkin.device_station`、`checkin.fixture`、`checkin.tray`、`checkin.interlock`）、`checkin.fixture_usage_limit`，以及三个进站程序模块（`checkin.program.registered`、`checkin.program.enabled`、`checkin.program.binding_match`）。五个基础模块依赖 `flow`；`checkin.fixture_usage_limit` 依赖 `fixture_usage.track`；程序注册/启用模块依赖 `program_manage`，绑定匹配模块还依赖 `flow`。依赖关闭时对应校验自动关闭。全部业务校验关闭时，接口在请求格式与必填项校验通过后直接放行；成功响应的 `data` 仍返回已发现到的 `processcode`/`stepon`，不可得时为空串。请求格式错误仍返回 HTTP 422 或业务失败，不使用状态写入。

请求体：

```json
{
  "barcode": "71202011752609010004567V8083",
  "devicecode": "39C0-L2-1F-DIP16-FCT01",
  "stationunit": "0",
  "fixturecode": "F1002",
  "fixtureunit": "0",
  "traycode": "T02001",
  "programcode": "1",
  "programversion": "v1.2.0",
  "programplanname": "MAIN-PLAN"
}
```

字段说明：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `barcode` | string | 是 | 产品条码 |
| `devicecode` | string | 是 | 当前设备编号 |
| `stationunit` | string | 是 | 当前设备工位序号（0 基整数字符串），必须满足 `0 <= stationunit < station_count` |
| `fixturecode` | string | 是 | 当前治具编号；设备工位未配置治具时传 `/` |
| `fixtureunit` | string | 是 | 当前治具测试单元序号（0 基）；无治具时传 `/`，有治具时必须在 `0..unit_count-1` 内 |
| `traycode` | string | 是 | 当前载具编号；工序不要求载具时传 `/` |
| `programcode` | string \| null | 否 | 上报程序编号；缺省、`null` 或空串按 `/` 处理，表示无程序。独立于上传侧报告程序字段。 |
| `programversion` | string \| null | 否 | 上报程序版本；缺省、`null` 或空串按 `/` 处理。 |
| `programplanname` | string \| null | 否 | 上报程序计划名；缺省、`null` 或空串按 `/` 处理。 |

成功响应：

```json
{
  "success": true,
  "code": "200",
  "message": "产品允许进站",
  "data": {
    "processcode": "MAX-TEST",
    "stepon": "1"
  }
}
```

失败响应（业务校验失败仍使用 HTTP 200）：

```json
{
  "success": false,
  "code": "400",
  "message": "产品进站失败：当前治具 F1002 的型号为 LITE，与设备工位要求的型号 LITE-ICT 不匹配",
  "data": null
}
```

参数格式错误返回 HTTP 422；MES 内部异常返回 HTTP 500 且 `success=false`。

校验顺序固定为：请求格式/必填项（不可关闭）→ `checkin.product_route`（产品存在 → 可用/启用工艺 → 当前工序 → 工艺路线 → 工序配置）→ `checkin.device_station`（设备注册/启用 → 工位范围/存在/启用 → 设备型号 → 工位治具分配）→ `checkin.fixture`（治具要求、注册、型号、启用、测试单元范围/存在/启用）→ `checkin.tray`（载具注册、型号及与在制绑定载具一致）→ `checkin.interlock`（锁定/FAIL/前道放行）→ `checkin.fixture_usage_limit`（治具测试单元使用次数上限）→ `checkin.program.registered` → `checkin.program.enabled` → `checkin.program.binding_match`。仅执行解析后生效的模块，遇第一个失败立即返回，`message` 仍为 `产品进站失败：...`。工位配置了治具型号时才检查治具，否则要求 `fixturecode=/`、`fixtureunit=/`；工序未配置载具型号时不检查载具主数据。`programcode` 为 `/`（或未传）时跳过注册与启用校验，但绑定匹配开启时仍会因无法匹配当前组件程序绑定而失败。设备、工位、治具、测试单元禁用或达到使用次数上限只在本接口拦截；`test-start`、`test-end` 和报告上传不拦截这些状态。

### 6.2 POST `/api/workpiece/inbound`

设备在测试前扫描条码/载具号后调用，用于建立当前在制记录。请求使用 `Content-Type: application/json; charset=UTF-8`，内网免认证、不需要自定义请求头。接口受 `flow` 功能模块门控：`flow` 关闭时返回 HTTP 200 + `success=false, code="403"`，不产生任何写入。

请求体：

```json
{
  "barcodes": ["123", "/", "456", "/"],
  "traycode": "T02001",
  "devicecode": "39C0-L2-1F-DIP16-FCT01",
  "componentcode": "L120201091",
  "processcode": "MAX-TEST",
  "stepon": "1"
}
```

字段说明：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `barcodes` | string[] | 是 | 位置数组：下标为 0 基仓位；`"/"` 表示空仓位，本次不入站；至少需要 1 个非 `/` 条码。非 `/` 条码 strip 后必须非空且不得重复（忽略大小写）。有载具时数组长度必须等于载具载荷 `capacity`。 |
| `traycode` | string | 是 | 载具号；传 `/` 表示无载具。 |
| `devicecode` | string | 是 | 设备编号，写入本次流转日志的 `device` 字段。 |
| `componentcode` | string | 是 | 产品型号；必须存在且启用，无默认值。 |
| `processcode` | string | 是 | 工艺编号；必须属于该产品型号的可用且启用工艺，无默认值。 |
| `stepon` | string \| null | 否 | 起始工序业务编号（字符串）；缺省、`null`、空串或空白表示取该工艺路线第一道工序，传值时必须属于该工艺路线。 |

业务规则：

1. **产品、工艺与工序**：`componentcode` 不存在或已停用返回业务失败 `400`；`processcode` 不属于该组件可用且启用工艺返回 `400`；`stepon` 不传/为空时取工艺路线按 `sequence_no`、`step_no` 排序的第一道工序，传值不在该路线返回 `400`。响应中的 `next_step` 按同一路线推导，末道工序为 `END`。
2. **有载具（`traycode != "/"`）**：载具不存在返回 `404`，停用或未配置有效载荷数量（`capacity <= 0`）返回 `400`；`len(barcodes)` 必须严格等于载具载荷 `capacity`（不是小于等于），否则返回 `400`。载具型号必须属于该工艺、该工序允许的载具型号集合；工序未配置允许载具型号却传入载具时返回 `400`。非 `/` 条码按其在输入数组中的下标写入 `tray_slot`，例如 `["123","/","456","/"]` 的仓位为 `"0"`、`"2"`。
3. **条码**：提取全部非 `/` 条码并保留输入顺序；全部为 `/` 或没有非 `/` 条码返回 `400`；非 `/` 条码忽略大小写重复返回 `400`。任一非 `/` 条码当前已存在于任意载具或无载具的当前在制中，返回 `409`，不得重复入站。
4. **设备端首次入站限制**：传入载具时，只要该 `traycode` 当前已有任意在制记录，立即返回 `409`，即使载具仍有空仓位也不能通过本接口补位。
5. **无载具用法**：`traycode="/"` 时不执行载具存在、启停、载荷、型号或仓位校验，`barcodes` 可为任意长度且不要求等于任何 `capacity`；过滤掉 `/` 后，所有非 `/` 条码按无载具方式建档，逻辑载具号为 `/`，`tray_slot` 与工位操作台的无载具入站保持一致（空/NULL）。
6. **写入与事务**：每个非 `/` 条码写入工件主表、流转快照、当前在制表，并追加一条 `INBOUND` 流转日志；日志的 `operator` 与 `note` 均为 `设备入站`，`device` 记录 `devicecode`。整单在一个事务内提交，任一行写入失败则全部回滚。
7. **与工位操作台补位的关系**：设备端只允许首次入站；工位操作台 `POST /api/ui/workbench/inbound` 的既有按仓位补位行为保持不变，操作员仍可在已入站载具上指定空闲 `tray_slots` 补录其他仓位。设备端检测到载具已有在制时返回 `409`，不会改变工位操作台的补位能力。

成功响应（HTTP 200）：

```json
{
  "success": true,
  "code": "200",
  "message": "入站成功",
  "data": {
    "traycode": "T02001",
    "componentcode": "L120201091",
    "processcode": "MAX-TEST",
    "stepon": "1",
    "next_step": "2",
    "count": 2,
    "barcodes": ["123", "456"]
  }
}
```

`data.barcodes` 为非 `/` 条码数组（输入顺序），`count` 为其长度；`data` 可直接作为设备后续查询程序等操作的上下文。无载具时 `data.traycode` 返回 `/`。

业务失败响应（HTTP 200，`success=false`）：

```json
{
  "success": false,
  "code": "400",
  "message": "载具 T02001 载荷为 4，barcodes 长度必须为 4",
  "data": null
}
```

```json
{
  "success": false,
  "code": "409",
  "message": "载具 T02001 当前已有在制，设备端不能重复入站",
  "data": null
}
```

错误码：

| code | HTTP 状态 | 含义 |
| --- | --- | --- |
| `"200"` | 200 | 入站成功 |
| `"400"` | 200 | 产品/工艺/工序、载具状态、载荷长度、载具型号、条码重复或全 `/` 等业务校验失败 |
| `"403"` | 200 | `flow` 功能模块已关闭，未产生任何写入 |
| `"404"` | 200 | 传入载具不存在 |
| `"409"` | 200 | 载具已有在制，或条码已在任一当前在制记录中 |
| `"500"` | 500 | MES 内部异常；仍返回统一信封，`success=false, code="500"` |

缺少必填字段、必填字符串为空/全空白、`barcodes` 元素为空/全空白或类型错误时，由 Pydantic/FastAPI 返回 HTTP 422 校验响应，不使用业务信封。

---

### 6.3 GET `/api/workpiece/context`

设备扫描工件条码或载具号后，查询该工件当前是否在制。可只提供一个有效参数（另一个缺省或传 `/`），也可同时提供两个有效参数；两者都有效时以 `barcode` 为主并用 `traycode` 交叉校验。若在制，返回后续 `/api/program` 所需的型号、工艺与当前工序；若在制工件绑定了载具，同时返回该载具上的全部当前在制条码；若不在制，设备转入自己的入站流程。本接口只读，不写入任何业务表，也不触发看板通知。

受 `flow` 功能模块门控：`flow` 关闭时返回 HTTP 200 业务失败 `code="403"`，不查询或写入业务状态。

Query 参数（参数缺省或传 `/` 表示不检查该参数；显式传空字符串或全空白返回 `400`，需改传缺省或 `/`；两者都有效时以 `barcode` 为主并校验 `traycode`）：

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `barcode` | string | 条件必传 | 工件条码；缺省或 `/` 表示不检查，空字符串/全空白不允许；与 `traycode` 至少传一个有效参数；两者都有效时为主查询条件 |
| `traycode` | string | 条件必传 | 载具号；缺省或 `/` 表示不检查，空字符串/全空白不允许；与 `barcode` 至少传一个有效参数；两者都有效时用于与在制绑定载具交叉校验 |

请求示例：

```http
GET /api/workpiece/context?barcode=123
GET /api/workpiece/context?traycode=T02001
GET /api/workpiece/context?barcode=123&traycode=T02001
GET /api/workpiece/context?barcode=/&traycode=T02001
GET /api/workpiece/context?barcode=123&traycode=/
```

行为：

- 参数缺省或去除首尾空白后等于 `/` 表示不检查该参数；`barcode` 与 `traycode` 均不检查（均缺省、均为 `/`，或一缺省一 `/`）时返回 `400` 业务失败，message 为 `barcode 与 traycode 至少需要传一个有效参数`。
- 显式传空字符串或全空白时返回 `400` 业务失败，message 明确提示 `barcode 不允许为空字符串；不检查该参数请传 "/"` 或 `traycode 不允许为空字符串；不检查该参数请传 "/"`。
- 仅按 `barcode` 查询（`traycode` 缺省或 `/`）：未找到在制记录返回 `404`；找到后返回该在制行的公共值。在制行绑定载具时，`barcodes` 为该载具全部当前在制条码，按 `tray_slot` 数字升序、条码升序排列（空或非数字仓位排在后面）；在制行无载具时，`barcodes` 为 `[该条码]`。
- 仅按 `traycode` 查询（`barcode` 缺省或 `/`）：未找到在制记录返回 `404`；多条在制记录的 `componentcode`、`process_code`、`current_step` 必须完全一致，否则返回 `409`。一致时返回公共值，`barcodes` 为该载具全部在制条码，按 `tray_slot` 数字升序、条码升序排列（空或非数字仓位排在后面）。
- `barcode` 与 `traycode` 均有效时：以 `barcode` 为主查在制。条码无在制记录返回 `404`；有在制记录时，先校验该在制行绑定的 `traycode` 与请求 `traycode` 是否一致，不一致返回 `409`（包括在制行无载具 `/` 而请求传了具体载具的情况）。一致时返回在制行数据，并将 `barcodes` 设为该载具全部当前在制条码（按 `tray_slot` 数字升序、条码升序排列，空或非数字仓位排在后面）；该路径不校验同盘工件的型号、工艺、当前工序一致性。
- 无载具工件的 `traycode` 原样返回 `/`。

成功响应（HTTP 200）：

```json
{
  "success": true,
  "code": "200",
  "message": "查询成功",
  "data": {
    "traycode": "T02001",
    "componentcode": "L120201091",
    "processcode": "MAX-TEST",
    "stepon": "1",
    "barcodes": ["123", "456"]
  }
}
```

例如，载具 `T02001` 的 slot 0、slot 1 上分别有在制工件 `123`、`456` 时，按 `barcode=123`、`barcode=123&traycode=T02001` 或 `traycode=T02001` 查询都会返回上述 `barcodes: ["123", "456"]`。

字段说明：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `traycode` | string | 在制行载具号；无载具为 `/` |
| `componentcode` | string | 产品型号 |
| `processcode` | string | 在制关联的工艺编号 |
| `stepon` | string | 当前在制工序业务编号；始终为字符串，不是整数 |
| `barcodes` | string[] | 当前在制条码列表；查到在制后，有载具时返回该载具全部当前在制条码，按 `tray_slot` 数字升序、条码升序排列（空或非数字仓位排后），无载具时仅返回 `[该条码]` |

业务失败响应（HTTP 200，`data` 为 `null`）：

```json
{
  "success": false,
  "code": "404",
  "message": "未找到在制工件，请先入站",
  "data": null
}
```

```json
{
  "success": false,
  "code": "409",
  "message": "载具 T02001 上的在制工件型号/工艺/工序不一致",
  "data": null
}
```

```json
{
  "success": false,
  "code": "409",
  "message": "工件 123 当前绑定载具 T02001，与请求载具 T02002 不一致",
  "data": null
}
```

错误码：

| code | 场景 | 示例 message |
| --- | --- | --- |
| `"200"` | 查询成功 | `查询成功` |
| `"400"` | 显式传空字符串或全空白 | `barcode 不允许为空字符串；不检查该参数请传 "/"`（`traycode` 同理） |
| `"400"` | `barcode` 与 `traycode` 均未提供有效参数（均缺省或均为 `/`） | `barcode 与 traycode 至少需要传一个有效参数` |
| `"403"` | `flow` 功能模块关闭 | `工件流转功能已关闭` |
| `"404"` | 按 `barcode`（含两者均有效）、`traycode` 查询无在制记录 | `未找到在制工件，请先入站` |
| `"409"` | 仅按 `traycode` 查询时，同一载具上的在制工件型号、工艺、当前工序不一致 | `载具 T02001 上的在制工件型号/工艺/工序不一致` |
| `"409"` | `barcode` 与 `traycode` 均有效，但两者与在制绑定不一致（含无载具在制却请求具体载具） | `工件 123 当前绑定载具 T02001，与请求载具 T02002 不一致` |

MES 内部异常返回 HTTP 500，响应体仍为统一信封且 `success=false`、`code="500"`。

---

## 7. 开放性变量

开放变量以单个三层 JSON 文档维护，路径使用点分表示法，最多三层，不支持数组下标路径。

### 7.1 GET `/api/open-variables/query`

| 参数 | 位置 | 必填 | 说明 |
| --- | --- | --- | --- |
| `path` | query | 否 | 点分路径；不传返回完整 JSON |

成功响应：

```json
{
  "success": true,
  "code": "200",
  "message": "查询成功",
  "data": "hello"
}
```

路径不存在：

```json
{
  "success": false,
  "code": "404",
  "message": "path \"a.b.xxx\" not found",
  "data": null
}
```

### 7.2 PATCH `/api/open-variables/update`

请求体：

```json
{
  "set": {
    "a.b.c": "world",
    "a.b.g": "新增字段",
    "x.y.z": 999
  },
  "delete": ["a.e"]
}
```

成功响应返回更新后的完整 JSON：

```json
{
  "success": true,
  "code": "200",
  "message": "更新成功",
  "data": { "a": { "b": { "c": "world" } } }
}
```

错误码：`200` 成功，`400` 参数错误，`404` 路径不存在，`500` 内部异常；业务错误使用 HTTP 200 + `success=false`，内部异常使用 HTTP 500。

---

## 8. 工位状态与测试生命周期接口

看板状态分为两层：

- **工位状态**：在线、离线、禁用；
- **条码槽位状态**：空闲、测试中、通过、失败、取消。

> 卡片顶部只显示工位状态；条码测试状态显示在各治具测试单元槽位中。

### 8.1 POST `/api/device/heartbeat`

周期上报工位心跳。服务端根据最后一次心跳和页面配置的离线阈值判断工位在线/离线；心跳响应同时返回工位是否被禁用。

请求体：

```json
{
  "device_id": "D100-1",
  "stationunit": 0
}
```

`stationunit` 为 0 基整数工位序号（`0 <= stationunit < station_count`），建议必填；旧设备不传时按设备兼容处理，刷新该设备全部现有工位。

响应示例：

```json
{
  "success": true,
  "code": "200",
  "message": "心跳上报成功",
  "data": {
    "device_id": "D100-1",
    "station_no": 0,
    "enabled": true,
    "online": true,
    "status": "在线",
    "heartbeat_timeout_seconds": 90,
    "last_seen_at": "2026/12/18 10:00:00.000"
  }
}
```

工位被禁用时返回：

```json
{
  "success": true,
  "code": "200",
  "message": "心跳上报成功",
  "data": {
    "device_id": "D100-1",
    "station_no": 0,
    "enabled": false,
    "online": false,
    "status": "禁用",
    "heartbeat_timeout_seconds": 90,
    "last_seen_at": "2026/12/18 10:00:00.000"
  }
}
```

`last_seen_at` 是服务端最后收到该工位心跳的时间，不由设备端传入。设备可根据 `enabled` / `status` 查看工位状态；禁用状态只在 `/api/workpiece/check-in` 拦截，`test-start` / `test-end` 不因禁用状态拒绝。

### 8.2 POST `/api/device/test-start`

放行通过后、实际测试开始前，按**单个治具测试单元**调用，把对应条码槽位切换到“测试中”。本接口不因设备、工位、治具或治具测试单元禁用而拒绝，只校验工位存在和测试单元范围。

请求体：

```json
{
  "device_id": "D100-1",
  "stationunit": 0,
  "fixtureunit": 0,
  "barcode": "SN001"
}
```

响应示例：

```json
{
  "success": true,
  "code": "200",
  "message": "测试开始上报成功",
  "data": {
    "device_id": "D100-1",
    "station_no": 0,
    "fixture_unit_no": 0,
    "barcode": "SN001",
    "status": "测试中",
    "status_key": "testing",
    "started_at": "2026/12/18 10:00:00.000"
  }
}
```

### 8.3 POST `/api/device/test-end`

测试结束时按**单个治具测试单元**调用，反馈该单元的结果。本接口不因设备、工位、治具或治具测试单元禁用而拒绝。

请求体：

```json
{
  "device_id": "D100-1",
  "stationunit": 0,
  "fixtureunit": 0,
  "barcode": "SN001",
  "result": 1
}
```

`result` 取值：

| result | 槽位状态 |
| --- | --- |
| `1` | 通过 |
| `0` | 失败 |
| `-1` | 取消 |

请求只接受 `device_id / stationunit / fixtureunit / barcode / result`，携带 `ended_at`、`reason` 或其他额外字段返回 HTTP 422。测试结束时间由 MES 收到请求时的服务端业务时间写入，响应可返回该服务端确认时间。测试结束接口只更新监控槽位，不写完整测试报告；完整报告仍通过 `/api/v1/test-results` 上传。

响应示例：

```json
{
  "success": true,
  "code": "200",
  "message": "测试结束上报成功",
  "data": {
    "device_id": "D100-1",
    "station_no": 0,
    "fixture_unit_no": 0,
    "barcode": "SN001",
    "status_key": "pass",
    "status": "通过",
    "result": 1,
    "started_at": "2026/12/18 10:00:00.000",
    "ended_at": "2026/12/18 10:01:00.000",
    "reason": "",
    "updated_at": "2026/12/18 10:01:00.000"
  }
}
```

### 8.4 状态计算规则

- 工位状态：`禁用 > 离线 > 在线`。
- 禁用状态和治具测试单元达到使用次数上限的状态只在对应进站校验模块开启时由 `/api/workpiece/check-in` 拦截；`test-start`、`test-end` 和 `/api/v1/test-results` 不做这些拦截。
- 条码槽位状态只由 `test-start` / `test-end` 决定；空槽或没有测试状态时为空闲。
- 通过/失败/取消超过页面配置的“空闲阈值”没有新测试时，槽位恢复为空闲；测试中不会自动超时。
- `/api/v1/test-results` 不修改工位状态和槽位状态；`fixture_usage.track` 生效且成功写入新报告时按治具测试单元累计使用次数，重复幂等上传不计，计量独立于 `flow`。

---

## 9. 治具查询

### GET `/api/fixture/code`

设备通过治具识别编号查询对应治具码及完整治具信息。接口只读，不修改任何业务状态或看板状态。

请求参数：

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `fixture_number` | query | string | 是 | 治具识别编号；去除首尾空格后精确匹配 |

请求示例：

```http
GET /api/fixture/code?fixture_number=NB-NO-001
```

成功响应：

```json
{
  "success": true,
  "code": "200",
  "message": "查询成功",
  "data": {
    "fixture_code": "F-ICT-1",
    "fixture_name": "ICT治具",
    "fixture_number": "NB-NO-001",
    "fixture_model": "NB-ICT",
    "unit_count": 2,
    "enabled": true,
    "remark": "",
    "testunit_states": [
      {
        "fixture_unit_no": 0,
        "enabled": true,
        "usage_count": 12,
        "max_usage_count": 100,
        "usage_limit_reached": false
      },
      {
        "fixture_unit_no": 1,
        "enabled": true,
        "usage_count": 0,
        "max_usage_count": null,
        "usage_limit_reached": false
      }
    ]
  }
}
```

字段说明：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `fixture_code` | string | 治具码 |
| `fixture_name` | string | 治具名称 |
| `fixture_number` | string | 治具识别编号 |
| `fixture_model` | string（可为 null） | 治具型号 |
| `unit_count` | int | 测试单元数量，至少为 1 |
| `enabled` | bool | 治具总开关；停用时仍返回治具信息 |
| `remark` | string | 备注 |
| `testunit_states` | array | 每个测试单元的当前状态，按 `fixture_unit_no` 从 0 开始 |
| `testunit_states[].fixture_unit_no` | int | 测试单元序号（0 基） |
| `testunit_states[].enabled` | bool | 测试单元启停状态 |
| `testunit_states[].usage_count` | int | 已使用次数 |
| `testunit_states[].max_usage_count` | int（可为 null） | 使用次数上限，`null` 表示不限 |
| `testunit_states[].usage_limit_reached` | bool | 是否已达到使用次数上限 |

未找到响应（业务失败仍使用 HTTP 200）：

```json
{
  "success": false,
  "code": "404",
  "message": "未找到识别编号对应的治具",
  "data": null
}
```

识别编号命中多个未删除治具：

```json
{
  "success": false,
  "code": "409",
  "message": "识别编号对应多个治具，请维护唯一识别编号",
  "data": null
}
```

规则：

- 已删除治具按未找到处理，返回 `404`。
- 已禁用治具仍正常返回、`enabled=false`；设备、治具和测试单元禁用以及达到使用次数上限只在 `/api/workpiece/check-in` 拦截，本接口不拦截。
- 当前不对 `fixtures.fixture_number` 增加数据库唯一约束；查询命中多个未删除治具时返回业务冲突 `409`。
- 参数缺失、空字符串或全空白返回 HTTP 422；MES 内部异常返回 HTTP 500 且 `success=false`、`code="500"`。

---

## 10. 推荐调用顺序

```text
1. GET  /api/health                    确认服务在线
2. POST /api/device/heartbeat           启动后及周期上报在线
3. GET  /api/workpiece/context          按条码/载具查询当前在制上下文（无在制走首次入站）
4. POST /api/workpiece/inbound          无在制时首次入站，建立当前在制并取得工艺上下文
5. GET  /api/program                    按在制上下文获取程序元数据
6. GET  /programs/{filename}            下载 `.7z` 程序压缩包
7. POST /api/program/status             兼容上报程序版本/manifestHash/自检结果
8. GET  /api/fixture/code               按治具识别编号获取治具码与治具信息
9. POST /api/device/test-start          按治具测试单元开始测试
10. GET  /api/open-variables/query       按路径查询开放变量
11. PATCH /api/open-variables/update     批量设置/删除开放变量
12. POST /api/device/test-end            按治具测试单元反馈通过/失败/取消
13. POST /api/v1/test-results            上传整单完整测试报告
```

测试结果的状态推进（包括 `LOCK` / `END`）只更新工件状态和流转快照，不等同物理下线；当前在制清理由工位操作台的工件释放、载具解绑或无载具下线完成，测试报告和流转历史始终保留。

---

## 11. 不在设备端范围内的接口

以下接口属于原生 Web 管理页面，设备端不应调用：

- `/api/ui/master`
- `/api/ui/bindings`
- `/api/ui/program/*`
- `/api/ui/product/*`
- `/api/ui/interlock-check`
- `/api/ui/workbench/*`（含 `/api/ui/workbench/workpiece-release/batch`、`/api/ui/workbench/workpiece-downline/batch`、`/api/ui/workbench/tray-unbind/batch`）
- `/api/ui/open-variables`
- `/api/ui/dashboard`
- `/api/ui/stations/*`
- `/api/ui/unlock`（含 `/api/ui/unlock/batch`）
- `/api/ui/upstream`

这些接口用于工艺与资源、产品查询、工位操作台、看板展示和页面管理。
