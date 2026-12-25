# ADR-0029 设备端 API 统一业务响应信封

## 状态

Accepted

## 背景

设备端接口此前存在多种响应形态：

- `GET /api/health`、`GET /api/program`、`POST /api/program/status`、`POST /api/device/heartbeat`、`POST /api/device/test-start`、`POST /api/device/test-end` 直接返回业务对象；
- `GET/PATCH /api/open-variables/*` 返回 `{code, data}` / `{code, msg}`；
- `POST /api/workpiece/check-in`、`POST /api/v1/test-results` 和新增的 `GET /api/fixture/code` 使用 `{success, code, message, data}`。

设备端需要为不同接口编写多套解析与错误处理逻辑，文档和测试也难以形成统一约定。需要明确一套适用于全部设备端 JSON 接口的正式响应规则。

## 决策

- 除程序文件下载 `GET /programs/{filename}` 外，所有设备端 JSON 接口统一返回四字段业务信封：

  ```json
  {
    "success": true,
    "code": "200",
    "message": "成功",
    "data": {}
  }
  ```

- `success` 为布尔值；`code` 为字符串业务状态码；`message` 为人类可读提示；`data` 为接口数据，允许任意 JSON 值或 `null`，各接口在自身章节定义具体结构，客户端需容忍未知字段。
- 业务状态码统一使用：

  | code | HTTP 状态 | 含义 |
  | --- | --- | --- |
  | `"200"` | 200 | 业务成功 |
  | `"400"` | 200 | 参数或业务校验失败 |
  | `"404"` | 200 | 业务资源不存在 |
  | `"409"` | 200 | 业务冲突 |
  | `"500"` | 500 | MES 内部异常 |

- 业务失败使用 HTTP 200 + `success=false`，设备只以 `success` 判断业务成败，再按 `code` 和 `message` 处理。
- 请求体/查询参数格式校验失败由 FastAPI 返回 HTTP 422；MES 内部异常返回 HTTP 500，响应体仍使用统一信封且 `code="500"`。
- 程序文件下载是二进制流接口：成功返回文件流，失败沿用 HTTP 状态码，不使用业务信封；该例外在设备端 API 文档中明确记录。
- 该约定适用于设备端接口（`/api/health`、`/api/program`、`/api/program/status`、`/api/v1/test-results`、`/api/workpiece/check-in`、`/api/open-variables/query`、`/api/open-variables/update`、`/api/device/heartbeat`、`/api/device/test-start`、`/api/device/test-end`、`/api/fixture/code`）；`/api/ui/*` 属于页面接口，不属于本约定范围。
- 公共信封构造与 `ServiceError` 映射集中在 `src/py_server/api/device_response.py`；新增设备端 JSON 接口必须复用该约定。

## 后果

- 设备端只需实现一套响应解析逻辑；成功数据统一从 `data` 读取，业务失败统一从 `success=false` 判断。
- 旧设备端调用方需要按新响应结构调整现有 `/api/health`、`/api/program`、`/api/program/status`、`/api/open-variables/*`、`/api/device/heartbeat`、`/api/device/test-start`、`/api/device/test-end` 的解析代码。
- 页面接口 `/api/ui/*` 保持既有响应格式；开放性变量页面同时兼容设备端新信封与 `/api/ui/open-variables` 的页面格式。
- 统一约定写入 `docs/protocols/设备端API文档.md` 的通用约定，测试覆盖统一信封、业务失败、参数错误和内部异常路径。
