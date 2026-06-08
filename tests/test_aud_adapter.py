"""
抗菌药物使用强度（AUD）适配器单元测试
"""
import csv
import tempfile
from datetime import date, timedelta
from pathlib import Path

import pytest

from src.adapters.aud_adapter import AUDAdapter
from src.models import AUDRecord


class TestAUDAdapter:
    """AUDAdapter 测试类"""

    def test_load_from_csv_basic(self):
        """测试从 CSV 加载基本数据"""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, encoding="utf-8-sig"
        ) as f:
            writer = csv.DictWriter(
                f,
                fieldnames=["日期", "科室", "AUD值", "床位数", "统计天数"],
            )
            writer.writeheader()
            writer.writerow({
                "日期": "2026-06-01",
                "科室": "ICU",
                "AUD值": "45.5",
                "床位数": "20",
                "统计天数": "30",
            })
            writer.writerow({
                "日期": "2026-06-02",
                "科室": "呼吸科",
                "AUD值": "38.2",
                "床位数": "30",
                "统计天数": "30",
            })
            csv_path = f.name

        try:
            adapter = AUDAdapter()
            records = adapter.load_from_csv(csv_path)

            assert len(records) == 2
            assert records[0].dept_name == "ICU"
            assert records[0].aud_value == 45.5
            assert records[0].bed_count == 20
            assert records[1].dept_name == "呼吸科"
            assert records[1].aud_value == 38.2
        finally:
            Path(csv_path).unlink()

    def test_load_from_csv_chinese_date(self):
        """测试解析中文日期格式"""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, encoding="utf-8-sig"
        ) as f:
            writer = csv.DictWriter(f, fieldnames=["日期", "科室", "AUD值", "床位数", "统计天数"])
            writer.writeheader()
            writer.writerow({
                "日期": "2026年06月01日",
                "科室": "ICU",
                "AUD值": "42.0",
                "床位数": "20",
                "统计天数": "30",
            })
            csv_path = f.name

        try:
            adapter = AUDAdapter()
            records = adapter.load_from_csv(csv_path)

            assert len(records) == 1
            assert records[0].record_date == date(2026, 6, 1)
        finally:
            Path(csv_path).unlink()

    def test_standardize_with_aliases(self):
        """测试列名别名映射"""
        raw = {
            "统计日期": "2026-06-01",
            "department": "ICU",
            "aud_value": "50.0",
            "beds": "25",
            "days": "30",
        }
        adapter = AUDAdapter()
        record = adapter.standardize(raw)

        assert record.record_date == date(2026, 6, 1)
        assert record.dept_name == "ICU"
        assert record.aud_value == 50.0
        assert record.bed_count == 25

    def test_standardize_with_ddd_total(self):
        """测试 DDD 总量字段解析"""
        raw = {
            "日期": "2026-06-01",
            "科室": "ICU",
            "AUD值": "45.0",
            "床位数": "20",
            "统计天数": "30",
            "DDD总量": "1350.0",
            "抗菌药物": "头孢唑肟,美罗培南,万古霉素",
        }
        adapter = AUDAdapter()
        record = adapter.standardize(raw)

        assert record.ddd_total == 1350.0
        assert record.antibiotic_names == ["头孢唑肟", "美罗培南", "万古霉素"]

    def test_get_trend_basic(self):
        """测试 AUD 趋势计算（7日移动均值）"""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, encoding="utf-8-sig"
        ) as f:
            writer = csv.DictWriter(f, fieldnames=["日期", "科室", "AUD值", "床位数", "统计天数"])
            writer.writeheader()
            for i in range(10):
                d = date(2026, 6, 1) + timedelta(days=i)
                writer.writerow({
                    "日期": d.strftime("%Y-%m-%d"),
                    "科室": "ICU",
                    "AUD值": str(40.0 + i * 2),
                    "床位数": "20",
                    "统计天数": "30",
                })
            csv_path = f.name

        try:
            adapter = AUDAdapter()
            adapter.load_from_csv(csv_path)
            trend = adapter.get_trend(dept_name="ICU")

            assert "ICU" in trend
            assert len(trend["ICU"]) == 10
            # 验证移动均值递增
            for i in range(len(trend["ICU"]) - 1):
                assert trend["ICU"][i][1] <= trend["ICU"][i + 1][1]
        finally:
            Path(csv_path).unlink()

    def test_get_trend_all_depts(self):
        """测试多科室趋势计算"""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, encoding="utf-8-sig"
        ) as f:
            writer = csv.DictWriter(f, fieldnames=["日期", "科室", "AUD值", "床位数", "统计天数"])
            writer.writeheader()
            for dept in ["ICU", "呼吸科", "心内科"]:
                for i in range(5):
                    d = date(2026, 6, 1) + timedelta(days=i)
                    writer.writerow({
                        "日期": d.strftime("%Y-%m-%d"),
                        "科室": dept,
                        "AUD值": "40.0",
                        "床位数": "20",
                        "统计天数": "30",
                    })
            csv_path = f.name

        try:
            adapter = AUDAdapter()
            adapter.load_from_csv(csv_path)
            trend = adapter.get_trend()

            assert len(trend) == 3
            assert "ICU" in trend
            assert "呼吸科" in trend
            assert "心内科" in trend
        finally:
            Path(csv_path).unlink()

    def test_filter_by_dept(self):
        """测试按科室筛选"""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, encoding="utf-8-sig"
        ) as f:
            writer = csv.DictWriter(f, fieldnames=["日期", "科室", "AUD值", "床位数", "统计天数"])
            writer.writeheader()
            writer.writerow({"日期": "2026-06-01", "科室": "ICU", "AUD值": "45", "床位数": "20", "统计天数": "30"})
            writer.writerow({"日期": "2026-06-02", "科室": "呼吸科", "AUD值": "38", "床位数": "30", "统计天数": "30"})
            csv_path = f.name

        try:
            adapter = AUDAdapter()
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
            writer = csv.DictWriter(f, fieldnames=["日期", "科室", "AUD值", "床位数", "统计天数"])
            writer.writeheader()
            writer.writerow({"日期": "2026-06-01", "科室": "ICU", "AUD值": "45", "床位数": "20", "统计天数": "30"})
            writer.writerow({"日期": "2026-06-15", "科室": "ICU", "AUD值": "48", "床位数": "20", "统计天数": "30"})
            writer.writerow({"日期": "2026-06-20", "科室": "ICU", "AUD值": "50", "床位数": "20", "统计天数": "30"})
            csv_path = f.name

        try:
            adapter = AUDAdapter()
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
            writer = csv.DictWriter(f, fieldnames=["日期", "科室", "AUD值", "床位数", "统计天数"])
            writer.writeheader()
            writer.writerow({"日期": "2026-06-01", "科室": "ICU", "AUD值": "45", "床位数": "20", "统计天数": "30"})
            writer.writerow({"日期": "2026-06-02", "科室": "ICU", "AUD值": "50", "床位数": "20", "统计天数": "30"})
            csv_path = f.name

        try:
            adapter = AUDAdapter()
            adapter.load_from_csv(csv_path)
            summary = adapter.get_dept_summary()

            assert "ICU" in summary
            assert summary["ICU"]["total"] == 2
            assert summary["ICU"]["avg_aud"] == 47.5
        finally:
            Path(csv_path).unlink()

    def test_get_daily_summary(self):
        """测试每日 AUD 汇总"""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, encoding="utf-8-sig"
        ) as f:
            writer = csv.DictWriter(f, fieldnames=["日期", "科室", "AUD值", "床位数", "统计天数"])
            writer.writeheader()
            writer.writerow({"日期": "2026-06-01", "科室": "ICU", "AUD值": "45", "床位数": "20", "统计天数": "30"})
            writer.writerow({"日期": "2026-06-01", "科室": "呼吸科", "AUD值": "38", "床位数": "30", "统计天数": "30"})
            csv_path = f.name

        try:
            adapter = AUDAdapter()
            adapter.load_from_csv(csv_path)
            daily = adapter.get_daily_summary()

            assert date(2026, 6, 1) in daily
            # 两天平均值
            assert daily[date(2026, 6, 1)] == 41.5
        finally:
            Path(csv_path).unlink()

    def test_get_high_aud_depts(self):
        """测试高 AUD 科室筛选"""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, encoding="utf-8-sig"
        ) as f:
            writer = csv.DictWriter(f, fieldnames=["日期", "科室", "AUD值", "床位数", "统计天数"])
            writer.writeheader()
            writer.writerow({"日期": "2026-06-01", "科室": "ICU", "AUD值": "45", "床位数": "20", "统计天数": "30"})
            writer.writerow({"日期": "2026-06-01", "科室": "呼吸科", "AUD值": "38", "床位数": "30", "统计天数": "30"})
            writer.writerow({"日期": "2026-06-02", "科室": "ICU", "AUD值": "52", "床位数": "20", "统计天数": "30"})
            csv_path = f.name

        try:
            adapter = AUDAdapter()
            adapter.load_from_csv(csv_path)
            high_depts = adapter.get_high_aud_depts(threshold=40.0)

            assert "ICU" in high_depts
            # 呼吸科 38 < 40，不应包含
            assert "呼吸科" not in high_depts
        finally:
            Path(csv_path).unlink()

    def test_file_not_found(self):
        """测试文件不存在时抛出异常"""
        adapter = AUDAdapter()
        with pytest.raises(FileNotFoundError):
            adapter.load_from_csv("/nonexistent/path/data.csv")

    def test_parse_float_edge_cases(self):
        """测试浮点数解析边界情况"""
        adapter = AUDAdapter()

        assert adapter._parse_float("45.5") == 45.5
        assert adapter._parse_float("45") == 45.0
        assert adapter._parse_float("") is None
        assert adapter._parse_float(None) is None
        assert adapter._parse_float("N/A") is None

    def test_parse_int_edge_cases(self):
        """测试整数解析边界情况"""
        adapter = AUDAdapter()

        assert adapter._parse_int("20") == 20
        assert adapter._parse_int("") is None
        assert adapter._parse_int(None) is None
        assert adapter._parse_int("N/A") is None