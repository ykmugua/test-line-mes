"""测试报告 CSV 模板导出规则。"""

from __future__ import annotations

import csv
import io
from pathlib import Path

from py_server import report_csv_export


ROOT = Path(__file__).resolve().parents[1]


def _csv_rows(text: str) -> list[list[str]]:
    """把导出的 CSV 文本还原为行列表。"""
    return list(csv.reader(io.StringIO(text)))


def test_list_templates_uses_configurable_directory(tmp_path, monkeypatch):
    """模板目录可由环境变量覆盖，并按文件名稳定排序。"""
    (tmp_path / "B模板.csv").write_text("b\n", encoding="utf-8")
    (tmp_path / "A模板.csv").write_text("a\n", encoding="utf-8")
    (tmp_path / "说明.txt").write_text("ignore\n", encoding="utf-8")
    monkeypatch.setenv("MES_TEST_REPORT_CSV_TEMPLATE_DIR", str(tmp_path))

    names = [path.name for path in report_csv_export.list_templates()]

    assert names == ["A模板.csv", "B模板.csv"]


def test_default_template_directory_is_shared_constant():
    """默认模板目录由跨层 constants.py 提供，config 负责解析绝对路径。"""
    from py_server import config, constants

    assert constants.TEST_REPORT_CSV_TEMPLATE_DIR == "data/db_to_csv_template"
    assert config.test_report_csv_template_dir() == ROOT / constants.TEST_REPORT_CSV_TEMPLATE_DIR
    assert "TEST_REPORT_CSV_TEMPLATE_DIR =" not in (ROOT / "src" / "py_server" / "config.py").read_text(
        encoding="utf-8"
    )


def test_upload_test_data_format_path_is_configurable(tmp_path, monkeypatch):
    """上传测试格式路径由常量提供，并支持环境变量覆盖。"""
    from py_server import config, constants

    monkeypatch.delenv("MES_UPLOAD_TEST_DATA_FORMAT_PATH", raising=False)
    assert config.upload_test_data_format_path() == ROOT / constants.UPLOAD_TEST_DATA_FORMAT_PATH

    override = tmp_path / "upload-format.json"
    monkeypatch.setenv("MES_UPLOAD_TEST_DATA_FORMAT_PATH", str(override))
    assert config.upload_test_data_format_path() == override.resolve()


def test_template_renders_report_header_details_and_measure_unit(tmp_path):
    """测试报告模板展开每条明细，并保留中文测量单位。"""
    template = tmp_path / "测试报告格式.csv"
    template.write_text(
        "产品条码:,<barcode>\n"
        "组件条码:,<component_code>\n"
        "工艺号:,<process_code>\n"
        "工序号:,<step_no>\n"
        "设备号:,<device_code>\n"
        "工位号:,<station_no>\n"
        "治具号:,<fixture_code>\n"
        "治具单元:,<fixture_unit_no>\n"
        "程序号:,<program_code>\n"
        "程序版本:,<program_version>\n"
        "程序计划:,<program_plan_name>\n"
        "测试开始时间:,<test_execute_time|/|date:YYYY-MM-DD HH:mm:ss>\n"
        "测试时长:,<test_long_time>\n"
        "测试结果:,<result|/|bool:通过/失败>\n"
        "是否为最终测试报告:,<is_final_report|/|bool:是/否>\n"
        "测试项目,测试名,测试结果,标准值,下限值,上线值,单位,测试开始时间,测试结束时间\n"
        "<test_item>,<test_step>,<test_result|/|bool:pass/fail>,"
        "<standard_value>,<lower_value>,<upper_value>,<measure_unit>,"
        "<test_begin_time|/>,<test_end_time|/>\n",
        encoding="utf-8",
    )
    report = {
        "barcode": "SN001",
        "component_code": "C100",
        "process_code": "PROC-1",
        "step_no": "S100",
        "device_code": "D100-1",
        "station_no": 0,
        "fixture_code": "F100-1",
        "fixture_unit_no": 0,
        "program_code": "Test_MAX_Program",
        "program_plan_name": "Plan_A",
        "program_version": "v0.0.1",
        "test_execute_time": "2026-12-14 14:30:00",
        "test_long_time": "00:00:06.300",
        "result": 1,
        "is_final_report": 1,
    }
    details = [
        {
            "test_item": "测试温度",
            "test_step": "TEMP-1",
            "test_result": 1,
            "standard_value": "1.10",
            "lower_value": "0.90",
            "upper_value": "1.20",
            "measure_value": "1.12",
            "measure_unit": "℃",
            "test_begin_time": "13:55:35.123",
            "test_end_time": "13:55:37.123",
        },
        {
            "test_item": "测试温度",
            "test_step": "TEMP-2",
            "test_result": 0,
            "standard_value": "1.10",
            "lower_value": "0.90",
            "upper_value": "1.20",
            "measure_value": "1.22",
            "measure_unit": "℃",
            "test_begin_time": "13:55:38.423",
            "test_end_time": "13:55:41.423",
        },
    ]

    rows = _csv_rows(report_csv_export.render_csv(report, details, template))
    detail_header = next(index for index, row in enumerate(rows) if row[:2] == ["测试项目", "测试名"])

    assert rows[0][:2] == ["产品条码:", "SN001"]
    assert rows[1][:2] == ["组件条码:", "C100"]
    assert rows[5][:2] == ["工位号:", "1"]
    assert rows[6][:2] == ["治具号:", "F100-1"]
    assert rows[7][:2] == ["治具单元:", "1"]
    assert rows[10][:2] == ["程序计划:", "Plan_A"]
    assert rows[11][:2] == ["测试开始时间:", "2026-12-14 14:30:00"]
    assert rows[13][:2] == ["测试结果:", "通过"]
    assert rows[14][:2] == ["是否为最终测试报告:", "是"]
    assert rows[detail_header + 1][:9] == [
        "测试温度", "TEMP-1", "pass", "1.10", "0.90", "1.20", "℃", "13:55:35.123", "13:55:37.123",
    ]
    assert rows[detail_header + 2][:9] == [
        "测试温度", "TEMP-2", "fail", "1.10", "0.90", "1.20", "℃", "13:55:38.423", "13:55:41.423",
    ]


def test_render_csv_applies_defaults_date_math_expression_and_concatenation(tmp_path):
    """模板占位符支持空值默认、日期、运算、双字段表达式和拼接。"""
    template = tmp_path / "自定义.csv"
    template.write_text(
        "missing,fallback,date,multiplied,difference,label\n"
        "<missing>,<missing|未知>,<create_time|/|date:YYYY/MM/DD>,"
        "<price|/|math:*0.8>,<price - discount>,ORD-<code>_<name>\n",
        encoding="utf-8",
    )
    report = {
        "create_time": "2026-12-14 08:00:00",
        "price": "10",
        "discount": "2.5",
        "code": 7,
        "name": "测试",
    }

    rows = _csv_rows(report_csv_export.render_csv(report, [], template))

    assert rows[1] == ["/", "未知", "2026/12/14", "8", "7.5", "ORD-7_测试"]


def test_render_csv_supports_tab_delimited_template(tmp_path):
    """协议示例中的 Tab 模板也能解析，并输出标准 CSV。"""
    template = tmp_path / "tab模板.csv"
    template.write_text("label:\t<name>\nvalue:\t<value>\n", encoding="utf-8")

    content = report_csv_export.render_csv({"name": "温度", "value": "25.6"}, [], template)

    assert _csv_rows(content) == [["label:", "温度"], ["value:", "25.6"]]


def test_render_csv_supports_datetime_subtraction_and_offsets(tmp_path):
    """完整时间支持字段相减以及 datetime 正负偏移。"""
    template = tmp_path / "时间运算.csv"
    template.write_text(
        "elapsed,plus,minus\n"
        "<end_time - start_time>,<end_time|/|datetime:+1h30m>,<end_time|/|datetime:-1d>\n",
        encoding="utf-8",
    )
    report = {
        "start_time": "2026-12-14 13:55:35.123",
        "end_time": "2026-12-14 14:30:00",
    }

    rows = _csv_rows(report_csv_export.render_csv(report, [], template))

    assert rows[1] == [
        "00:34:24.877",
        "2026-12-14 16:00:00",
        "2026-12-13 14:30:00",
    ]


def test_render_csv_supports_time_only_difference_and_duration_shift(tmp_path):
    """纯时间字段支持求差，完整时间也支持直接加时长字段。"""
    template = tmp_path / "测试步骤时间.csv"
    template.write_text(
        "elapsed,shifted\n<test_end_time - test_begin_time>,<test_end_time|/|datetime:+1m>\n",
        encoding="utf-8",
    )
    details = [
        {
            "test_begin_time": "13:55:35.123",
            "test_end_time": "13:55:41.423",
        }
    ]

    rows = _csv_rows(report_csv_export.render_csv({}, details, template))

    assert rows[1] == ["00:00:06.300", "13:56:41.423"]


def test_render_csv_adds_duration_field_to_datetime(tmp_path):
    """完整时间加 HH:MM:SS 时长字段时输出平移后的时间。"""
    template = tmp_path / "时间加时长.csv"
    template.write_text("shifted\n<start_time + duration>\n", encoding="utf-8")
    report = {
        "start_time": "2026-12-14 14:30:00",
        "duration": "00:00:06.300",
    }

    rows = _csv_rows(report_csv_export.render_csv(report, [], template))

    assert rows[1] == ["2026-12-14 14:30:06.300"]


def test_render_csv_expands_rows_that_only_use_detail_id_fields(tmp_path):
    """仅使用明细 id/record_id 的模板行也必须按明细展开。"""
    template = tmp_path / "明细主键.csv"
    template.write_text("id,record_id\n<id>,<record_id>\n", encoding="utf-8")
    details = [{"id": 11, "record_id": 7}, {"id": 12, "record_id": 7}]

    rows = _csv_rows(report_csv_export.render_csv({}, details, template))

    assert rows == [["id", "record_id"], ["11", "7"], ["12", "7"]]


def test_csv_download_name_uses_barcode_only():
    """测试报告下载文件名只使用产品条码。"""
    assert report_csv_export.csv_download_name(
        {"barcode": "SN202612140001", "step_no": "S100"}
    ) == "SN202612140001.csv"
    assert report_csv_export.csv_download_name({"barcode": ""}) == "report.csv"
    assert report_csv_export.csv_download_name({"barcode": "SN/001"}) == "SN_001.csv"
