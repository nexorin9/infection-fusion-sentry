"""
CLI接口单元测试
"""
import pytest
from click.testing import CliRunner
from datetime import date, timedelta
from pathlib import Path
import tempfile
import csv
import json

from src.cli import main, analyze, report, workorder, dept


@pytest.fixture
def runner():
    return CliRunner()


@pytest.fixture
def sample_data_dir(tmp_path):
    """创建包含示例数据的临时目录"""
    data_dir = tmp_path / "data"
    data_dir.mkdir()

    # 环境监测数据
    env_data = [
        {"日期": (date.today() - timedelta(days=i)).strftime("%Y-%m-%d"),
         "科室": "呼吸内科",
         "培养结果": "阴性" if i > 2 else "阳性",
         "培养时间": "48",
         "采样部位": "物体表面"}
        for i in range(10)
    ]
    env_file = data_dir / "sample_env_monitoring.csv"
    with open(env_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["日期", "科室", "培养结果", "培养时间", "采样部位"])
        writer.writeheader()
        writer.writerows(env_data)

    # 感染病例数据
    infection_data = [
        {"日期": (date.today() - timedelta(days=i)).strftime("%Y-%m-%d"),
         "科室": "呼吸内科",
         "感染类型": "下呼吸道",
         "报告来源": "临床科室"}
        for i in range(10)
    ]
    infection_file = data_dir / "sample_infection_cases.csv"
    with open(infection_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["日期", "科室", "感染类型", "报告来源"])
        writer.writeheader()
        writer.writerows(infection_data)

    # AUD数据
    aud_data = [
        {"日期": (date.today() - timedelta(days=i)).strftime("%Y-%m-%d"),
         "科室": "呼吸内科",
         "AUD值": 50 + i * 2,
         "床位数": 30,
         "统计天数": 30}
        for i in range(10)
    ]
    aud_file = data_dir / "sample_aud.csv"
    with open(aud_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["日期", "科室", "AUD值", "床位数", "统计天数"])
        writer.writeheader()
        writer.writerows(aud_data)

    return data_dir


class TestMain:
    def test_main_help(self, runner):
        """测试主命令帮助"""
        result = runner.invoke(main, ["--help"])
        assert result.exit_code == 0
        assert "InfectionFusion-Sentry" in result.output


class TestAnalyze:
    def test_analyze_help(self, runner):
        """测试analyze子命令帮助"""
        result = runner.invoke(analyze, ["--help"])
        assert result.exit_code == 0
        assert "分析三源数据" in result.output

    def test_analyze_empty_dir(self, runner, tmp_path):
        """测试空数据目录"""
        empty_dir = tmp_path / "empty"
        empty_dir.mkdir()
        result = runner.invoke(analyze, ["--input-dir", str(empty_dir)])
        # 应该显示警告但能运行
        assert "警告" in result.output or result.exit_code == 0

    def test_analyze_with_data(self, runner, sample_data_dir, tmp_path):
        """测试带数据的分析"""
        output_dir = tmp_path / "output"
        result = runner.invoke(analyze, [
            "--input-dir", str(sample_data_dir),
            "--output-dir", str(output_dir),
        ])
        assert result.exit_code == 0
        assert "预警汇总" in result.output

        # 验证输出文件
        signals_file = output_dir / "fusion_signals.json"
        alerts_file = output_dir / "alerts.json"
        assert signals_file.exists()
        assert alerts_file.exists()

    def test_analyze_min_level_filter(self, runner, sample_data_dir, tmp_path):
        """测试最低级别过滤"""
        output_dir = tmp_path / "output"
        result = runner.invoke(analyze, [
            "--input-dir", str(sample_data_dir),
            "--output-dir", str(output_dir),
            "--min-level", "red",
        ])
        assert result.exit_code == 0


class TestReport:
    def test_report_help(self, runner):
        """测试report子命令帮助"""
        result = runner.invoke(report, ["--help"])
        assert result.exit_code == 0
        assert "HTML" in result.output

    def test_report_with_data(self, runner, sample_data_dir, tmp_path):
        """测试报告生成"""
        output_file = tmp_path / "report.html"
        result = runner.invoke(report, [
            "--input-dir", str(sample_data_dir),
            "--output-dir", str(output_file),
        ])
        assert result.exit_code == 0
        assert output_file.exists()


class TestWorkorder:
    def test_workorder_help(self, runner):
        """测试workorder子命令帮助"""
        result = runner.invoke(workorder, ["--help"])
        assert result.exit_code == 0
        assert "CSV" in result.output

    def test_workorder_with_data(self, runner, sample_data_dir, tmp_path):
        """测试工单导出"""
        output_file = tmp_path / "workorders.csv"
        result = runner.invoke(workorder, [
            "--input-dir", str(sample_data_dir),
            "--output-dir", str(output_file),
        ])
        assert result.exit_code == 0
        assert output_file.exists()

        # 验证CSV内容
        with open(output_file, encoding="utf-8-sig") as f:
            reader = csv.reader(f)
            rows = list(reader)
            assert len(rows) >= 1  #至少有表头


class TestDept:
    def test_dept_help(self, runner):
        """测试dept子命令帮助"""
        result = runner.invoke(dept, ["--help"])
        assert result.exit_code == 0
        assert "科室" in result.output

    def test_dept_not_found(self, runner, sample_data_dir):
        """测试不存在的科室"""
        result = runner.invoke(dept, [
            "--input-dir", str(sample_data_dir),
            "--dept", "不存在的科室",
        ])
        assert result.exit_code != 0
        assert "不存在" in result.output

    def test_dept_with_data(self, runner, sample_data_dir):
        """测试科室查询"""
        result = runner.invoke(dept, [
            "--input-dir", str(sample_data_dir),
            "--dept", "呼吸内科",
            "--days", "7",
        ])
        assert result.exit_code == 0
        assert "呼吸内科" in result.output