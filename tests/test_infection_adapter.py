"""
感染病例适配器单元测试
"""
import csv
import tempfile
from datetime import date
from pathlib import Path

import pytest

from src.adapters.infection_adapter import InfectionAdapter
from src.models import InfectionCaseRecord


class TestInfectionAdapter:
    """InfectionAdapter 测试类"""

    def test_load_from_csv_basic(self):
        """测试从 CSV 加载基本数据"""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, encoding="utf-8-sig"
        ) as f:
            writer = csv.DictWriter(
                f,
                fieldnames=["日期", "科室", "感染类型", "报告来源"],
            )
            writer.writeheader()
            writer.writerow({
                "日期": "2026-06-01",
                "科室": "ICU",
                "感染类型": "下呼吸道",
                "报告来源": "临床科室",
            })
            writer.writerow({
                "日期": "2026-06-02",
                "科室": "呼吸科",
                "感染类型": "上呼吸道",
                "报告来源": "检验科",
            })
            csv_path = f.name

        try:
            adapter = InfectionAdapter()
            records = adapter.load_from_csv(csv_path)

            assert len(records) == 2
            assert records[0].dept_name == "ICU"
            assert records[0].infection_type == "下呼吸道"
            assert records[0].report_source == "临床科室"
            assert records[1].dept_name == "呼吸科"
            assert records[1].infection_type == "上呼吸道"
            assert records[1].report_source == "检验科"
        finally:
            Path(csv_path).unlink()

    def test_load_from_csv_chinese_date(self):
        """测试解析中文日期格式"""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, encoding="utf-8-sig"
        ) as f:
            writer = csv.DictWriter(f, fieldnames=["日期", "科室", "感染类型", "报告来源"])
            writer.writeheader()
            writer.writerow({
                "日期": "2026年06月01日",
                "科室": "ICU",
                "感染类型": "下呼吸道",
                "报告来源": "临床科室",
            })
            csv_path = f.name

        try:
            adapter = InfectionAdapter()
            records = adapter.load_from_csv(csv_path)

            assert len(records) == 1
            assert records[0].record_date == date(2026, 6, 1)
        finally:
            Path(csv_path).unlink()

    def test_standardize_with_aliases(self):
        """测试列名别名映射"""
        raw = {
            "上报日期": "2026-06-01",
            "dept": "ICU",
            "infection": "泌尿系统",
            "source": "院感科",
        }
        adapter = InfectionAdapter()
        record = adapter.standardize(raw)

        assert record.record_date == date(2026, 6, 1)
        assert record.dept_name == "ICU"
        assert record.infection_type == "泌尿系统"
        assert record.report_source == "院感科"

    def test_infection_type_normalization(self):
        """测试感染类型标准化"""
        adapter = InfectionAdapter()

        assert adapter._normalize_infection_type("肺炎") == "下呼吸道"
        assert adapter._normalize_infection_type("LRI") == "下呼吸道"
        assert adapter._normalize_infection_type("UTI") == "泌尿系统"
        assert adapter._normalize_infection_type("菌血症") == "血流"
        assert adapter._normalize_infection_type("SSI") == "手术切口"
        assert adapter._normalize_infection_type("GI") == "胃肠道"
        assert adapter._normalize_infection_type("未知") == "其他"

    def test_report_source_normalization(self):
        """测试报告来源标准化"""
        adapter = InfectionAdapter()

        assert adapter._normalize_report_source("科室") == "临床科室"
        assert adapter._normalize_report_source("Ward") == "临床科室"
        assert adapter._normalize_report_source("Lab") == "检验科"
        assert adapter._normalize_report_source("微生物室") == "检验科"
        assert adapter._normalize_report_source("IPC") == "院感科"
        assert adapter._normalize_report_source("院感") == "院感科"

    def test_aggregate_by_dept_day(self):
        """测试按科室/日期聚合"""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, encoding="utf-8-sig"
        ) as f:
            writer = csv.DictWriter(f, fieldnames=["日期", "科室", "感染类型", "报告来源"])
            writer.writeheader()
            writer.writerow({
                "日期": "2026-06-01", "科室": "ICU", "感染类型": "下呼吸道", "报告来源": "临床科室"
            })
            writer.writerow({
                "日期": "2026-06-01", "科室": "ICU", "感染类型": "血流", "报告来源": "检验科"
            })
            writer.writerow({
                "日期": "2026-06-02", "科室": "ICU", "感染类型": "下呼吸道", "报告来源": "临床科室"
            })
            writer.writerow({
                "日期": "2026-06-01", "科室": "呼吸科", "感染类型": "上呼吸道", "报告来源": "临床科室"
            })
            csv_path = f.name

        try:
            adapter = InfectionAdapter()
            adapter.load_from_csv(csv_path)
            agg = adapter.aggregate_by_dept_day()

            assert agg["ICU"][date(2026, 6, 1)] == 2
            assert agg["ICU"][date(2026, 6, 2)] == 1
            assert agg["呼吸科"][date(2026, 6, 1)] == 1
        finally:
            Path(csv_path).unlink()

    def test_filter_by_dept(self):
        """测试按科室筛选"""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, encoding="utf-8-sig"
        ) as f:
            writer = csv.DictWriter(f, fieldnames=["日期", "科室", "感染类型", "报告来源"])
            writer.writeheader()
            writer.writerow({
                "日期": "2026-06-01", "科室": "ICU", "感染类型": "下呼吸道", "报告来源": "临床科室"
            })
            writer.writerow({
                "日期": "2026-06-02", "科室": "呼吸科", "感染类型": "上呼吸道", "报告来源": "临床科室"
            })
            csv_path = f.name

        try:
            adapter = InfectionAdapter()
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
            writer = csv.DictWriter(f, fieldnames=["日期", "科室", "感染类型", "报告来源"])
            writer.writeheader()
            writer.writerow({
                "日期": "2026-06-01", "科室": "ICU", "感染类型": "下呼吸道", "报告来源": "临床科室"
            })
            writer.writerow({
                "日期": "2026-06-15", "科室": "ICU", "感染类型": "下呼吸道", "报告来源": "临床科室"
            })
            writer.writerow({
                "日期": "2026-06-20", "科室": "ICU", "感染类型": "下呼吸道", "报告来源": "临床科室"
            })
            csv_path = f.name

        try:
            adapter = InfectionAdapter()
            adapter.load_from_csv(csv_path)
            filtered = adapter.filter_by_date_range(
                date(2026, 6, 1), date(2026, 6, 10)
            )

            assert len(filtered) == 1
            assert filtered[0].record_date == date(2026, 6, 1)
        finally:
            Path(csv_path).unlink()

    def test_filter_by_infection_type(self):
        """测试按感染类型筛选"""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, encoding="utf-8-sig"
        ) as f:
            writer = csv.DictWriter(f, fieldnames=["日期", "科室", "感染类型", "报告来源"])
            writer.writeheader()
            writer.writerow({
                "日期": "2026-06-01", "科室": "ICU", "感染类型": "下呼吸道", "报告来源": "临床科室"
            })
            writer.writerow({
                "日期": "2026-06-02", "科室": "ICU", "感染类型": "血流", "报告来源": "临床科室"
            })
            csv_path = f.name

        try:
            adapter = InfectionAdapter()
            adapter.load_from_csv(csv_path)
            lri_records = adapter.filter_by_infection_type("下呼吸道")

            assert len(lri_records) == 1
            assert lri_records[0].infection_type == "下呼吸道"
        finally:
            Path(csv_path).unlink()

    def test_get_dept_summary(self):
        """测试科室汇总统计"""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, encoding="utf-8-sig"
        ) as f:
            writer = csv.DictWriter(f, fieldnames=["日期", "科室", "感染类型", "报告来源"])
            writer.writeheader()
            writer.writerow({
                "日期": "2026-06-01", "科室": "ICU", "感染类型": "下呼吸道", "报告来源": "临床科室"
            })
            writer.writerow({
                "日期": "2026-06-02", "科室": "ICU", "感染类型": "血流", "报告来源": "检验科"
            })
            csv_path = f.name

        try:
            adapter = InfectionAdapter()
            adapter.load_from_csv(csv_path)
            summary = adapter.get_dept_summary()

            assert "ICU" in summary
            assert summary["ICU"]["total"] == 2
            assert summary["ICU"]["by_type"]["下呼吸道"] == 1
            assert summary["ICU"]["by_type"]["血流"] == 1
            assert summary["ICU"]["by_source"]["临床科室"] == 1
            assert summary["ICU"]["by_source"]["检验科"] == 1
        finally:
            Path(csv_path).unlink()

    def test_get_daily_summary(self):
        """测试每日汇总统计"""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, encoding="utf-8-sig"
        ) as f:
            writer = csv.DictWriter(f, fieldnames=["日期", "科室", "感染类型", "报告来源"])
            writer.writeheader()
            writer.writerow({
                "日期": "2026-06-01", "科室": "ICU", "感染类型": "下呼吸道", "报告来源": "临床科室"
            })
            writer.writerow({
                "日期": "2026-06-01", "科室": "呼吸科", "感染类型": "上呼吸道", "报告来源": "临床科室"
            })
            writer.writerow({
                "日期": "2026-06-02", "科室": "ICU", "感染类型": "血流", "报告来源": "临床科室"
            })
            csv_path = f.name

        try:
            adapter = InfectionAdapter()
            adapter.load_from_csv(csv_path)
            daily = adapter.get_daily_summary()

            assert daily[date(2026, 6, 1)] == 2
            assert daily[date(2026, 6, 2)] == 1
        finally:
            Path(csv_path).unlink()

    def test_file_not_found(self):
        """测试文件不存在时抛出异常"""
        adapter = InfectionAdapter()
        with pytest.raises(FileNotFoundError):
            adapter.load_from_csv("/nonexistent/path/data.csv")

    def test_patient_id_and_admission_date(self):
        """测试患者ID和入院日期字段"""
        raw = {
            "日期": "2026-06-01",
            "科室": "ICU",
            "感染类型": "下呼吸道",
            "报告来源": "临床科室",
            "patient_id": "P001",
            "入院日期": "2026-05-15",
            "感染部位": "肺部",
        }
        adapter = InfectionAdapter()
        record = adapter.standardize(raw)

        assert record.patient_id == "P001"
        assert record.admission_date == date(2026, 5, 15)
        assert record.infection_site == "肺部"