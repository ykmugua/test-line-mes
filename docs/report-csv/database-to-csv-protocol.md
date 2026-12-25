# Database to CSV Conversion Protocol

本文档定义“测试报告查询”页面中单条测试记录的 CSV 导出规则。模板只负责描述输出格式，实际数据来自查询接口已经返回的 `test_records` 主表字段和 `test_record_details` 明细字段，不在导出时直接访问数据库。

## 1. 基本结构

支持两种区域混合使用：

### 1.1 报告头部（标签: 值 格式）

```
标签1:	<字段1>
标签2:	<字段2>
标签3:	<字段3>
```

- 每行一个「标签 + 制表符 + 占位符」
- 标签为固定文字，占位符按规则取值
- 适合报告头部的键值对信息

### 1.2 明细表格（标准表格格式）

```
列名1	列名2	列名3
<内容1>	<内容2>	<内容3>
```

- 第一行为表头（固定文字）
- 第二行及后续为数据行（使用占位符）
- 列顺序由书写顺序决定

### 1.3 模板目录与选择

- 默认模板目录：`data/db_to_csv_template/`
- 目录下每个 `*.csv` 文件都是一个可选模板，页面按文件名排序显示。
- 可通过环境变量 `MES_TEST_REPORT_CSV_TEMPLATE_DIR` 指向其他模板目录。
- 新增模板只需复制一个 CSV 文件到目录并修改表头、标签和占位符，不需要修改代码。仓库内可参考 [示例模板.csv](示例模板.csv)。
- 页面会识别模板使用逗号还是 Tab 分列；下载文件统一输出为 UTF-8 BOM 编码的标准逗号 CSV，便于 Excel 直接打开中文内容。

---

## 2. 占位符规则

| 写法                               | 含义                   | 示例                                |
| ---------------------------------- | ---------------------- | ----------------------------------- |
| `<field>`                          | 取字段值，空值输出 `/` | `<name>`                            |
| `<field\|默认值>`                  | 自定义空值             | `<status\|未知>`                    |
| `<field\|默认值\|bool:yes/no>`     | 布尔映射 + 失败回退    | `<is_active\|/\|bool:yes/no>`       |
| `<field\|默认值\|math:*0.8>`       | 单字段运算 + 失败回退  | `<price\|/\|math:*0.8>`             |
| `<field\|默认值\|date:YYYY-MM-DD>` | 日期格式化 + 失败回退  | `<create_time\|/\|date:YYYY-MM-DD>` |
| `<field\|默认值\|datetime:+8h>`    | 时间加减 + 失败回退    | `<create_time\|/\|datetime:-30m>`   |
| `<a - b>`                          | 两字段运算             | `<price - discount>`                |
| `<结束时间 - 开始时间>`            | 时间差                 | `<test_end_time - test_begin_time>` |
| 任意混合                           | 同单元格拼接           | `ORD-<id>_<name>`                   |

- **序号占位符显示规则**：数据库与接口内部的 `station_no`（工位）和 `fixture_unit_no`（治具测试单元）是 0 基值，但单独使用字段占位符 `<station_no>`、`<fixture_unit_no>`（含默认值/转换写法，如 `<fixture_unit_no|/>`）时会自动输出人类可读的 **1 基序号**（内部值 `+1`，空值仍按空值规则处理）；若写在 `<a - b>` 等表达式中，则按数据库原始 0 基数值参与计算。
|                                    |                        |                                     |

---

## 3. 日期格式说明

| 格式                  | 示例输出            |
| --------------------- | ------------------- |
| `YYYY-MM-DD`          | 2024-05-20          |
| `YYYY/MM/DD`          | 2024/05/20          |
| `YYYY-MM-DD HH:mm:ss` | 2024-05-20 14:30:00 |
| `YYYYMMDD`            | 20240520            |
| `DD-MM-YYYY`          | 20-05-2024          |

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
5. **双字段运算**：支持 `<a - b>`、`<a + b>`、`<a * b>`、`<a / b>`
6. **同单元格拼接**：可任意混合占位符和普通字符
7. **时间差**：两个完整时间或两个纯时间相减时输出时长，不支持两个完整时间相加
8. **时间偏移**：`datetime:+N` / `datetime:-N` 按指定单位平移，失败时输出默认值

### 4.1 可用数据字段

报告头字段来自 `test_records`：

```text
test_no barcode component_code process_code step_no device_code station_no
fixture_code fixture_unit_no program_name program_version test_execute_time
test_long_time result is_final_report fail_count fail_test_steps create_time
```

明细字段来自 `test_record_details`：

```text
id record_id test_item test_step standard_value upper_value lower_value
measure_value measure_unit test_result test_begin_time test_end_time
```

包含明细字段的模板行会按每条测试明细展开；不含明细字段的行只输出一次。报告头字段和明细字段可同时用于明细行。

---

## 5. 完整示例（测试报告格式）

```
serial number:	<barcode>
component number:	<component_code>
process number:	<process_code>
step number:	<step_no>
device:	<device_code>
station:	<station_no>
fixture:	<fixture_code>
fixture unit:	<fixture_unit_no>
program:	<program_name>
program version:	<program_version>
test start time:	<test_execute_time|/|date:YYYY-MM-DD HH:mm:ss>
test elapsed time:	<test_long_time>
result:	<result|/|bool:pass/fail>
is final:	<is_final_report|/|bool:yes/no>
,,,,,,,,
test group	test name	test status	standard	lower limit	upper limit	unit	start	end
<test_item>	<test_step>	<test_result|/|bool:pass/fail>	<standard_value>	<lower_value>	<upper_value>	<measure_unit>	<test_begin_time|/>	<test_end_time|/>
```

---

## 6. 行为示例

| 数据库情况                                | 输出结果              |
| ----------------------------------------- | --------------------- |
| `is_final_report = 1`                     | `yes`                 |
| `is_final_report = 0`                     | `no`                  |
| `is_final_report = NULL` 或无法识别       | `/`                   |
| `test_result = 1`                         | `pass`                |
| `test_result = 0`                         | `fail`                |
| `result = 1` / `result = 0`               | `pass` / `fail`       |
| `test_execute_time = 2024-05-20 14:30:00` | `2024-05-20 14:30:00` |
| `test_end_time - test_begin_time` 为 6.3 秒 | `00:00:06.300`            |
| `<create_time\|/\|datetime:+8h>`          | 原时间加 8 小时           |
| 字段为空或转换失败                        | `/`                   |

## 7. 页面使用方式

1. 在“产品查询 → 测试报告查询”中选择一条测试记录，或在“产品查询 → 工件流转查询 → 测试履历”中选择一条测试履历。
2. 在“测试记录总览”下方选择 CSV 模板。
3. 点击“下载 CSV”。
4. 下载文件名使用产品条码，例如 `SN202612140001.csv`；条码为空时使用 `report.csv` 兜底。

导出范围是当前选中的一条测试记录及其全部测试明细，不是查询结果列表的批量导出。测试履历与测试报告查询复用同一套模板和导出接口。

模板文件和渲染实现均在仓库内提供：页面从 `/api/ui/product/report-csv/templates` 获取模板列表，并在选中记录后调用 `/api/ui/product/report-csv` 生成当前记录 CSV。
