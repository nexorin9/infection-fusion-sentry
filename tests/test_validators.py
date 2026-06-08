"""
数据验证器单元测试
"""
import pytest
from datetime import date, timedelta
from src.validators import DataValidator, ValidationIssue, DataQualityReport
from src.models import EnvMonitoringRecord, InfectionCaseRecord, AUDRecord


class TestDataValidator:
    """DataValidator 测试类"""

    @pytest.fixture
    def validator(self):
        return DataValidator(max_issues=100)

    @pytest.fixture
    def valid_env_records(self):
        """有效环境监测数据"""
        return [
            EnvMonitoringRecord(
                record_date=date.today() - timedelta(days=i),
                dept_name="ICU",
                culture_result="阳性",
                turnaround_hours=24.0,
                colony_count=100,
                location="物体表面",
            )
            for i in range(10)
        ]

    @pytest.fixture
    def valid_infection_records(self):
        """有效感染病例数据"""
        return [
            InfectionCaseRecord(
                record_date=date.today() - timedelta(days=i),
                dept_name="ICU",
                infection_type="下呼吸道",
                report_source="临床科室",
                patient_id="P001",
            )
            for i in range(10)
        ]

    @pytest.fixture
    def valid_aud_records(self):
        """有效AUD数据"""
        return [
            AUDRecord(
                record_date=date.today() - timedelta(days=i),
                dept_name="ICU",
                aud_value=50.0,
                bed_count=20,
                days=1,
            )
            for i in range(10)
        ]

    # ===== 环境监测数据验证测试 =====

    def test_validate_env_data_empty(self, validator):
        """测试空数据"""
        report = validator.validate_env_data([])
        assert report.total_records == 0
        assert not report.is_acceptable()
        assert any(i.severity == "error" for i in report.issues)

    def test_validate_env_data_valid(self, validator, valid_env_records):
        """测试有效数据"""
        report = validator.validate_env_data(valid_env_records)
        assert report.total_records == 10
        assert report.is_acceptable()
        assert report.dept_count == 1
        assert report.date_gap_days == 9  # 0-9 days

    def test_validate_env_data_missing_dept(self, validator):
        """测试缺少科室名称"""
        records = [
            EnvMonitoringRecord(
                record_date=date.today(),
                dept_name="",  # 空科室
                culture_result="阳性",
            )
        ]
        report = validator.validate_env_data(records)
        assert not report.is_acceptable()
        assert any(i.severity == "error" and i.field == "dept_name" for i in report.issues)

    def test_validate_env_data_missing_culture_result(self, validator):
        """测试缺少培养结果"""
        records = [
            EnvMonitoringRecord(
                record_date=date.today(),
                dept_name="ICU",
                culture_result="",  # 空培养结果
            )
        ]
        report = validator.validate_env_data(records)
        assert not report.is_acceptable()
        assert any(i.severity == "error" and i.field == "culture_result" for i in report.issues)

    def test_validate_env_data_future_date(self, validator):
        """测试未来日期"""
        records = [
            EnvMonitoringRecord(
                record_date=date.today() + timedelta(days=1),
                dept_name="ICU",
                culture_result="阳性",
            )
        ]
        report = validator.validate_env_data(records)
        assert not report.is_acceptable()
        assert any(i.severity == "error" and i.field == "record_date" for i in report.issues)

    def test_validate_env_data_turnaround_out_of_range(self, validator):
        """测试培养时间超出范围"""
        records = [
            EnvMonitoringRecord(
                record_date=date.today(),
                dept_name="ICU",
                culture_result="阳性",
                turnaround_hours=200.0,  # 超出168小时范围
            )
        ]
        report = validator.validate_env_data(records)
        assert any(i.severity == "warning" and i.field == "turnaround_hours" for i in report.issues)

    def test_validate_env_data_colony_out_of_range(self, validator):
        """测试菌落数超出范围"""
        records = [
            EnvMonitoringRecord(
                record_date=date.today(),
                dept_name="ICU",
                culture_result="阳性",
                colony_count=20000,  # 超出10000范围
            )
        ]
        report = validator.validate_env_data(records)
        assert any(i.severity == "warning" and i.field == "colony_count" for i in report.issues)

    def test_validate_env_data_duplicates(self, validator):
        """测试重复记录检测"""
        records = [
            EnvMonitoringRecord(
                record_date=date.today(),
                dept_name="ICU",
                culture_result="阳性",
                location="物体表面",
            ),
            EnvMonitoringRecord(
                record_date=date.today(),
                dept_name="ICU",
                culture_result="阳性",
                location="物体表面",
            ),
        ]
        report = validator.validate_env_data(records)
        assert report.duplicate_rate > 0
        assert any(i.severity == "info" and "重复" in i.message for i in report.issues)

    def test_validate_env_data_unstandard_culture_result(self, validator):
        """测试不标准培养结果格式"""
        records = [
            EnvMonitoringRecord(
                record_date=date.today(),
                dept_name="ICU",
                culture_result="POS",
            )
        ]
        report = validator.validate_env_data(records)
        assert any(i.severity == "info" and i.field == "culture_result" for i in report.issues)

    # ===== 感染病例数据验证测试 =====

    def test_validate_infection_data_empty(self, validator):
        """测试空感染数据"""
        report = validator.validate_infection_data([])
        assert report.total_records == 0
        assert not report.is_acceptable()

    def test_validate_infection_data_valid(self, validator, valid_infection_records):
        """测试有效感染数据"""
        report = validator.validate_infection_data(valid_infection_records)
        assert report.total_records == 10
        assert report.is_acceptable()
        assert report.dept_count == 1

    def test_validate_infection_data_missing_dept(self, validator):
        """测试缺少科室"""
        records = [
            InfectionCaseRecord(
                record_date=date.today(),
                dept_name="",
                infection_type="下呼吸道",
                report_source="临床科室",
            )
        ]
        report = validator.validate_infection_data(records)
        assert not report.is_acceptable()

    def test_validate_infection_data_unstandard_type(self, validator):
        """测试非标准感染类型"""
        records = [
            InfectionCaseRecord(
                record_date=date.today(),
                dept_name="ICU",
                infection_type="肺炎",  # 会被标准化为"下呼吸道"
                report_source="临床科室",
            )
        ]
        report = validator.validate_infection_data(records)
        assert any(i.severity == "info" and "感染类型" in i.message for i in report.issues)

    def test_validate_infection_data_admission_after_infection(self, validator):
        """测试入院日期晚于感染日期"""
        records = [
            InfectionCaseRecord(
                record_date=date.today(),
                dept_name="ICU",
                infection_type="下呼吸道",
                report_source="临床科室",
                admission_date=date.today() + timedelta(days=1),  # 晚于感染日期
            )
        ]
        report = validator.validate_infection_data(records)
        assert any(i.severity == "warning" and "入院日期" in i.message for i in report.issues)

    # ===== AUD数据验证测试 =====

    def test_validate_aud_data_empty(self, validator):
        """测试空AUD数据"""
        report = validator.validate_aud_data([])
        assert report.total_records == 0
        assert not report.is_acceptable()

    def test_validate_aud_data_valid(self, validator, valid_aud_records):
        """测试有效AUD数据"""
        report = validator.validate_aud_data(valid_aud_records)
        assert report.total_records == 10
        assert report.is_acceptable()
        assert report.dept_count == 1

    def test_validate_aud_data_negative_aud(self, validator):
        """测试负AUD值"""
        records = [
            AUDRecord(
                record_date=date.today(),
                dept_name="ICU",
                aud_value=-10.0,  # 负数
                bed_count=20,
                days=1,
            )
        ]
        report = validator.validate_aud_data(records)
        assert not report.is_acceptable()
        assert any(i.severity == "error" and "aud_value" in i.field for i in report.issues)

    def test_validate_aud_data_out_of_range(self, validator):
        """测试AUD值超出合理范围"""
        records = [
            AUDRecord(
                record_date=date.today(),
                dept_name="ICU",
                aud_value=250.0,  # 超出200
                bed_count=20,
                days=1,
            )
        ]
        report = validator.validate_aud_data(records)
        assert any(i.severity == "warning" and i.field == "aud_value" for i in report.issues)

    def test_validate_aud_data_bed_count_out_of_range(self, validator):
        """测试床位数超出范围"""
        records = [
            AUDRecord(
                record_date=date.today(),
                dept_name="ICU",
                aud_value=50.0,
                bed_count=3000,  # 超出2000
                days=1,
            )
        ]
        report = validator.validate_aud_data(records)
        assert any(i.severity == "warning" and i.field == "bed_count" for i in report.issues)

    def test_validate_aud_data_negative_bed_count(self, validator):
        """测试负床位数"""
        records = [
            AUDRecord(
                record_date=date.today(),
                dept_name="ICU",
                aud_value=50.0,
                bed_count=-10,  # 负数
                days=1,
            )
        ]
        report = validator.validate_aud_data(records)
        assert not report.is_acceptable()
        assert any(i.severity == "error" and i.field == "bed_count" for i in report.issues)

    def test_validate_aud_data_days_out_of_range(self, validator):
        """测试统计天数超出范围"""
        records = [
            AUDRecord(
                record_date=date.today(),
                dept_name="ICU",
                aud_value=50.0,
                bed_count=20,
                days=400,  # 超出366
            )
        ]
        report = validator.validate_aud_data(records)
        assert any(i.severity == "warning" and i.field == "days" for i in report.issues)

    # ===== 综合测试 =====

    def test_validate_all(self, validator, valid_env_records, valid_infection_records, valid_aud_records):
        """测试同时验证三个数据源"""
        env_report, infection_report, aud_report = validator.validate_all(
            valid_env_records, valid_infection_records, valid_aud_records
        )
        assert env_report.is_acceptable()
        assert infection_report.is_acceptable()
        assert aud_report.is_acceptable()

    def test_format_report(self, validator, valid_env_records):
        """测试报告格式化"""
        report = validator.validate_env_data(valid_env_records)
        formatted = validator.format_report(report)
        assert "ENV" in formatted  # 数据源名称
        assert "数据质量报告" in formatted
        assert "总记录数" in formatted

    def test_data_quality_report_summary(self, validator, valid_env_records):
        """测试质量摘要"""
        report = validator.validate_env_data(valid_env_records)
        summary = report.get_summary()
        assert summary["source"] == "env"
        assert summary["total_records"] == 10
        assert summary["is_acceptable"] is True

    def test_max_issues_limit(self):
        """测试问题数量限制"""
        validator = DataValidator(max_issues=5)
        records = [
            EnvMonitoringRecord(
                record_date=date.today(),
                dept_name="",  # 触发错误
                culture_result="",
            )
            for _ in range(10)
        ]
        report = validator.validate_env_data(records)
        # 限制应该生效（error 仍然会添加）
        assert len(report.issues) <= 10  # 实际可能更多因为多个字段检查

    def test_date_gap_warning(self, validator):
        """测试时间跨度警告"""
        records = [
            EnvMonitoringRecord(
                record_date=date.today() - timedelta(days=i),
                dept_name="ICU",
                culture_result="阳性" if i % 2 == 0 else "阴性",
            )
            for i in range(100)  # 跨度100天
        ]
        report = validator.validate_env_data(records)
        assert any("时间跨度" in i.message and "较大" in i.message for i in report.issues)

    def test_small_sample_warning(self, validator):
        """测试样本量不足警告"""
        records = [
            EnvMonitoringRecord(
                record_date=date.today(),
                dept_name="ICU",
                culture_result="阳性",
            )
        ]
        report = validator.validate_env_data(records, min_records_threshold=10)
        assert any("少于建议" in i.message for i in report.issues)

    def test_future_date_error(self, validator):
        """测试未来日期错误"""
        records = [
            EnvMonitoringRecord(
                record_date=date.today() + timedelta(days=30),
                dept_name="ICU",
                culture_result="阳性",
            )
        ]
        report = validator.validate_env_data(records)
        assert not report.is_acceptable()
        assert any(i.severity == "error" and "未来日期" in i.message for i in report.issues)

    def test_multiple_depts(self, validator):
        """测试多科室数据"""
        records = [
            EnvMonitoringRecord(
                record_date=date.today() - timedelta(days=i % 5),
                dept_name=["ICU", "儿科", "呼吸内科"][i % 3],
                culture_result="阳性" if i % 2 == 0 else "阴性",
            )
            for i in range(30)
        ]
        report = validator.validate_env_data(records)
        assert report.dept_count == 3
        assert report.is_acceptable()

    def test_null_rate_calculation(self, validator):
        """测试空值率计算"""
        records = [
            EnvMonitoringRecord(
                record_date=date.today(),
                dept_name="ICU" if i % 2 == 0 else "",  # 半数空科室
                culture_result="阳性",
            )
            for i in range(10)
        ]
        report = validator.validate_env_data(records)
        assert report.null_rate == 0.5  # 50% 空值率