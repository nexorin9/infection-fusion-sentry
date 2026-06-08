"""
抗菌药物使用强度（AUD）数据适配器
支持从 CSV/Excel 导入 AUD 数据，解析并生成标准化的 AUDRecord 列表
"""
import csv
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional, List, Dict, Tuple

from ..models import AUDRecord


class AUDAdapter:
    """抗菌药物使用强度（AUD）数据适配器"""

    # CSV/Excel 列名映射（支持多种常见列名）
    COLUMN_MAPPING = {
        "record_date": ["日期", "统计日期", "report_date", "date", "record_date"],
        "dept_name": ["科室", "病区", "department", "dept", "dept_name", "ward"],
        "aud_value": ["AUD值", "AUD", "aud_value", "aud", "DDD"],
        "bed_count": ["床位数", "床位", "bed_count", "beds", "bed"],
        "days": ["统计天数", "天数", "days", "day"],
        "ddd_total": ["DDD总量", "DDD", "ddd_total", "total_ddd"],
        "antibiotic_names": ["抗菌药物", "药物", "antibiotics", "drugs"],
    }

    def __init__(self):
        self.records: List[AUDRecord] = []

    def load_from_csv(self, file_path: str) -> List[AUDRecord]:
        """从 CSV 文件加载 AUD 数据"""
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"文件不存在: {file_path}")

        with open(path, encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            raw_records = list(reader)

        self.records = [self.standardize(row) for row in raw_records]
        return self.records

    def load_from_excel(self, file_path: str, sheet: Optional[str] = None) -> List[AUDRecord]:
        """从 Excel 文件加载 AUD 数据（需要 openpyxl）"""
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

    def standardize(self, raw_record: dict) -> AUDRecord:
        """将原始记录转换为标准化的 AUDRecord"""
        # 解析日期
        record_date = self._parse_date(self._get_field(raw_record, "record_date"))
        dept_name = self._get_field(raw_record, "dept_name") or "未知科室"

        # 解析 AUD 值
        aud_value = self._parse_float(self._get_field(raw_record, "aud_value")) or 0.0

        # 解析床位数
        bed_count = self._parse_int(self._get_field(raw_record, "bed_count")) or 0

        # 解析统计天数
        days = self._parse_int(self._get_field(raw_record, "days")) or 1

        # 解析 DDD 总量
        ddd_total = self._parse_float(self._get_field(raw_record, "ddd_total"))

        # 解析抗菌药物名称列表
        antibiotic_str = self._get_field(raw_record, "antibiotic_names")
        antibiotic_names = None
        if antibiotic_str:
            antibiotic_names = [a.strip() for a in antibiotic_str.split(",") if a.strip()]

        return AUDRecord(
            record_date=record_date,
            dept_name=dept_name,
            aud_value=aud_value,
            bed_count=bed_count,
            days=days,
            ddd_total=ddd_total,
            antibiotic_names=antibiotic_names,
        )

    def get_trend(self, dept_name: Optional[str] = None, window: int = 7) -> Dict[str, List[Tuple[date, float]]]:
        """计算 AUD 趋势（7日移动均值）

        Args:
            dept_name: 可选，筛选指定科室
            window: 移动窗口大小，默认 7 天

        Returns:
            Dict[dept_name, List[(date, moving_avg)]]
        """
        records = self.records
        if dept_name:
            records = [r for r in records if r.dept_name == dept_name]

        # 按科室分组
        dept_records: Dict[str, List[AUDRecord]] = defaultdict(list)
        for record in records:
            dept_records[record.dept_name].append(record)

        trend: Dict[str, List[Tuple[date, float]]] = {}
        for dept, recs in dept_records.items():
            # 按日期排序
            sorted_recs = sorted(recs, key=lambda r: r.record_date)
            trend[dept] = self._compute_moving_avg(sorted_recs, window)

        return trend

    def _compute_moving_avg(self, records: List[AUDRecord], window: int) -> List[Tuple[date, float]]:
        """计算移动均值"""
        result: List[Tuple[date, float]] = []
        for i in range(len(records)):
            start_idx = max(0, i - window + 1)
            window_records = records[start_idx:i + 1]
            avg = sum(r.aud_value for r in window_records) / len(window_records)
            result.append((records[i].record_date, round(avg, 3)))
        return result

    def filter_by_dept(self, dept_name: str) -> List[AUDRecord]:
        """筛选指定科室的记录"""
        return [r for r in self.records if r.dept_name == dept_name]

    def filter_by_date_range(
        self, start: date, end: date
    ) -> List[AUDRecord]:
        """筛选日期范围内的记录"""
        return [
            r for r in self.records
            if start <= r.record_date <= end
        ]

    def get_dept_summary(self) -> dict:
        """获取各科室的 AUD 汇总"""
        summary: Dict[str, dict] = defaultdict(lambda: {
            "total": 0,
            "aud_sum": 0.0,
            "bed_sum": 0,
            "days_sum": 0,
            "avg_aud": 0.0,
        })

        for record in self.records:
            summary[record.dept_name]["total"] += 1
            summary[record.dept_name]["aud_sum"] += record.aud_value
            summary[record.dept_name]["bed_sum"] += record.bed_count
            summary[record.dept_name]["days_sum"] += record.days

        # 计算平均 AUD
        for dept, data in summary.items():
            if data["total"] > 0:
                data["avg_aud"] = round(data["aud_sum"] / data["total"], 3)

        return dict(summary)

    def get_daily_summary(self) -> Dict[date, float]:
        """获取每日平均 AUD 值"""
        daily: Dict[date, List[float]] = defaultdict(list)
        for record in self.records:
            daily[record.record_date].append(record.aud_value)

        return {
            dt: round(sum(vals) / len(vals), 3)
            for dt, vals in daily.items()
        }

    def get_high_aud_depts(self, threshold: float = 40.0) -> List[str]:
        """获取 AUD 值超过阈值的科室列表

        Args:
            threshold: AUD 阈值，默认 40.0（DDDs/千床·天）

        Returns:
            超过阈值的科室名称列表
        """
        recent = self._get_recent_records(days=7)
        dept_latest: Dict[str, float] = {}
        for record in recent:
            if record.dept_name not in dept_latest:
                dept_latest[record.dept_name] = record.aud_value
        return [dept for dept, aud in dept_latest.items() if aud > threshold]

    def _get_recent_records(self, days: int = 7) -> List[AUDRecord]:
        """获取最近 N 天的记录"""
        cutoff = date.today() - timedelta(days=days)
        return [r for r in self.records if r.record_date >= cutoff]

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

    def _parse_float(self, value: Optional[str]) -> Optional[float]:
        """解析浮点数"""
        if value is None:
            return None
        try:
            return float(str(value).strip())
        except ValueError:
            return None

    def _parse_int(self, value: Optional[str]) -> Optional[int]:
        """解析整数"""
        if value is None:
            return None
        try:
            return int(str(value).strip())
        except ValueError:
            return None