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
- 设备号在测试报告上传和进站校验接口中用 `devicecode` 表达；心跳、测试开始、测试结束接口使用 `device_id`。工位序号统一用 `stationunit`，治具测试单元序号统一用 `fixtureunit`，均不是工件条码 `barcode`。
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

读取当前启用的程序版本及其程序清单。当前代码已移除设备-产品程序绑定表，`device_id` 仍为必填但只用于请求校验和回显，不再决定设备绑定；`product` 是兼容筛选项，按 `programs.program_name` 精确过滤。

| 参数 | 位置 | 必填 | 说明 |
| --- | --- | --- | --- |
| `device_id` | query | 是 | 设备号；当前只用于响应回显，不参与绑定或权限判断 |
| `product` | query | 否 | 按 `programs.program_name` 精确过滤的兼容参数；不传时返回最新启用的程序版本 |

响应示例：

```json
{
  "success": true,
  "code": "200",
  "message": "查询成功",
  "data": {
    "device_id": "TEST-01",
    "product": "P-1001",
    "program_version": "v1.2.0",
    "download_url": "http://192.168.1.50:8000/programs/TEST-01_v1.2.0.7z",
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
    "last_pull_at": "2026/11/27 09:00:00.000",
    "server_time": "2026/11/27 09:00:01.000"
  }
}
```

说明：

- 当前只查询未删除且启用的程序和程序版本，按 `program_versions.id` 倒序取第一条；没有设备-产品绑定过滤。
- 程序版本上传只接受 `.7z`；压缩包根目录就是程序根目录，不剥离唯一的顶层文件夹。
- `manifest` 由服务端从 `.7z` 解压后的全部文件计算：忽略根目录 `manifest-sha256.json`，路径使用相对路径和 `/`，按 Python 默认 `sorted()` 排序，文件摘要使用大写 SHA-256，拼接 `path:sha256` 后用 `\n` 连接（末尾无换行），再对 UTF-8 字节计算 SHA-256 并大写得到 `manifestHash`。
- 旧版本或没有程序清单的版本返回 `manifest: null`，同时保留可能已有的 `manifest_hash`；当前启动迁移不回填旧版本清单。
- `sha256` 是上传压缩包本身的 SHA-256，仅用于下载完整性校验；`manifestHash` 用于判断程序内容是否变化。
- 当前没有匹配结果时仍返回 `success=true`、`code="200"`，`data` 中 `program_version`、`download_url`、`sha256`、`manifest_hash` 为空字符串，`manifest` 为 `null`。

主要错误：

- 参数缺失或格式错误：HTTP 422
- MES 内部异常：HTTP 500 + `success=false`、`code="500"`
- 业务校验失败按统一业务信封返回 HTTP 200 + `success=false`

设备端更新判断：

1. 比较本地程序内容指纹与 `manifest_hash`（或 `manifest.manifestHash`），相同则不下载。
2. 不同则按 `download_url` 下载 `.7z` 压缩包，并用 `sha256` 校验压缩包是否完整。
3. 解压到程序根目录后，使用与 `src/py_server/domain/program_manifest.py` 相同的算法计算本地 `manifestHash`；不要把压缩包内可选的 `manifest-sha256.json` 作为计算输入。`sha256` 不用于判断程序内容版本。

### 4.2 GET `/programs/{filename}`

下载 `.7z` 程序压缩包。`filename` 取 `/api/program` 返回的 `download_url` 文件名部分。

响应：二进制文件流，`Content-Disposition` 带原文件名。该接口不使用业务信封；文件不存在返回 HTTP 404。

主要错误：

- `404`：程序文件不存在

### 4.3 POST `/api/program/status`

设备下载/加载程序后可继续上报当前程序状态，以兼容既有设备客户端。当前代码已移除设备-产品程序绑定表，评估函数固定返回可信，不比较 `program_version`、`manifest_hash` 或 `sha256_ok`，也不写绑定状态日志。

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

上传 V1.4 整单测试报告。接口不使用自定义请求头，只要求标准 `Content-Type: application/json`；`result`、`isfinalreport`、`TestResult` 只接受 JSON 整数 `1/0`；旧字符串、布尔值或 `null` 返回 HTTP 422，超出 `0/1` 范围的整数返回业务失败 `400`。此接口写入测试报告、测试履历、工序流转和统计；每次成功写入新报告时，对报告对应的治具测试单元增加 1 次使用次数（`result=1/0` 均计入，重复幂等上传不计）。此接口不改变看板卡片上的工位状态或条码槽位状态，也不因设备、工位、治具、治具测试单元禁用或达到使用次数上限而拦截；监控状态由 `test-start` / `test-end` 控制。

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

校验顺序：参数检查 → 产品/在制信息 → 组件可用工艺（组件在工艺每个工序下至少有一条有效组件程序绑定） → 当前工序/工艺路线 → 工序设备型号与工位治具配置 → 设备注册与工位范围 → 设备与工位启用状态 → 当前设备型号 + 工位治具配置 → 治具注册、型号、治具启用状态、`fixtureunit` 范围、测试单元启用状态与使用次数上限（工位配置了治具型号时才检查，否则要求 `fixturecode=/`、`fixtureunit=/`） → 载具型号（工序配置了载具型号时才检查） → 既有锁定/FAIL/前道放行规则。空值按 `/` 上报；未配置治具或载具型号时，不检查对应主数据。设备、工位、治具、治具测试单元禁用以及达到使用次数上限只在本接口拦截；`test-start`、`test-end` 和报告上传不拦截这些状态。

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
- 禁用状态和治具测试单元达到使用次数上限的状态只在 `/api/workpiece/check-in` 拦截；`test-start`、`test-end` 和 `/api/v1/test-results` 不做这些拦截。
- 条码槽位状态只由 `test-start` / `test-end` 决定；空槽或没有测试状态时为空闲。
- 通过/失败/取消超过页面配置的“空闲阈值”没有新测试时，槽位恢复为空闲；测试中不会自动超时。
- `/api/v1/test-results` 不修改工位状态和槽位状态；成功写入新报告时按治具测试单元累计使用次数，重复幂等上传不计。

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
3. GET  /api/program                   获取程序元数据
4. GET  /programs/{filename}           下载 `.7z` 程序压缩包
5. POST /api/program/status             兼容上报程序版本/manifestHash/自检结果
6. GET  /api/fixture/code              按治具识别编号获取治具码与治具信息
7. POST /api/device/test-start          按治具测试单元开始测试
8. GET  /api/open-variables/query       按路径查询开放变量
9. PATCH /api/open-variables/update     批量设置/删除开放变量
10. POST /api/device/test-end            按治具测试单元反馈通过/失败/取消
11. POST /api/v1/test-results            上传整单完整测试报告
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
- `/api/ui/workbench/*`
- `/api/ui/open-variables`
- `/api/ui/dashboard`
- `/api/ui/stations/*`
- `/api/ui/unlock`
- `/api/ui/upstream`

这些接口用于工艺与资源、产品查询、工位操作台、看板展示和页面管理。
