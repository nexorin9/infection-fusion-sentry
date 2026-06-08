"""
感染病例数据适配器 - 感染上报数据处理
支持从 CSV/Excel 导入感染病例数据，解析并生成标准化的 InfectionCaseRecord 列表
"""
import csv
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Optional, List, Dict

from ..models import InfectionCaseRecord


class InfectionAdapter:
    """感染病例数据适配器"""

    # CSV/Excel 列名映射（支持多种常见列名）
    COLUMN_MAPPING = {
        "record_date": ["日期", "上报日期", "感染日期", "record_date", "date", "report_date"],
        "dept_name": ["科室", "病区", "department", "dept", "dept_name", "ward"],
        "infection_type": ["感染类型", "类型", "infection_type", "type", "infection"],
        "report_source": ["报告来源", "来源", "report_source", "source", "reported_by"],
        "patient_id": ["患者ID", "patient_id", "patient", "id"],
        "admission_date": ["入院日期", "admission_date", "admit_date", "adm_date"],
        "infection_site": ["感染部位", "部位", "infection_site", "site"],
    }

    # 感染类型标准化映射
    INFECTION_TYPE_MAPPING = {
        "上呼吸道": ["上呼吸道", "上呼吸道感染", "URI", "Upper respiratory"],
        "下呼吸道": ["下呼吸道", "下呼吸道感染", "LRI", "Lower respiratory", "肺炎"],
        "泌尿系统": ["泌尿系统", "泌尿道", "尿路感染", "UTI", "Urinary tract"],
        "血流": ["血流", "血流感染", "BSI", "Bloodstream", "菌血症"],
        "手术切口": ["手术切口", "切口", "SSI", "Surgical site"],
        "胃肠道": ["胃肠道", "肠道", "GI", "Gastrointestinal"],
        "其他": ["其他", "未知", "Other"],
    }

    # 报告来源标准化映射
    REPORT_SOURCE_MAPPING = {
        "临床科室": ["临床科室", "科室", "Ward", "Clinical department"],
        "检验科": ["检验科", "检验", "Lab", "Laboratory", "微生物室"],
        "院感科": ["院感科", "院感", "IPC", "Infection control"],
    }

    def __init__(self):
        self.records: List[InfectionCaseRecord] = []

    def load_from_csv(self, file_path: str) -> List[InfectionCaseRecord]:
        """从 CSV 文件加载感染病例数据"""
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"文件不存在: {file_path}")

        with open(path, encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            raw_records = list(reader)

        self.records = [self.standardize(row) for row in raw_records]
        return self.records

    def load_from_excel(self, file_path: str, sheet: Optional[str] = None) -> List[InfectionCaseRecord]:
        """从 Excel 文件加载感染病例数据（需要 openpyxl）"""
        try:
            import openpyxl
        except ImportError:
            raise ImportError("需要安装 openpyxl: pip install openpyxl")

        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"文件不存在: {file_path}")

        wb = openpyxl.load_workbook(path, data_only=True)
        if sheet:
            ws = wb[sheet]
        else:
            ws = wb.active

        # 读取表头
        headers = [cell.value for cell in ws[1]]
        rows = []
        for row in ws.iter_rows(min_row=2, values_only=True):
            if all(v is None for v in row):
                continue
            rows.append(dict(zip(headers, row)))

        self.records = [self.standardize(row) for row in rows]
        return self.records

    def standardize(self, raw_record: dict) -> InfectionCaseRecord:
        """将原始记录转换为标准化的 InfectionCaseRecord"""
        # 解析日期
        record_date = self._parse_date(self._get_field(raw_record, "record_date"))
        dept_name = self._get_field(raw_record, "dept_name") or "未知科室"
        infection_type = self._normalize_infection_type(
            self._get_field(raw_record, "infection_type") or "其他"
        )
        report_source = self._normalize_report_source(
            self._get_field(raw_record, "report_source") or "临床科室"
        )

        return InfectionCaseRecord(
            record_date=record_date,
            dept_name=dept_name,
            infection_type=infection_type,
            report_source=report_source,
            patient_id=self._get_field(raw_record, "patient_id"),
            admission_date=self._parse_date(self._get_field(raw_record, "admission_date")),
            infection_site=self._get_field(raw_record, "infection_site"),
        )

    def _normalize_infection_type(self, raw_type: str) -> str:
        """标准化感染类型"""
        raw_type = str(raw_type).strip()
        for standard, variants in self.INFECTION_TYPE_MAPPING.items():
            if raw_type in variants or raw_type == standard:
                return standard
        return "其他"

    def _normalize_report_source(self, raw_source: str) -> str:
        """标准化报告来源"""
        raw_source = str(raw_source).strip()
        for standard, variants in self.REPORT_SOURCE_MAPPING.items():
            if raw_source in variants or raw_source == standard:
                return standard
        return "临床科室"

    def aggregate_by_dept_day(self) -> Dict[str, Dict[date, int]]:
        """按科室/日期聚合感染病例数

        Returns:
            Dict[dept_name, Dict[date, case_count]]
        """
        agg: Dict[str, Dict[date, int]] = defaultdict(lambda: defaultdict(int))

        for record in self.records:
            agg[record.dept_name][record.record_date] += 1

        return dict(agg)

    def filter_by_dept(self, dept_name: str) -> List[InfectionCaseRecord]:
        """筛选指定科室的记录"""
        return [r for r in self.records if r.dept_name == dept_name]

    def filter_by_date_range(
        self, start: date, end: date
    ) -> List[InfectionCaseRecord]:
        """筛选日期范围内的记录"""
        return [
            r for r in self.records
            if start <= r.record_date <= end
        ]

    def filter_by_infection_type(
        self, infection_type: str
    ) -> List[InfectionCaseRecord]:
        """筛选指定感染类型的记录"""
        return [r for r in self.records if r.infection_type == infection_type]

    def get_dept_summary(self) -> dict:
        """获取各科室的感染病例汇总"""
        summary: Dict[str, dict] = defaultdict(lambda: {
            "total": 0,
            "by_type": defaultdict(int),
            "by_source": defaultdict(int),
        })

        for record in self.records:
            summary[record.dept_name]["total"] += 1
            summary[record.dept_name]["by_type"][record.infection_type] += 1
            summary[record.dept_name]["by_source"][record.report_source] += 1

        return dict(summary)

    def get_daily_summary(self) -> Dict[date, int]:
        """获取每日感染病例总数"""
        daily: Dict[date, int] = defaultdict(int)
        for record in self.records:
            daily[record.record_date] += 1
        return dict(daily)

    def _get_field(self, record: dict, field_name: str) -> Optional[str]:
        """根据字段名在映射表中查找对应值"""
        for alias in self.COLUMN_MAPPING.get(field_name, [field_name]):
            if alias in record:
                val = record[alias]
                if val is not None and str(val).strip():
                    return str(val).strip()
        return None

    def _parse_date(self, date_str: Optional[str]) -> Optional[date]:
        """解析日期字符串"""
        if date_str is None:
            return None

        if isinstance(date_str, date):
            return date_str
        if isinstance(date_str, datetime):
            return date_str.date()

        date_str = str(date_str).strip()

        # 尝试多种日期格式
        formats = ["%Y-%m-%d", "%Y/%m/%d", "%Y%m%d", "%d/%m/%Y", "%m/%d/%Y"]
        for fmt in formats:
            try:
                return datetime.strptime(date_str, fmt).date()
            except ValueError:
                continue

        # 尝试解析 "YYYY年MM月DD日"
        try:
            import re
            match = re.match(r"(\d+)年(\d+)月(\d+)日", date_str)
            if match:
                return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except Exception:
            pass

        return None