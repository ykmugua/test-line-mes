# MES 测试结果上传接口协议 V1.4（定稿）

|                    |                                    |
| :----------------: | :---------------------------------: |
|   **版本**   |                V1.4                |
|   **日期**   |             2026-11-18             |
|   **状态**   |                定稿                |
| **适用对象** | 测试机台客户端 / MES 服务端对接开发 |

> **总览说明：** 普通 string 字段空值用 `/` 代替；用于反查内部 ID 的业务快照传 `/` 时视为无值，跳过反查且对应 ID 写 NULL；身份键 barcode/componentcode/devicecode 不允许 `/`。服务端原样接收普通报告字段，但会校验 `testexecutetime` 格式以及 `result`、`TestResult`、`isfinalreport` 的整数 1/0 编码。上传接口不使用自定义请求头，业务幂等键由 `barcode|devicecode|testexecutetime` 组成（ADR-0036）。

---

## 目录

- [1. 概述](#1-概述)
- [2. 请求约定](#2-请求约定)
- [3. 请求体](#3-请求体)
  - [3.1 结构](#31-结构)
  - [3.2 顶层字段](#32-顶层字段)
  - [3.3 明细对象（details 元素）](#33-明细对象details-元素)
  - [3.4 请求体示例](#34-请求体示例)
- [4. 数据校验约定（客户端约束）](#4-数据校验约定客户端约束)
- [5. 响应体](#5-响应体)
  - [5.1 结构](#51-结构四项)
  - [5.2 字段定义](#52-字段定义)
  - [5.3 业务码码表](#53-业务码码表)
  - [5.4 成功响应示例](#54-成功响应示例)
  - [5.5 失败响应示例](#55-失败响应示例)
- [6. 判定规则](#6-判定规则)
- [7. 重试与幂等](#7-重试与幂等)
- [8. 当前实现约定](#8-当前实现约定)

---

## 1. 概述

| 项                | 内容                                       |
| ----------------- | ------------------------------------------ |
| 接口名称          | 测试结果上传                               |
| 请求方法          | **POST**                             |
| 请求路径          | `/api/v1/test-results`（以实际部署为准） |
| 请求 Content-Type | `application/json; charset=UTF-8`        |
| 响应 Content-Type | `application/json; charset=UTF-8`        |
| 字符编码          | UTF-8                                      |
| 认证              | **内网免认证**，不携带 Authorization |

---

## 2. 请求约定

- 仅使用标准 HTTP Header：`Content-Type: application/json; charset=UTF-8`。
- 不再要求 `x-device-sn`、`x-timestamp`、`x-request-id`。
- `devicecode` 直接取请求体字段，作为设备号；写入 `test_records.device_code`。
- 协议不再携带 `traycode`；测试报告不保存独立载具字段，载具绑定和流转只在 Flow 开启时由流转账本维护。
- 普通字段空字符串传 `/`；关键字段不允许 `/`。

**业务幂等键：**

```text
barcode|devicecode|testexecutetime
```

客户端超时重试必须复用这三个字段的原样值（strip 后一致即可）；服务端用该组合去重，`testlongtime`、明细、程序字段等差异不影响判重。

---

## 3. 请求体

### 3.1 结构

```json
{
  "barcode": "string",
  "componentcode": "string",
  "devicecode": "string",
  "stationunit": "string",
  "fixturecode": "string",
  "fixtureunit": "string",
  "programcode": "string",
  "programversion": "string",
  "programplanname": "string",
  "testexecutetime": "string",
  "result": 1,
  "testlongtime": "string",
  "details": [ { /* 明细对象 */ } ],
  "isfinalreport": 1
}
```

### 3.2 顶层字段

字段顺序与 [mesUploadTestDataFormat.json](mesUploadTestDataFormat.json) 保持一致。V1.4 起程序字段为 `programcode` / `programversion` / `programplanname`；`programname` 已废弃，请求体模型使用 `extra="forbid"`，继续上传旧字段会被拒绝（HTTP 422）。

| 字段                |  类型  |     必填     | 示例                             | 说明                                         |
| ------------------- | :----: | :----------: | -------------------------------- | -------------------------------------------- |
| `barcode`         | string | **是** | `71202011752609010004567V8083` | 产品条码（被测件唯一标识）                   |
| `componentcode`   | string | **是** | `L120201091`                   | 型号码                                       |
| `devicecode`      | string | **是** | `39C0-L2-1F-DIP16-FCT01`       | 设备编号，写入 `test_records.device_code`     |
| `stationunit`     | string | **是** | `0`                            | 设备工位序号（协议 0 基，界面显示值为其 `+1`），写入 `test_records.station_no`；整数字符串且须满足 `0 <= stationunit < station_count` |
| `fixturecode`     | string | **是** | `F1002`                        | 治具编号；未配置治具或空值时传 `/`           |
| `fixtureunit`     | string | **是** | `0`                            | 治具测试单元序号（协议 0 基），写入 `test_records.fixture_unit_no`；有治具时须在 `0..unit_count-1` 内，无治具时传 `/` |
| `programcode`     | string | **是** | `ICT_Program`                  | 程序号；无程序传 `/`                          |
| `programversion`  | string | **是** | `v1.0.0`                       | 程序版本；`programcode` 为 `/` 时必须为 `/`，否则必须为该程序下的未删除版本 |
| `programplanname` | string | **是** | `ICT-PLAN`                     | 程序计划名；可为 `/`（有程序无计划），非 `/` 时必须为该 `programcode + programversion` 下未删除的程序计划 |
| `testexecutetime` | string | **是** | `2025/4/22 13:55:35.123`       | 测试开始时间，格式 `yyyy/M/d HH:mm:ss.SSS` |
| `testlongtime`    | string | **是** | `00:00:06.300`                 | 总耗时，格式 `HH:mm:ss.SSS`                |
| `result`          | integer | **是** | `0`                            | 整单测试结论：`1=PASS`，`0=FAIL`             |
| `details`         | array | **是** | `[...]`                        | 测试明细列表，不得为 null，至少 1 个元素     |
| `isfinalreport`   | integer | **是** | `0`                            | 是否最终报告：`1=最终报告`，`0=非最终报告`       |

### 3.3 明细对象（details 元素）

| 字段              |  类型  |     必填     | 示例             | 说明                                          |
| ----------------- | :----: | :----------: | ---------------- | --------------------------------------------- |
| `TestItem`      | string | **是** | `测试温度`     | 测试项目名称                                  |
| `TestStep`      | string | **是** | `SOC_HW_ID2`   | 测试步骤/子项名称                             |
| `StandardValue` | string | **是** | `1.10`         | 标准值（字符串原样）                          |
| `UpperValue`    | string | **是** | `1.20`         | 上限值（字符串原样）                          |
| `LowerValue`    | string | **是** | `0.90`         | 下限值（字段名即 `LowerValue`，字符串原样） |
| `MeasureValue`  | string | **是** | `1.22`         | 实测值（字符串原样）                          |
| `MeasureUnit`   | string | 否     | `℃`            | 测量单位；无单位传 `/`                      |
| `TestResult`    | integer | **是** | `0`            | 单项判定：`1=通过`，`0=失败`                 |
| `TestBeginTime` | string | **是** | `13:55:35.123` | 步骤开始时间 `HH:mm:ss.SSS`（无日期） |
| `TestEndTime`   | string | **是** | `13:55:37.123` | 步骤结束时间 `HH:mm:ss.SSS`（无日期） |

### 3.4 请求体示例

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
  "isfinalreport": 1,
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
    },
    {
      "TestItem": "测试温度",
      "TestStep": "SOC_HW_ID2",
      "StandardValue": "1.10",
      "UpperValue": "1.20",
      "LowerValue": "0.90",
      "MeasureValue": "1.22",
      "MeasureUnit": "℃",
      "TestResult": 0,
      "TestBeginTime": "13:55:38.423",
      "TestEndTime": "13:55:41.423"
    }
  ]
}
```

---

## 4. 数据校验约定（客户端约束）

1. **禁止 null：** 请求体所有 string 字段禁止 null；`result`、`isfinalreport`、`TestResult` 必须为 JSON 整数 `1` 或 `0`，同样禁止 null、字符串和布尔值。
2. **空值用 `/`：** 仅普通 string 字段无值时用 `/` 代替；`result`、`isfinalreport`、`TestResult` 不使用 `/`。
3. **服务端校验：** 普通字段按字符串原样接收与存储；`result`、`isfinalreport`、`TestResult` 严格校验为整数 `1/0`，不接受 `PASS/FAIL`、`true/false` 字符串。
4. **details 非空：** `details` 数组不得为 null，至少包含 1 个明细对象。
5. **判定责任在客户端：** 顶层 `result` 与明细 `TestResult` 由客户端判定生成，MES 会校验其只能为 `1` 或 `0`；`isfinalreport` 只能为 `1` 或 `0`。非法值直接返回校验失败，不使用 `/` 占位。
6. **关键字段建议：** `barcode`、`devicecode`、`stationunit`、`testexecutetime` 为业务关键字段，客户端发送前应做非空校验，为空直接拦截报错，不建议用 `/` 兜底发送。

> **注意：** `/` 仅用于普通字段的空值占位；关键字段为空时必须拦截，不得兜底上报。

---

## 5. 响应体

### 5.1 结构

```json
{
  "success": true,
  "code": "200",
  "message": "测试报告上传成功",
  "data": null
}
```

### 5.2 字段定义

| 字段        |        类型        |     必返     | 示例        | 说明                                                                                                                                                     |
| ----------- | :-----------------: | :----------: | ----------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `success` |        bool        | **是** | `true`    | 业务是否成功                                                                                                                                             |
| `message` |       string       | **是** | `success` | 提示信息，失败时给出原因                                                                                                                                 |
| `code`    |       string       | **是** | `200`     | 字符串业务状态码（码表见 5.3）                                                                                                                                 |
| `data`    | object（可为 null） | **是** | `null`    | 结果附加数据。字段类型为 object，允许 null，当前实际返回 null。将来若有结构化数据，返回 object，客户端需同时容忍 null 与 object 两种形态，并容忍未知字段 |

> **JSON Schema 语义：** `data` 仅允许 object 或 null，不允许 string / array / number / bool；客户端解析时必须同时容忍 null 与 object，并忽略未知字段。

### 5.3 业务码码表

| code | 含义                                         | 客户端是否重试 |
| :-------: | -------------------------------------------- | :------------: |
| `"200"` | 成功 | — |
| `"400"` | 上传失败；参数错误、明细非法或幂等校验失败 | 否，修正数据后重传 |
| `"500"` | MES 内部异常（HTTP 500），响应体仍为统一信封 | 可重试，复用同一业务防重键 |

### 5.4 成功响应示例

```json
{
  "success": true,
  "code": "200",
  "message": "测试报告上传成功",
  "data": null
}
```

### 5.5 失败响应示例

```json
{
  "success": false,
  "code": "400",
  "message": "测试报告上传失败",
  "data": null
}
```

---

## 6. 判定规则

1. **HTTP 层：** HTTP 非 2xx → 传输层失败，可重试（超时 / 5xx）。
2. **业务层：** HTTP 2xx 后看 `success`：
   - `success == true` → 成功。
   - `success == false` → 失败，按 `code` 决定是否重试（见码表）。
3. **判定责任：** 单项通过性与整单结论由客户端生成；MES 校验时间格式以及 `result`、`TestResult`、`isfinalreport` 是否为合法整数 `1/0`。

完整判定流程如下：

```mermaid
flowchart TD
    A["收到响应"] --> B{"HTTP 状态为 2xx？"}
    B -->|否| C["传输层失败：超时或 HTTP 5xx（含 code 500），可用同一幂等键重试"]
    B -->|是| D{"success 为 true？"}
    D -->|是| E["业务成功：code=200"]
    D -->|否| F{"code 为 400？"}
    F -->|是| H["业务失败：按 message 修正数据或识别重复报告"]
```

---

## 7. 重试与幂等

| 场景 | 是否重试 | 说明 |
| --- | --- | --- |
| 网络异常 / 超时 / HTTP 5xx | 可重试 | 必须复用同一业务幂等键 |
| HTTP 200、`success=false`、`code="400"` | 否 | 参数、业务编号、明细或幂等校验失败；按 `message` 修正 |
| 重试后返回“测试报告重复” | 停止重试 | 说明首次提交已成功落库，不要继续重复发送 |

- **业务防重键：** `barcode|devicecode|testexecutetime`（三字段 strip 后拼接，`testexecutetime` 使用客户端原样字符串）。
- 服务端用 `test_records.test_no` 保存该业务防重键并唯一约束。
- 建议重试次数不超过 3 次，退避间隔 `1s / 2s / 3s`。

---

## 8. 当前实现约定

- 请求路径：`POST /api/v1/test-results`，默认服务地址 `http://<服务器内网IP>:8000`。
- 响应码：`"200"` 成功，`"400"` 业务失败；`message` 返回具体原因。
- 请求体字段顺序与示例文件 [mesUploadTestDataFormat.json](mesUploadTestDataFormat.json) 保持一致。
- 服务端写入 `test_records` 与 `test_record_details`，并保存六程序字段快照（`program_id` / `program_code` / `program_version_id` / `program_version` / `program_plan_id` / `program_plan_name`）。`test_report` 关闭时返回 `success=false`、`code="403"`，不产生部分写入。
- 整单 `result` 决定工件 PASS/FAIL/锁定/流转推进，明细 `TestResult` 只记录细节和失败步骤。`flow` 开启时，测试报告、明细、已启用的治具计量与流程动作在同一事务提交，并写入流程核心账本；`upload.fail_lock` / `upload.fail_offline` / `upload.pass_advance_step` 控制可选联动。同一条码历史补传（解析后本次时间早于已有最新 `test_execute_time`）仍写报告/明细、累计使用次数并计入统计，但跳过流程联动，不覆盖当前工件与流转状态。`flow` 关闭时仍写报告与明细，`workpiece_id` 为 `NULL`，不读写任何 `flow_*` 表，也不要求流程/工序路线配置。
- 每次成功写入一条新的整单报告时，若独立 `fixture_usage.track` 模块生效，服务端对报告对应的 `fixture_id + fixture_unit_no` 增加 1 次使用次数；`result=1/0` 均计入，一条整单报告只计 1 次，不按 `details` 条数计，重复幂等上传不增加。该计量只依赖 `test_report`，不依赖 `flow`。
- 服务端按设备编号校验 `stationunit`（协议 0 基整数）满足 `0 <= stationunit < station_count`；`flow` 开启时按当前工序的设备型号 + 工位号（0 基）查找工位治具配置，配置了治具时校验治具型号和 `fixtureunit`（须满足 `0 <= fixtureunit < unit_count`），未配置治具时要求 `fixturecode`、`fixtureunit` 均为 `/`。
- 上传协议不携带 `traycode`，测试报告不保存载具字段。

---

*版本：V1.4 | 最后同步：2026-12-29*
