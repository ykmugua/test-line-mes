# ADR-0030 测试结果字段统一采用 0/1 INTEGER 编码

## 状态

Accepted

## 背景

测试结果相关字段此前使用文本编码：

- `test_records.result` 为 `TEXT`，取值 `PASS` / `FAIL`；
- `test_records.is_final_report` 为 `TEXT`，取值 `true` / `false`；
- `test_record_details.test_result` 为 `TEXT`，取值 `true` / `false`；
- `flow_product_overview.last_test_result` 为 `TEXT`，取值 `PASS` / `FAIL`。

设备上传协议也使用 `PASS/FAIL`、`true/false` 字符串。数据库布尔语义、协议枚举和查询筛选之间需要反复字符串转换，类型约束不统一，也不利于直接按整数进行统计和过滤。用户明确要求除页面展示文字外，数据库、上传协议、内部数据和查询接口统一采用整数 `1/0`。

## 决策

- 统一编码：
  - `test_records.result`：`INTEGER NOT NULL`，`1=PASS`、`0=FAIL`，约束 `IN (0,1)`；
  - `test_records.is_final_report`：`INTEGER NOT NULL DEFAULT 0`，`1=最终报告`、`0=非最终报告`，约束 `IN (0,1)`；
  - `test_record_details.test_result`：`INTEGER NOT NULL`，`1=通过`、`0=失败`，约束 `IN (0,1)`；
  - `flow_product_overview.last_test_result`：`INTEGER NULL`，`1=PASS`、`0=FAIL`，约束 `NULL OR IN (0,1)`。
- 上传协议 V1.4：
  - `result`、`isfinalreport`、`TestResult` 只接受 JSON 整数 `1/0`，使用严格整数校验，不接受旧字符串、布尔值或 `null`；
  - `result`/`isfinalreport`/`TestResult` 取其他整数时按业务校验失败拒绝。
- 内部数据和查询 API：
  - 内部业务常量、查询结果和筛选参数统一使用 `1/0`；
  - 产品查询 API 的 `result`、`is_final_report`、`test_result` 返回整数，`result` / `is_final_report` 筛选参数只接受 `0/1`；
  - `flow_product_overview.last_test_result` 保存整数；工件状态 `workpiece_status` 和流转状态 `flow_status` 仍使用文本状态枚举，不作为测试结果列处理。
- 页面与 CSV：
  - UI 在展示层把 `1/0` 格式化为原有文字（PASS/FAIL、是/否、通过/失败），页面显示不变；
  - CSV 模板继续通过 `bool:` 转换把 `1/0` 格式化为文字，输出内容保持可读。
- 旧库迁移：
  - 启动时自动重建相关表并把旧文本值转为 `1/0`：`PASS/1 → 1`、`FAIL/0 → 0`、`true/1 → 1`、`false/0 → 0`；
  - 保留原主键、外键关系和子表引用；
  - 遇到无法识别的旧值使迁移报错中止，不静默丢弃或猜测。
- 历史 ADR 与文档中出现的 `PASS/FAIL`、`true/false` 作为当时协议语义保留；本 ADR 起，新实现和新增文档统一采用 `1/0` 编码。

## 后果

- 数据库和查询层不再依赖字符串结果值；筛选 `0/1` 可直接使用索引/整数比较。
- 旧设备端上传客户端必须将 `result`、`isfinalreport`、`TestResult` 调整为 JSON 整数 `1/0`，否则返回 HTTP 422。
- 产品查询前后端和看板统计需要识别 `1/0`；页面显示文案保持兼容。
- 旧库升级由 schema 迁移自动完成；迁移前的文本数据不会丢失。
