# 测试报告幂等键改为 barcode|devicecode|testexecutetime

- 状态：已接受
- 日期：2026-12-28
- 替代：[ADR-0005](./0005-upload-idempotency-key.md)

## 背景

原业务幂等键为 `barcode + testexecutetime + devicecode + testlongtime`（ADR-0005）。`testlongtime` 是客户端上报的总耗时文本，实际运行中设备重算耗时（或客户端版本差异）会导致同一次测试的重试或重复上报在耗时字段上出现细微不一致，从而绕过防重、写入重复报告。

## 决策

`test_records.test_no` 的业务幂等键改为：

```text
<barcode>|<devicecode>|<testexecutetime>
```

- 三个字段先 `strip()`，再按上述分隔符拼接；`testexecutetime` 使用客户端原样上报的时间字符串，不重新格式化。
- `testlongtime`、`stationunit`、`programcode / programversion / programplanname`、明细内容、`isfinalreport` 均不参与幂等键。
- 相同键再次上传，无论其余字段是否不同，一律判定为重复报告并拒绝。
- 接口响应语义保持不变：重复上传仍返回 HTTP 200、`success=false`、`code="400"`、`message="测试报告上传失败：测试报告重复"`、`data=null`。
- 不改 `test_records` 表结构，`test_no` 仍为 `TEXT NOT NULL UNIQUE`；不改上传协议字段结构。

## 理由

- 防重键必须只由标识“哪块板、在哪台设备、何时测的”组成；耗时、工位号、程序字段都是报告内容，不是报告身份。
- 不使用随机 UUID：设备重试时无法携带同一 UUID，会直接绕过防重；也无需新增独立 UUID 报告标识字段。

## 旧数据

不回填、不迁移旧 `test_no`：历史记录保持旧格式原样，新上传写入新格式；没有按新键回查旧记录的迁移逻辑。

## 后果

- 设备端重试约定从“保持四个字段不变”改为“保持 `barcode / devicecode / testexecutetime` 三个字段不变”。
- 旧格式 `test_no` 与新格式并存于历史数据中，展示层无需特殊处理。