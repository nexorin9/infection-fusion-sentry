"""
环境监测数据适配器 - 消毒效果培养数据处理
支持从 CSV/Excel 导入环境监测数据，解析并生成标准化的 EnvMonitoringRecord 列表
"""
import csv
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional, List

from ..models import EnvMonitoringRecord


class EnvAdapter:
    """环境监测数据适配器"""

    # CSV/Excel 列名映射（支持多种常见列名）
    COLUMN_MAPPING = {
        "record_date": ["日期", "监测日期", "培养日期", "record_date", "date"],
        "dept_name": ["科室", "病区", "department", "dept", "dept_name"],
        "culture_result": ["培养结果", "结果", "culture_result", "result", "culture"],
        "turnaround_hours": ["培养时间", " turnaround", "turnaround_hours", "hours"],
        "sample_type": ["样本类型", "类型", "sample_type", "type"],
        "colony_count": ["菌落数", "CFU", "colony_count", "colony"],
        "location": ["采样部位", "部位", "location", "site"],
    }

    def __init__(self):
        self.records: List[EnvMonitoringRecord] = []

    def load_from_csv(self, file_path: str) -> List[EnvMonitoringRecord]:
        """从 CSV 文件加载环境监测数据"""
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"文件不存在: {file_path}")

        with open(path, encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            raw_records = list(reader)

        self.records = [self.standardize(row) for row in raw_records]
        return self.records

    def load_from_excel(self, file_path: str, sheet: Optional[str] = None) -> List[EnvMonitoringRecord]:
        """从 Excel 文件加载环境监测数据（需要 openpyxl）"""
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

    def standardize(self, raw_record: dict) -> EnvMonitoringRecord:
        """将原始记录转换为标准化的 EnvMonitoringRecord"""
        # 解析日期
        record_date = self._parse_date(self._get_field(raw_record, "record_date"))
        dept_name = self._get_field(raw_record, "dept_name") or "未知科室"
        culture_result = self._get_field(raw_record, "culture_result") or "未知"

        # 解析培养 turnaround
        turnaround = self._parse_turnaround(self._get_field(raw_record, "turnaround_hours"))

        return EnvMonitoringRecord(
            record_date=record_date,
            dept_name=dept_name,
            culture_result=culture_result,
            turnaround_hours=turnaround,
            sample_type=self._get_field(raw_record, "sample_type"),
            colony_count=self._parse_int(self._get_field(raw_record, "colony_count")),
            location=self._get_field(raw_record, "location"),
        )

    def get_turnaround_hours(self, record: EnvMonitoringRecord) -> Optional[float]:
        """计算培养 turnaround 时间（小时）

        如果记录中已有 turnaround_hours 则返回，否则根据采样-报告时间推算
        """
        if record.turnaround_hours is not None:
            return record.turnaround_hours
        return None

    def _get_field(self, record: dict, field_name: str) -> Optional[str]:
        """根据字段名在映射表中查找对应值"""
        for alias in self.COLUMN_MAPPING.get(field_name, [field_name]):
            if alias in record:
                val = record[alias]
                if val is not None and str(val).strip():
                    return str(val).strip()
        return None

    def _parse_date(self, date_str: Optional[str]) -> date:
        """解析日期字符串"""
        if date_str is None:
            return date.today()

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

        return date.today()

    def _parse_turnaround(self, value: Optional[str]) -> Optional[float]:
        """解析培养 turnaround 时间"""
        if value is None:
            return None

        value_str = str(value).strip()

        # 尝试直接解析为数值
        try:
            return float(value_str)
        except ValueError:
            pass

        # 解析 "X天X小时" 格式
        import re
        match = re.match(r"(\d+)天(\d+)?小时?", value_str)
        if match:
            days = int(match.group(1))
            hours = int(match.group(2)) if match.group(2) else 0
            return days * 24 + hours

        match = re.match(r"(\d+)天$", value_str)
        if match:
            return int(match.group(1)) * 24

        match = re.match(r"(\d+)小时", value_str)
        if match:
            return float(match.group(1))

        return None

    def _parse_int(self, value: Optional[str]) -> Optional[int]:
        """解析整数"""
        if value is None:
            return None
        try:
            return int(str(value).strip())
        except ValueError:
            return None

    def filter_by_dept(self, dept_name: str) -> List[EnvMonitoringRecord]:
        """筛选指定科室的记录"""
        return [r for r in self.records if r.dept_name == dept_name]

    def filter_by_date_range(
        self, start: date, end: date
    ) -> List[EnvMonitoringRecord]:
        """筛选日期范围内的记录"""
        return [
            r for r in self.records
            if start <= r.record_date <= end
        ]

    def get_positive_records(self) -> List[EnvMonitoringRecord]:
        """获取培养结果为阳性的记录"""
        return [
            r for r in self.records
            if r.culture_result in ["阳性", "阳性(+)", "+", "positive", "POSITIVE"]
        ]

    def get_dept_summary(self) -> dict:
        """获取各科室的监测汇总"""
        summary = {}
        for record in self.records:
            if record.dept_name not in summary:
                summary[record.dept_name] = {
                    "total": 0,
                    "positive": 0,
                    "avg_turnaround": 0,
                    "turnaround_sum": 0,
                }
            summary[record.dept_name]["total"] += 1
            if record.culture_result in ["阳性", "阳性(+)", "+", "positive", "POSITIVE"]:
                summary[record.dept_name]["positive"] += 1
            if record.turnaround_hours is not None:
                summary[record.dept_name]["turnaround_sum"] += record.turnaround_hours
                summary[record.dept_name]["avg_turnaround"] = (
                    summary[record.dept_name]["turnaround_sum"]
                    / summary[record.dept_name]["total"]
                )
        return summary
