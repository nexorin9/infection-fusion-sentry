"""
环境监测适配器单元测试
"""
import csv
import tempfile
from datetime import date
from pathlib import Path

import pytest

from src.adapters.env_adapter import EnvAdapter
from src.models import EnvMonitoringRecord


class TestEnvAdapter:
    """EnvAdapter 测试类"""

    def test_load_from_csv_basic(self):
        """测试从 CSV 加载基本数据"""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, encoding="utf-8-sig"
        ) as f:
            writer = csv.DictWriter(
                f,
                fieldnames=["日期", "科室", "培养结果", "培养时间", "样本类型"],
            )
            writer.writeheader()
            writer.writerow({
                "日期": "2026-06-01",
                "科室": "ICU",
                "培养结果": "阴性",
                "培养时间": "48",
                "样本类型": "物体表面",
            })
            writer.writerow({
                "日期": "2026-06-02",
                "科室": "手术室",
                "培养结果": "阳性",
                "培养时间": "72",
                "样本类型": "空气",
            })
            csv_path = f.name

        try:
            adapter = EnvAdapter()
            records = adapter.load_from_csv(csv_path)

            assert len(records) == 2
            assert records[0].dept_name == "ICU"
            assert records[0].culture_result == "阴性"
            assert records[0].turnaround_hours == 48.0
            assert records[1].dept_name == "手术室"
            assert records[1].culture_result == "阳性"
            assert records[1].turnaround_hours == 72.0
        finally:
            Path(csv_path).unlink()

    def test_load_from_csv_chinese_date(self):
        """测试解析中文日期格式"""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, encoding="utf-8-sig"
        ) as f:
            writer = csv.DictWriter(f, fieldnames=["日期", "科室", "培养结果"])
            writer.writeheader()
            writer.writerow({
                "日期": "2026年06月01日",
                "科室": "ICU",
                "培养结果": "阴性",
            })
            csv_path = f.name

        try:
            adapter = EnvAdapter()
            records = adapter.load_from_csv(csv_path)

            assert len(records) == 1
            assert records[0].record_date == date(2026, 6, 1)
        finally:
            Path(csv_path).unlink()

    def test_standardize_with_aliases(self):
        """测试列名别名映射"""
        raw = {
            "监测日期": "2026-06-01",
            "department": "ICU",
            "culture_result": "阳性",
            "turnaround_hours": "24",
        }
        adapter = EnvAdapter()
        record = adapter.standardize(raw)

        assert record.record_date == date(2026, 6, 1)
        assert record.dept_name == "ICU"
        assert record.culture_result == "阳性"
        assert record.turnaround_hours == 24.0

    def test_parse_turnaround_formats(self):
        """测试多种 turnaround 时间格式解析"""
        adapter = EnvAdapter()

        assert adapter._parse_turnaround("48") == 48.0
        assert adapter._parse_turnaround("2天12小时") == 60.0
        assert adapter._parse_turnaround("3天") == 72.0
        assert adapter._parse_turnaround("24小时") == 24.0

    def test_get_positive_records(self):
        """测试筛选阳性记录"""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, encoding="utf-8-sig"
        ) as f:
            writer = csv.DictWriter(f, fieldnames=["日期", "科室", "培养结果"])
            writer.writeheader()
            writer.writerow({"日期": "2026-06-01", "科室": "ICU", "培养结果": "阴性"})
            writer.writerow({"日期": "2026-06-02", "科室": "ICU", "培养结果": "阳性"})
            writer.writerow({"日期": "2026-06-03", "科室": "ICU", "培养结果": "阳性(+)"})
            csv_path = f.name

        try:
            adapter = EnvAdapter()
            adapter.load_from_csv(csv_path)
            positive = adapter.get_positive_records()

            assert len(positive) == 2
            assert all(
                r.culture_result in ["阳性", "阳性(+)", "+", "positive", "POSITIVE"]
                for r in positive
            )
        finally:
            Path(csv_path).unlink()

    def test_filter_by_dept(self):
        """测试按科室筛选"""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, encoding="utf-8-sig"
        ) as f:
            writer = csv.DictWriter(f, fieldnames=["日期", "科室", "培养结果"])
            writer.writeheader()
            writer.writerow({"日期": "2026-06-01", "科室": "ICU", "培养结果": "阴性"})
            writer.writerow({"日期": "2026-06-02", "科室": "手术室", "培养结果": "阴性"})
            csv_path = f.name

        try:
            adapter = EnvAdapter()
            adapter.load_from_csv(csv_path)
            icu_records = adapter.filter_by_dept("ICU")

            assert len(icu_records) == 1
            assert icu_records[0].dept_name == "ICU"
        finally:
            Path(csv_path).unlink()

    def test_filter_by_date_range(self):
        """测试按日期范围筛选"""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, encoding="utf-8-sig"
        ) as f:
            writer = csv.DictWriter(f, fieldnames=["日期", "科室", "培养结果"])
            writer.writeheader()
            writer.writerow({"日期": "2026-06-01", "科室": "ICU", "培养结果": "阴性"})
            writer.writerow({"日期": "2026-06-15", "科室": "ICU", "培养结果": "阴性"})
            writer.writerow({"日期": "2026-06-20", "科室": "ICU", "培养结果": "阴性"})
            csv_path = f.name

        try:
            adapter = EnvAdapter()
            adapter.load_from_csv(csv_path)
            filtered = adapter.filter_by_date_range(
                date(2026, 6, 1), date(2026, 6, 10)
            )

            assert len(filtered) == 1
            assert filtered[0].record_date == date(2026, 6, 1)
        finally:
            Path(csv_path).unlink()

    def test_get_dept_summary(self):
        """测试科室汇总统计"""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, encoding="utf-8-sig"
        ) as f:
            writer = csv.DictWriter(f, fieldnames=["日期", "科室", "培养结果", "培养时间"])
            writer.writeheader()
            writer.writerow({
                "日期": "2026-06-01", "科室": "ICU", "培养结果": "阴性", "培养时间": "48"
            })
            writer.writerow({
                "日期": "2026-06-02", "科室": "ICU", "培养结果": "阳性", "培养时间": "72"
            })
            csv_path = f.name

        try:
            adapter = EnvAdapter()
            adapter.load_from_csv(csv_path)
            summary = adapter.get_dept_summary()

            assert "ICU" in summary
            assert summary["ICU"]["total"] == 2
            assert summary["ICU"]["positive"] == 1
        finally:
            Path(csv_path).unlink()

    def test_file_not_found(self):
        """测试文件不存在时抛出异常"""
        adapter = EnvAdapter()
        with pytest.raises(FileNotFoundError):
            adapter.load_from_csv("/nonexistent/path/data.csv")
