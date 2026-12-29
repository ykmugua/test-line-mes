# Database to CSV Conversion Protocol

本文档定义“测试报告查询”页面中单条测试记录的 CSV 导出规则。模板只负责描述输出格式；报告数据来自 `test_records`，明细数据来自 `test_record_details`，由查询仓储读取后传给 `report_csv_export`，模板渲染本身不直接访问数据库。

## 1. 基本结构

模板支持两种区域混合使用，并使用同一种分隔符（逗号或 Tab）：

### 1.1 报告头部（标签: 值 格式）

```csv
标签1,<barcode>
标签2,<fixture_code>
```

- 每行一个“标签 + 分隔符 + 占位符”
- 标签为固定文字，占位符按规则取值
- 适合报告头部的键值对信息

### 1.2 明细表格（标准表格格式）

```csv
列名1,列名2,列名3
<test_item>,<test_step>,<measure_value>
```

- 第一行为表头（固定文字）
- 第二行及后续为数据行（使用占位符）
- 列顺序由书写顺序决定

### 1.3 模板目录与选择

- 默认模板目录：`data/db_to_csv_template/`
- 目录下每个 `*.csv` 文件都是一个可选模板，页面按文件名排序显示。
- 可通过环境变量 `MES_TEST_REPORT_CSV_TEMPLATE_DIR` 指向其他模板目录。
- 新增模板只需复制一个 CSV 文件到目录并修改表头、标签和占位符，不需要修改代码。仓库内可参考 [示例模板.csv](示例模板.csv)，该文件与 `data/db_to_csv_template/测试报告格式.csv` 使用同一套字段口径。
- 页面会识别模板使用逗号还是 Tab 分列；下载文件统一输出为 UTF-8 BOM 编码的标准逗号 CSV，便于 Excel 直接打开中文内容。

---

## 2. 占位符规则

占位符使用尖括号包裹字段名，管道符用于追加默认值和转换：

| 写法 | 含义 | 示例 |
| --- | --- | --- |
| 尖括号包裹字段名 | 取字段值，空值输出 `/` | `<barcode>` |
| 字段名、默认值、转换三者组合 | 按管道符分隔 | 见下方示例 |

- 自定义空值：`<fixture_code|/>`
- 布尔映射：`<is_final_report|/|bool:是/否>`
- 单字段运算：`<measure_value|/|math:*0.8>`
- 日期格式化：`<test_execute_time|/|date:YYYY-MM-DD>`
- 时间偏移：`<create_time|/|datetime:+8h>`
- 双字段运算：`<upper_value - lower_value>`
- 时间差：`<test_end_time - test_begin_time>`
- 同单元格拼接：`ORD-<id>_<test_no>`

- **序号占位符显示规则**：数据库与接口内部的 `station_no`（工位）和 `fixture_unit_no`（治具测试单元）是 0 基值，但单独使用字段占位符 `<station_no>`、`<fixture_unit_no>`（含默认值/转换写法，如 `<fixture_unit_no|/>`）时会自动输出人类可读的 **1 基序号**（内部值 `+1`，空值仍按空值规则处理）；若写在双字段表达式（如 `<upper_value - lower_value>`）中，则按数据库原始 0 基数值参与计算。
- 每个占位符中的字段名必须是当前 `test_records` 或 `test_record_details` 中存在的列；不存在的字段即使写入模板也只会按空值处理。

---

## 3. 日期格式说明

| 格式 | 示例输出 |
| --- | --- |
| `YYYY-MM-DD` | 2024-05-20 |
| `YYYY/MM/DD` | 2024/05/20 |
| `YYYY-MM-DD HH:mm:ss` | 2024-05-20 14:30:00 |
| `YYYYMMDD` | 20240520 |
| `DD-MM-YYYY` | 20-05-2024 |

### 3.1 时间加减

支持完整日期时间和纯时间两种形式：

- 完整日期时间：`2026-12-14 14:30:00`、`2026/12/14 14:30:00.123`
- 纯时间：`14:30:00`、`14:30:00.123`
- 时间差输出为 `HH:MM:SS`，有小数秒时输出 `HH:MM:SS.mmm`；超过 24 小时时小时位继续累加。
- `datetime:` 偏移支持 `d`、`h`、`m`、`s`、`ms`，可组合，例如 `+1d12h30m`。
- 完整日期时间可以直接加减 `HH:MM:SS` 时长字段，例如 `<test_execute_time + test_long_time>`。

示例：

```text
<test_end_time - test_begin_time>
<create_time|/|datetime:+8h>
<create_time|/|datetime:-30m>
<test_execute_time + test_long_time>
```

`13:55:41.423 - 13:55:35.123` 输出 `00:00:06.300`。

---

## 4. 核心规则

1. **空值默认**：字段为 NULL 或空时，默认输出 `/`
2. **转换失败回退**：对字段进行 `bool`、`math`、`date` 转换时，如果失败，输出默认值
3. **布尔映射**：`bool:true值/false值`，左边对应真值，右边对应假值；数据库整数 `1/0`、`true/false`、`pass/fail` 均可识别，本系统测试结果字段统一为 `1/0`
4. **单字段运算**：`math:` 后支持 `+` `-` `*` `/`
5. **双字段运算**：支持两个字段的加、减、乘、除，例如 `<upper_value - lower_value>`
6. **同单元格拼接**：可任意混合占位符和普通字符
7. **时间差**：两个完整时间或两个纯时间相减时输出时长，不支持两个完整时间相加
8. **时间偏移**：`datetime:+N` / `datetime:-N` 按指定单位平移，失败时输出默认值

### 4.1 可用数据字段

当前 `test_records` 的 CSV 报告上下文中可使用以下字段（字段名与数据库列一致）：

```text
id test_no workpiece_id barcode component_id component_code process_id process_code
step_id step_no device_id device_code fixture_id station_no fixture_unit_no fixture_code
program_id program_code program_version_id program_version program_plan_id program_plan_name
test_execute_time test_long_time result is_final_report fail_count fail_test_steps create_time
```

`test_record_details` 的明细上下文中可使用以下字段：

```text
id record_id test_item test_step standard_value upper_value lower_value
measure_value measure_unit test_result test_begin_time test_end_time
```

说明：

- `test_records` 的程序快照字段为 `program_code`、`program_version`、`program_plan_name`（内部 ID `program_id`、`program_version_id`、`program_plan_id` 与工件关联列 `workpiece_id` 在模板中可用，但一般不用于报告展示）；旧列 `program_name` 兼容保留但已废弃，不要在模板或协议中引用。
- `test_no` 是业务幂等键，由 `barcode|devicecode|testexecutetime` 组成（见 [ADR-0036](../adr/0036-test-record-idempotency-key.md)），同一报告重复上传不会产生新记录。
- 旧记录新字段为 NULL 时导出为 `/`（模板默认值 `/`）。
- 包含明细字段的模板行会按每条测试明细展开；不含明细字段的行只输出一次。报告头字段和明细字段可同时用于明细行。
- 明细行的 `id` 指明细主键；报告头行的 `id` 指测试记录主键。模板若同时需要二者，建议使用业务字段或 `test_no` 避免歧义。

---

## 5. 仓库示例模板（测试报告格式）

`docs/report-csv/示例模板.csv` 与 `data/db_to_csv_template/测试报告格式.csv` 均为以下结构：

```csv
产品条码:,<barcode>,,,,,,,,
组件条码:,<component_code>,,,,,,,,
工艺号:,<process_code>,,,,,,,,
工序号:,<step_no>,,,,,,,,
设备号:,<device_code>,,,,,,,,
工位号:,<station_no>,,,,,,,,
治具号:,<fixture_code>,,,,,,,,
测试单元:,<fixture_unit_no>,,,,,,,,
程序号:,<program_code>,,,,,,,,
程序版本:,<program_version>,,,,,,,,
程序计划:,<program_plan_name>,,,,,,,,
测试开始时间:,<test_execute_time|/|date:YYYY-MM-DD HH:mm:ss>,,,,,,,,
测试时长:,<test_long_time>,,,,,,,,
测试结果:,<result|/|bool:通过/失败>,,,,,,,,
是否为最终测试报告:,<is_final_report|/|bool:是/否>,,,,,,,,
,,,,,,,,,
测试项目,测试名,测试结果,测量值,标准值,下限值,上限值,单位,测试开始时间,测试结束时间
<test_item>,<test_step>,<test_result|/|bool:pass/fail>,<measure_value>,<standard_value>,<lower_value>,<upper_value>,<measure_unit>,<test_begin_time|/>,<test_end_time|/>
```

---

## 6. 行为示例

| 数据库情况 | 输出结果 |
| --- | --- |
| `is_final_report = 1` | `是` |
| `is_final_report = 0` | `否` |
| `is_final_report = NULL` 或无法识别 | `/` |
| `test_result = 1` | `pass` |
| `test_result = 0` | `fail` |
| `result = 1` / `result = 0` | `通过` / `失败` |
| `test_execute_time = 2024-05-20 14:30:00` | `2024-05-20 14:30:00` |
| `test_end_time - test_begin_time` 为 6.3 秒 | `00:00:06.300` |
| `<create_time|/|datetime:+8h>` | 原时间加 8 小时 |
| 字段为空或转换失败 | `/` |

## 7. 页面使用方式

1. 在“产品查询 → 测试报告查询”中选择一条测试记录，或在“产品查询 → 工件流转查询 → 测试履历”中选择一条测试履历。
2. 在“测试记录总览”下方选择 CSV 模板。
3. 点击“下载 CSV”。
4. 下载文件名使用产品条码，例如 `SN202612140001.csv`；条码为空时使用 `report.csv` 兜底。

导出范围是当前选中的一条测试记录及其全部测试明细，不是查询结果列表的批量导出。测试履历与测试报告查询复用同一套模板和导出接口。

模板文件和渲染实现均在仓库内提供：页面从 `/api/ui/product/report-csv/templates` 获取模板列表，并在选中记录后调用 `/api/ui/product/report-csv` 生成当前记录 CSV。
