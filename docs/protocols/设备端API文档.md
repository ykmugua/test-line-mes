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
| 程序状态 | POST | `/api/program/status` | 上报设备当前程序版本、SHA256、自检结果 |
| 测试上报 | POST | `/api/v1/test-results` | 上传 V1.4 整单测试报告（不修改看板监控状态） |
| 进站校验 | POST | `/api/workpiece/check-in` | 扫描产品后的只读进站资格校验 |
| 开放变量 | GET | `/api/open-variables/query` | 按点分路径读取三层开放变量 |
| 开放变量 | PATCH | `/api/open-variables/update` | 批量设置/删除三层开放变量 |
| 设备状态 | POST | `/api/device/heartbeat` | 上报工位心跳并获取在线/禁用状态 |
| 测试生命周期 | POST | `/api/device/test-start` | 按治具测试单元上报测试开始，槽位显示测试中 |
| 测试生命周期 | POST | `/api/device/test-end` | 按治具测试单元上报测试结束：1=通过、0=失败、-1=取消 |

所有响应均为 JSON；除程序文件下载外，错误由 FastAPI 标准响应或业务信封返回。

---

## 2. 通用约定

- Content-Type：`application/json; charset=UTF-8`。
- 内网免认证，不携带 `Authorization`。
- 上传测试报告不再使用 `x-device-sn`、`x-timestamp`、`x-request-id` 三个自定义请求头。
- 设备号在测试报告上传和进站校验接口中用 `devicecode` 表达；心跳、测试开始、测试结束接口使用 `device_id`。工位序号统一用 `stationunit`，治具测试单元序号统一用 `fixtureunit`，均不是工件条码 `barcode`。
- **协议序号从 0 开始**：`stationunit` 取值范围为 `0..station_count-1`，`fixtureunit` 取值范围为 `0..unit_count-1`（无治具时传 `/`）。例如界面上的“工位 1、测试单元 1”对应协议里的 `"stationunit": "0"`、`"fixtureunit": "0"`（心跳/测试开始/结束接口为整数 `0`）；`station_count`、`unit_count` 等数量字段仍从 1 起步。
- 普通字段空值传 `/`；测试报告上传的 `devicecode`、`barcode`、`result`、`isfinalreport`、`testexecutetime` 等关键字段不允许 `/`。

---

## 3. 连通性

### GET `/api/health`

检查 API 服务是否在线，同时返回当前主库路径。

响应示例：

```json
{
  "status": "ok",
  "time": "2026/11/27 09:00:00.000",
  "database": "E:\\personal\\xqk\\test-line-mes\\data\\mes.db"
}
```

---

## 4. 程序下发

### 4.1 GET `/api/program`

按设备号拉取程序元数据。若设备绑定多个产品，必须传 `product`。

| 参数 | 位置 | 必填 | 说明 |
| --- | --- | --- | --- |
| `device_id` | query | 是 | 设备号 |
| `product` | query | 否 | 产品型号；设备绑定多个产品时必填 |

响应示例：

```json
{
  "device_id": "TEST-01",
  "product": "P-1001",
  "program_version": "v1.2.0",
  "download_url": "http://192.168.1.50:8000/programs/TEST-01_v1.2.0.zip",
  "sha256": "压缩包SHA256（仅用于下载完整性校验）",
  "manifest_hash": "manifestHash（用于判断程序内容是否变化）",
  "last_pull_at": "2026/11/27 09:00:00.000",
  "server_time": "2026/11/27 09:00:01.000"
}
```

主要错误：

- `400`：参数为空，或设备绑定多个产品但未指定 `product`
- 404：程序主数据或程序版本不存在

设备端更新判断：

1. 用本地 `manifest-sha256.json` 的 `manifestHash` 与 `manifest_hash` 比较，相同则不下载。
2. 不同则按 `download_url` 下载压缩包；`manifestHash` 已随程序元数据返回，无需从 MES 下载 manifest 文件。
3. 下载完成后用 `sha256` 校验压缩包是否完整；该值不用于判断程序内容版本。

### 4.2 GET `/programs/{filename}`

下载程序压缩包。`filename` 取 `/api/program` 返回的 `download_url` 文件名部分。

响应：二进制文件流，`Content-Disposition` 带原文件名。

主要错误：

- `404`：程序文件不存在

### 4.3 POST `/api/program/status`

设备下载/加载程序后上报当前程序状态。可信性判定依赖此接口；V1.4 测试报告本身没有 SHA256 字段。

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
| `product` | string | 否 | 产品型号 |
| `program_version` | string | 否 | 当前加载版本；兼容 `version` / `reported_version` |
| `manifest_hash` | string | 否 | 当前程序 manifestHash；兼容 `manifestHash` / `reported_manifest_hash` |
| `sha256_ok` | bool | 否 | 自检结果；兼容 `checksum_ok` / `verified` |
| `reported_at` | datetime | 否 | 上报时间；兼容 `timestamp` / `loaded_at` |

响应示例：

```json
{
  "device_id": "TEST-01",
  "product": "P-1001",
  "trusted": true,
  "can_produce": true,
  "reason": "",
  "binding_version": "v1.2.0",
  "binding_manifest_hash": "manifestHash",
  "reported_version": "v1.2.0",
  "reported_manifest_hash": "manifestHash",
  "checked_at": "2026/11/27 09:00:02.000"
}
```

---

## 5. 测试报告上传

### POST `/api/v1/test-results`

上传 V1.4 整单测试报告。接口不使用自定义请求头，只要求标准 `Content-Type: application/json`。此接口写入测试报告、测试履历、工序流转和统计；每次成功写入新报告时，对报告对应的治具测试单元增加 1 次使用次数（PASS/FAIL 均计入，重复幂等上传不计）。此接口不改变看板卡片上的工位状态或条码槽位状态，也不因设备、工位、治具、治具测试单元禁用或达到使用次数上限而拦截；监控状态由 `test-start` / `test-end` 控制。

业务防重键：

```text
barcode + testexecutetime + devicecode + testlongtime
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
  "programname": "TEST-DUT-001",
  "programversion": "V0.0.2",
  "testexecutetime": "2025/4/22 13:55:35.123",
  "testlongtime": "00:00:06.300",
  "result": "FAIL",
  "details": [
    {
      "TestItem": "测试温度",
      "TestStep": "SOC_HW_ID1",
      "StandardValue": "1.10",
      "UpperValue": "1.20",
      "LowerValue": "0.90",
      "MeasureValue": "1.12",
      "MeasureUnit": "℃",
      "TestResult": "true",
      "TestBeginTime": "13:55:35.123",
      "TestEndTime": "13:55:37.123"
    }
  ],
  "isfinalreport": "false"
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
| `programname` | string | 是 | 程序名称 |
| `programversion` | string | 是 | 程序版本 |
| `testexecutetime` | string | 是 | 测试开始时间，`yyyy/M/d HH:mm:ss.SSS` |
| `testlongtime` | string | 是 | 总耗时，`HH:mm:ss.SSS` |
| `result` | string | 是 | 整单结论，`PASS` / `FAIL` |
| `details` | array | 是 | 测试明细，至少 1 条 |
| `isfinalreport` | string | 是 | 是否最终报告，`true` / `false` |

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
| `TestResult` | 单项判定，`true` / `false` |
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

字段顺序与 `docs/protocols/mesUploadTestDataFormat.json` 保持一致。完整约束见 [MES上传接口文档.md](MES上传接口文档.md)。

---

## 6. 放行判定

### 6.1 POST `/api/workpiece/check-in`

设备扫描产品条码后调用。本接口只查询和校验，不执行真正进站：不修改 `flow_active_components` / `flow_product_overview`，不写流转历史，不改变产品工序，不修改载具绑定或测试报告，也不修改看板监控状态。

请求体：

```json
{
  "barcode": "71202011752609010004567V8083",
  "devicecode": "39C0-L2-1F-DIP16-FCT01",
  "stationunit": "0",
  "fixturecode": "F1002",
  "fixtureunit": "0",
  "traycode": "T02001"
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

校验顺序：参数检查 → 产品/在制信息 → 工艺配置 → 当前工序/工艺路线 → 工序资源 → 设备注册与工位范围 → 设备与工位启用状态 → 当前设备型号 + 工位治具配置 → 治具注册、型号、治具启用状态、`fixtureunit` 范围、测试单元启用状态与使用次数上限（工位配置了治具型号时才检查，否则要求 `fixturecode=/`、`fixtureunit=/`） → 载具型号（工序配置了载具型号时才检查） → 既有锁定/FAIL/前道放行规则。空值按 `/` 上报；未配置治具或载具型号时，不检查对应主数据。设备、工位、治具、治具测试单元禁用以及达到使用次数上限只在本接口拦截；`test-start`、`test-end` 和报告上传不拦截这些状态。

## 7. 开放性变量

开放变量以单个三层 JSON 文档维护，路径使用点分表示法，最多三层，不支持数组下标路径。

### 7.1 GET `/api/open-variables/query`

| 参数 | 位置 | 必填 | 说明 |
| --- | --- | --- | --- |
| `path` | query | 否 | 点分路径；不传返回完整 JSON |

成功响应：

```json
{ "code": 0, "data": "hello" }
```

路径不存在：

```json
{ "code": 404, "msg": "path \"a.b.xxx\" not found" }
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
{ "code": 0, "data": { "a": { "b": { "c": "world" } } } }
```

错误码：`0` 成功，`400` 参数错误，`404` 路径不存在，`500` 内部错误。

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
  "device_id": "D100-1",
  "station_no": 0,
  "enabled": true,
  "online": true,
  "status": "在线",
  "heartbeat_timeout_seconds": 90,
  "last_seen_at": "2026/12/18 10:00:00.000"
}
```

工位被禁用时返回：

```json
{
  "device_id": "D100-1",
  "station_no": 0,
  "enabled": false,
  "online": false,
  "status": "禁用",
  "heartbeat_timeout_seconds": 90,
  "last_seen_at": "2026/12/18 10:00:00.000"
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
  "device_id": "D100-1",
  "station_no": 0,
  "fixture_unit_no": 0,
  "barcode": "SN001",
  "status": "测试中",
  "status_key": "testing",
  "started_at": "2026/12/18 10:00:00.000"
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

### 8.4 状态计算规则

- 工位状态：`禁用 > 离线 > 在线`。
- 禁用状态和治具测试单元达到使用次数上限的状态只在 `/api/workpiece/check-in` 拦截；`test-start`、`test-end` 和 `/api/v1/test-results` 不做这些拦截。
- 条码槽位状态只由 `test-start` / `test-end` 决定；空槽或没有测试状态时为空闲。
- 通过/失败/取消超过页面配置的“空闲阈值”没有新测试时，槽位恢复为空闲；测试中不会自动超时。
- `/api/v1/test-results` 不修改工位状态和槽位状态；成功写入新报告时按治具测试单元累计使用次数，重复幂等上传不计。

---

## 9. 推荐调用顺序

```text
1. GET  /api/health                    确认服务在线
2. POST /api/device/heartbeat           启动后及周期上报在线
3. GET  /api/program                   获取程序元数据
4. GET  /programs/{filename}           下载程序压缩包
5. POST /api/program/status             上报当前程序版本/manifestHash/自检结果
6. POST /api/device/test-start          按治具测试单元开始测试
7. GET  /api/open-variables/query       按路径查询开放变量
8. PATCH /api/open-variables/update     批量设置/删除开放变量
9. POST /api/device/test-end            按治具测试单元反馈通过/失败/取消
10. POST /api/v1/test-results            上传整单完整测试报告
```

终端测试结果（`LOCK` / `END`）会自动清除当前在制状态；测试报告和流转历史不会被删除。

---

## 10. 不在设备端范围内的接口

以下接口属于原生 Web 管理页面，设备端不应调用：

- `/api/ui/master`
- `/api/ui/bindings`
- `/api/ui/program/*`
- `/api/ui/product/*`
- `/api/ui/interlock-check`
- `/api/ui/workbench/*`
- `/api/ui/open-variables`
- `/api/ui/dashboard`
- `/api/ui/stations/*`
- `/api/ui/unlock`
- `/api/ui/upstream`

这些接口用于工艺与资源、产品查询、工位操作台、看板展示和页面管理。
