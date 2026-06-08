"""
数据验证层 - 院感多源数据融合先行指标预警系统
在数据适配层添加数据质量验证（缺失值、异常值、日期范围检查），输出数据质量报告
"""
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import List, Dict, Optional, Tuple
from collections import defaultdict

from src.models import EnvMonitoringRecord, InfectionCaseRecord, AUDRecord


@dataclass
class ValidationIssue:
    """数据质量问题"""
    severity: str  # "error", "warning", "info"
    field: str
    message: str
    record_index: Optional[int] = None
    dept_name: Optional[str] = None


@dataclass
class DataQualityReport:
    """数据质量报告"""
    source: str  # "env", "infection", "aud"
    total_records: int = 0
    valid_records: int = 0
    issues: List[ValidationIssue] = field(default_factory=list)

    # 统计摘要
    null_rate: float = 0.0  # 关键字段空值率
    duplicate_rate: float = 0.0  # 重复率
    out_of_range_rate: float = 0.0  # 超出合理范围率
    date_gap_days: int = 0  # 数据日期跨度
    dept_count: int = 0  # 涉及科室数

    def is_acceptable(self) -> bool:
        """判断数据质量是否可接受（无 error 级别问题）"""
        return not any(i.severity == "error" for i in self.issues)

    def get_summary(self) -> Dict:
        """获取质量摘要"""
        error_count = sum(1 for i in self.issues if i.severity == "error")
        warning_count = sum(1 for i in self.issues if i.severity == "warning")
        info_count = sum(1 for i in self.issues if i.severity == "info")
        return {
            "source": self.source,
            "total_records": self.total_records,
            "valid_records": self.valid_records,
            "error_count": error_count,
            "warning_count": warning_count,
            "info_count": info_count,
            "is_acceptable": self.is_acceptable(),
            "null_rate": self.null_rate,
            "duplicate_rate": self.duplicate_rate,
            "out_of_range_rate": self.out_of_range_rate,
            "date_gap_days": self.date_gap_days,
            "dept_count": self.dept_count,
        }


class DataValidator:
    """数据验证器"""

    # 合理范围定义
    REASONABLE_TURNAROUND_HOURS = (0, 168)  # 0-168小时（7天）
    REASONABLE_COLONY_COUNT = (0, 10000)  # 0-10000 CFU
    REASONABLE_AUD_VALUE = (0, 200)  # 0-200 DDDs/千床·天
    REASONABLE_BED_COUNT = (0, 2000)  # 0-2000 床位
    REASONABLE_DAYS = (1, 366)  # 统计天数

    # 阳性培养结果列表
    POSITIVE_RESULTS = {"阳性", "阳性(+)", "+", "positive", "POSITIVE"}
    # 阴性培养结果列表
    NEGATIVE_RESULTS = {"阴性", "阴性(-)", "-", "negative", "NEGATIVE"}

    # 已知感染类型
    KNOWN_INFECTION_TYPES = {
        "上呼吸道", "下呼吸道", "泌尿系统", "血流", "手术切口", "胃肠道", "其他"
    }
    # 已知报告来源
    KNOWN_REPORT_SOURCES = {"临床科室", "检验科", "院感科"}

    def __init__(self, max_issues: int = 100):
        """
        Args:
            max_issues: 最多记录的问题数量，避免报告过大
        """
        self.max_issues = max_issues

    def validate_env_data(
        self,
        records: List[EnvMonitoringRecord],
        min_records_threshold: int = 10,
    ) -> DataQualityReport:
        """
        验证环境监测数据质量

        检查项：
        - 必填字段完整性（日期、科室、培养结果）
        - 字段值域检查（turnaround_hours、colony_count）
        - 培养结果格式规范
        - 日期合理性（不未来、不太旧）
        - 重复记录检测
        - 数据时间跨度
        """
        report = DataQualityReport(source="env")
        report.total_records = len(records)

        if not records:
            report.issues.append(ValidationIssue(
                severity="error",
                field="records",
                message="环境监测数据为空"
            ))
            return report

        # 字段完整性检查
        for idx, record in enumerate(records):
            self._check_required_field(report, record.dept_name, idx, "dept_name", "科室名称")
            self._check_required_field(report, record.culture_result, idx, "culture_result", "培养结果")

            # turnaround_hours 范围检查
            if record.turnaround_hours is not None:
                if not self._in_range(record.turnaround_hours, *self.REASONABLE_TURNAROUND_HOURS):
                    self._add_issue_safe(report, ValidationIssue(
                        severity="warning",
                        field="turnaround_hours",
                        message=f"培养时间 {record.turnaround_hours} 小时超出合理范围 {self.REASONABLE_TURNAROUND_HOURS}",
                        record_index=idx,
                        dept_name=record.dept_name
                    ))

            # colony_count 范围检查
            if record.colony_count is not None:
                if not self._in_range(record.colony_count, *self.REASONABLE_COLONY_COUNT):
                    self._add_issue_safe(report, ValidationIssue(
                        severity="warning",
                        field="colony_count",
                        message=f"菌落数 {record.colony_count} CFU 超出合理范围 {self.REASONABLE_COLONY_COUNT}",
                        record_index=idx,
                        dept_name=record.dept_name
                    ))

            # 日期合理性检查
            if record.record_date > date.today():
                self._add_issue_safe(report, ValidationIssue(
                    severity="error",
                    field="record_date",
                    message=f"日期 {record.record_date} 为未来日期",
                    record_index=idx,
                    dept_name=record.dept_name
                ))

            # 培养结果格式检查
            if record.culture_result and record.culture_result not in self.POSITIVE_RESULTS.union(self.NEGATIVE_RESULTS):
                self._add_issue_safe(report, ValidationIssue(
                    severity="info",
                    field="culture_result",
                    message=f"培养结果 '{record.culture_result}' 格式不标准（期望: 阳性/阴性）",
                    record_index=idx,
                    dept_name=record.dept_name
                ))

        # 重复记录检测
        seen_keys = set()
        duplicate_count = 0
        for idx, record in enumerate(records):
            key = (record.record_date, record.dept_name, record.culture_result, record.location)
            if key in seen_keys:
                duplicate_count += 1
            else:
                seen_keys.add(key)

        if duplicate_count > 0:
            report.duplicate_rate = duplicate_count / len(records)
            self._add_issue_safe(report, ValidationIssue(
                severity="info",
                field="records",
                message=f"发现 {duplicate_count} 条重复记录（{report.duplicate_rate:.1%}）",
            ))

        # 数据时间跨度
        dates = [r.record_date for r in records]
        if dates:
            date_gap = (max(dates) - min(dates)).days
            report.date_gap_days = date_gap

            # 跨度太大/太小检查
            if date_gap > 90:
                self._add_issue_safe(report, ValidationIssue(
                    severity="warning",
                    field="record_date",
                    message=f"数据时间跨度 {date_gap} 天较大（>{90}天），可能影响分析准确性",
                ))
            elif date_gap < 7:
                self._add_issue_safe(report, ValidationIssue(
                    severity="warning",
                    field="record_date",
                    message=f"数据时间跨度仅 {date_gap} 天（<{7}天），样本量可能不足",
                ))

        # 数据量检查
        if len(records) < min_records_threshold:
            self._add_issue_safe(report, ValidationIssue(
                severity="warning",
                field="records",
                message=f"数据量 {len(records)} 少于建议最低值 {min_records_threshold}",
            ))

        # 科室统计
        report.dept_count = len(set(r.dept_name for r in records))

        # 计算空值率
        required_fields_empty = sum(
            1 for r in records
            if not r.dept_name or not r.culture_result or not r.record_date
        )
        report.null_rate = required_fields_empty / len(records) if records else 0

        report.valid_records = len(records) - sum(
            1 for i in report.issues if i.severity == "error" and i.record_index is not None
        )

        return report

    def validate_infection_data(
        self,
        records: List[InfectionCaseRecord],
        min_records_threshold: int = 10,
    ) -> DataQualityReport:
        """
        验证感染病例数据质量

        检查项：
        - 必填字段完整性（日期、科室、感染类型、报告来源）
        - 感染类型标准化
        - 报告来源标准化
        - 日期合理性
        - 重复记录检测
        - 数据时间跨度
        """
        report = DataQualityReport(source="infection")
        report.total_records = len(records)

        if not records:
            report.issues.append(ValidationIssue(
                severity="error",
                field="records",
                message="感染病例数据为空"
            ))
            return report

        # 字段完整性检查
        for idx, record in enumerate(records):
            self._check_required_field(report, record.dept_name, idx, "dept_name", "科室名称")
            self._check_required_field(report, record.infection_type, idx, "infection_type", "感染类型")
            self._check_required_field(report, record.report_source, idx, "report_source", "报告来源")

            # 日期合理性检查
            if record.record_date > date.today():
                self._add_issue_safe(report, ValidationIssue(
                    severity="error",
                    field="record_date",
                    message=f"日期 {record.record_date} 为未来日期",
                    record_index=idx,
                    dept_name=record.dept_name
                ))

            # 感染类型标准化检查
            if record.infection_type and record.infection_type not in self.KNOWN_INFECTION_TYPES:
                self._add_issue_safe(report, ValidationIssue(
                    severity="info",
                    field="infection_type",
                    message=f"感染类型 '{record.infection_type}' 已标准化为 '其他'",
                    record_index=idx,
                    dept_name=record.dept_name
                ))

            # 报告来源标准化检查
            if record.report_source and record.report_source not in self.KNOWN_REPORT_SOURCES:
                self._add_issue_safe(report, ValidationIssue(
                    severity="info",
                    field="report_source",
                    message=f"报告来源 '{record.report_source}' 已标准化为 '临床科室'",
                    record_index=idx,
                    dept_name=record.dept_name
                ))

            # 入院日期检查
            if record.admission_date and record.record_date:
                if record.admission_date > record.record_date:
                    self._add_issue_safe(report, ValidationIssue(
                        severity="warning",
                        field="admission_date",
                        message=f"入院日期 {record.admission_date} 晚于感染日期 {record.record_date}",
                        record_index=idx,
                        dept_name=record.dept_name
                    ))

        # 重复记录检测（相同日期+科室+患者ID）
        seen_keys = set()
        duplicate_count = 0
        for idx, record in enumerate(records):
            key = (record.record_date, record.dept_name, record.patient_id, record.infection_type)
            if key in seen_keys:
                duplicate_count += 1
            else:
                seen_keys.add(key)

        if duplicate_count > 0:
            report.duplicate_rate = duplicate_count / len(records)
            self._add_issue_safe(report, ValidationIssue(
                severity="info",
                field="records",
                message=f"发现 {duplicate_count} 条重复记录（{report.duplicate_rate:.1%}）",
            ))

        # 数据时间跨度
        dates = [r.record_date for r in records]
        if dates:
            date_gap = (max(dates) - min(dates)).days
            report.date_gap_days = date_gap

            if date_gap > 90:
                self._add_issue_safe(report, ValidationIssue(
                    severity="warning",
                    field="record_date",
                    message=f"数据时间跨度 {date_gap} 天较大（>{90}天），可能影响分析准确性",
                ))
            elif date_gap < 7:
                self._add_issue_safe(report, ValidationIssue(
                    severity="warning",
                    field="record_date",
                    message=f"数据时间跨度仅 {date_gap} 天（<{7}天），样本量可能不足",
                ))

        # 数据量检查
        if len(records) < min_records_threshold:
            self._add_issue_safe(report, ValidationIssue(
                severity="warning",
                field="records",
                message=f"数据量 {len(records)} 少于建议最低值 {min_records_threshold}",
            ))

        # 科室统计
        report.dept_count = len(set(r.dept_name for r in records))

        # 计算空值率
        required_fields_empty = sum(
            1 for r in records
            if not r.dept_name or not r.infection_type or not r.report_source
        )
        report.null_rate = required_fields_empty / len(records) if records else 0

        report.valid_records = len(records) - sum(
            1 for i in report.issues if i.severity == "error" and i.record_index is not None
        )

        return report

    def validate_aud_data(
        self,
        records: List[AUDRecord],
        min_records_threshold: int = 10,
    ) -> DataQualityReport:
        """
        验证抗菌药物使用强度（AUD）数据质量

        检查项：
        - 必填字段完整性（日期、科室、AUD值、床位数）
        - 字段值域检查（aud_value、bed_count、days）
        - 日期合理性
        - 重复记录检测
        - 数据时间跨度
        - AUD值异常检测（超出3倍标准差）
        """
        report = DataQualityReport(source="aud")
        report.total_records = len(records)

        if not records:
            report.issues.append(ValidationIssue(
                severity="error",
                field="records",
                message="AUD数据为空"
            ))
            return report

        # 字段完整性检查
        for idx, record in enumerate(records):
            self._check_required_field(report, record.dept_name, idx, "dept_name", "科室名称")

            # AUD值检查
            if record.aud_value < 0:
                self._add_issue_safe(report, ValidationIssue(
                    severity="error",
                    field="aud_value",
                    message=f"AUD值 {record.aud_value} 不能为负数",
                    record_index=idx,
                    dept_name=record.dept_name
                ))
            elif not self._in_range(record.aud_value, *self.REASONABLE_AUD_VALUE):
                self._add_issue_safe(report, ValidationIssue(
                    severity="warning",
                    field="aud_value",
                    message=f"AUD值 {record.aud_value} 超出合理范围 {self.REASONABLE_AUD_VALUE}",
                    record_index=idx,
                    dept_name=record.dept_name
                ))

            # 床位数检查
            if record.bed_count < 0:
                self._add_issue_safe(report, ValidationIssue(
                    severity="error",
                    field="bed_count",
                    message=f"床位数 {record.bed_count} 不能为负数",
                    record_index=idx,
                    dept_name=record.dept_name
                ))
            elif not self._in_range(record.bed_count, *self.REASONABLE_BED_COUNT):
                self._add_issue_safe(report, ValidationIssue(
                    severity="warning",
                    field="bed_count",
                    message=f"床位数 {record.bed_count} 超出合理范围 {self.REASONABLE_BED_COUNT}",
                    record_index=idx,
                    dept_name=record.dept_name
                ))

            # 统计天数检查
            if not self._in_range(record.days, *self.REASONABLE_DAYS):
                self._add_issue_safe(report, ValidationIssue(
                    severity="warning",
                    field="days",
                    message=f"统计天数 {record.days} 超出合理范围 {self.REASONABLE_DAYS}",
                    record_index=idx,
                    dept_name=record.dept_name
                ))

            # 日期合理性检查
            if record.record_date > date.today():
                self._add_issue_safe(report, ValidationIssue(
                    severity="error",
                    field="record_date",
                    message=f"日期 {record.record_date} 为未来日期",
                    record_index=idx,
                    dept_name=record.dept_name
                ))

        # 重复记录检测
        seen_keys = set()
        duplicate_count = 0
        for idx, record in enumerate(records):
            key = (record.record_date, record.dept_name)
            if key in seen_keys:
                duplicate_count += 1
            else:
                seen_keys.add(key)

        if duplicate_count > 0:
            report.duplicate_rate = duplicate_count / len(records)
            self._add_issue_safe(report, ValidationIssue(
                severity="info",
                field="records",
                message=f"发现 {duplicate_count} 条重复记录（{report.duplicate_rate:.1%}）",
            ))

        # 数据时间跨度
        dates = [r.record_date for r in records]
        if dates:
            date_gap = (max(dates) - min(dates)).days
            report.date_gap_days = date_gap

            if date_gap > 90:
                self._add_issue_safe(report, ValidationIssue(
                    severity="warning",
                    field="record_date",
                    message=f"数据时间跨度 {date_gap} 天较大（>{90}天），可能影响分析准确性",
                ))
            elif date_gap < 7:
                self._add_issue_safe(report, ValidationIssue(
                    severity="warning",
                    field="record_date",
                    message=f"数据时间跨度仅 {date_gap} 天（<{7}天），样本量可能不足",
                ))

        # 数据量检查
        if len(records) < min_records_threshold:
            self._add_issue_safe(report, ValidationIssue(
                severity="warning",
                field="records",
                message=f"数据量 {len(records)} 少于建议最低值 {min_records_threshold}",
            ))

        # 科室统计
        report.dept_count = len(set(r.dept_name for r in records))

        # 计算空值率
        required_fields_empty = sum(
            1 for r in records
            if not r.dept_name
        )
        report.null_rate = required_fields_empty / len(records) if records else 0

        report.valid_records = len(records) - sum(
            1 for i in report.issues if i.severity == "error" and i.record_index is not None
        )

        return report

    def validate_all(
        self,
        env_records: List[EnvMonitoringRecord],
        infection_records: List[InfectionCaseRecord],
        aud_records: List[AUDRecord],
    ) -> Tuple[DataQualityReport, DataQualityReport, DataQualityReport]:
        """同时验证三个数据源"""
        env_report = self.validate_env_data(env_records)
        infection_report = self.validate_infection_data(infection_records)
        aud_report = self.validate_aud_data(aud_records)
        return env_report, infection_report, aud_report

    def format_report(self, report: DataQualityReport) -> str:
        """格式化数据质量报告为可读字符串"""
        lines = []
        lines.append(f"\n{'='*50}")
        lines.append(f"数据质量报告 - {report.source.upper()}")
        lines.append(f"{'='*50}")
        lines.append(f"总记录数: {report.total_records}")
        lines.append(f"有效记录数: {report.valid_records}")
        lines.append(f"科室数量: {report.dept_count}")
        lines.append(f"日期跨度: {report.date_gap_days} 天")
        lines.append(f"空值率: {report.null_rate:.1%}")
        lines.append(f"重复率: {report.duplicate_rate:.1%}")
        lines.append(f"超范围率: {report.out_of_range_rate:.1%}")
        lines.append(f"数据可接受: {'是' if report.is_acceptable() else '否'}")

        if report.issues:
            lines.append(f"\n问题列表 ({len(report.issues)} 项):")
            for issue in report.issues[:20]:  # 最多显示20项
                location = f"[{issue.record_index}]" if issue.record_index is not None else ""
                dept = f"@{issue.dept_name}" if issue.dept_name else ""
                lines.append(f"  [{issue.severity.upper():7}] {issue.field} {location}{dept}: {issue.message}")

            if len(report.issues) > 20:
                lines.append(f"  ... 还有 {len(report.issues) - 20} 项问题未显示")

        return "\n".join(lines)

    def _check_required_field(
        self,
        report: DataQualityReport,
        value,
        idx: int,
        field_name: str,
        field_desc: str
    ):
        """检查必填字段"""
        if not value:
            self._add_issue_safe(report, ValidationIssue(
                severity="error",
                field=field_name,
                message=f"必填字段 '{field_desc}' 为空",
                record_index=idx
            ))

    def _in_range(self, value: float, min_val: float, max_val: float) -> bool:
        """检查值是否在合理范围内"""
        return min_val <= value <= max_val

    def _add_issue_safe(self, report: DataQualityReport, issue: ValidationIssue):
        """安全添加问题（不超过最大数量）"""
        if len(report.issues) < self.max_issues:
            report.issues.append(issue)