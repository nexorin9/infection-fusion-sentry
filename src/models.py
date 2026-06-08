"""
数据模型层 - 院感多源数据融合先行指标预警系统
定义三个核心数据源的数据模型及融合数据结构
"""
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Optional


class AlertLevel(Enum):
    """预警级别枚举"""
    GREEN = "green"
    YELLOW = "yellow"
    ORANGE = "orange"
    RED = "red"

    def _order_list(self) -> list:
        return [AlertLevel.GREEN, AlertLevel.YELLOW, AlertLevel.ORANGE, AlertLevel.RED]

    def __lt__(self, other: "AlertLevel") -> bool:
        return self._order_list().index(self) < self._order_list().index(other)

    def __le__(self, other: "AlertLevel") -> bool:
        return self == other or self < other

    def __gt__(self, other: "AlertLevel") -> bool:
        return self._order_list().index(self) > self._order_list().index(other)

    def __ge__(self, other: "AlertLevel") -> bool:
        return self == other or self > other


@dataclass
class EnvMonitoringRecord:
    """环境监测记录（消毒效果培养）"""
    record_date: date
    dept_name: str
    culture_result: str  # 培养结果: 阴性/阳性/未培养
    turnaround_hours: Optional[float] = None  # 培养 turnaround 时间（小时）
    sample_type: Optional[str] = None  # 样本类型: 物体表面/空气/手/医疗器械
    colony_count: Optional[int] = None  # 菌落数（CFU）
    location: Optional[str] = None  # 采样部位


@dataclass
class InfectionCaseRecord:
    """感染病例记录"""
    record_date: date
    dept_name: str
    infection_type: str  # 感染类型: 上呼吸道/下呼吸道/泌尿系统/血流/手术切口/胃肠道/其他
    report_source: str  # 报告来源: 临床科室/检验科/院感科
    patient_id: Optional[str] = None # 患者ID（脱敏）
    admission_date: Optional[date] = None  # 入院日期
    infection_site: Optional[str] = None  # 感染部位详细


@dataclass
class AUDRecord:
    """抗菌药物使用强度（AUD）记录"""
    record_date: date
    dept_name: str
    aud_value: float  # AUD值 = DDDs/床位数/住院天数×100
    bed_count: int  # 床位数
    days: int  # 统计天数
    ddd_total: Optional[float] = None  # 累计DDD值
    antibiotic_names: Optional[list] = None  # 主要抗菌药物名称列表


@dataclass
class FusionSignals:
    """融合后的加权异常信号"""
    dept_name: str
    signal_date: date

    # 三个数据源的 EWMA 异常信号（归一化到0-4）
    env_signal: float = 0.0
    infection_signal: float = 0.0
    aud_signal: float = 0.0

    # 加权融合总分
    fusion_score: float = 0.0

    # 预警级别
    alert_level: AlertLevel = AlertLevel.GREEN

    # 触发预警的数据源列表
    triggered_sources: list = field(default_factory=list)

    # 预警提前量（天），相对于临床感染报告
    lead_time_days: Optional[int] = None

    # 预警原因描述
    alert_reason: str = ""

    # EWMA 各数据源原始值（用于趋势图）
    env_ewma_raw: Optional[float] = None
    infection_ewma_raw: Optional[float] = None
    aud_ewma_raw: Optional[float] = None

    def __post_init__(self):
        """自动根据融合信号赋值预警级别"""
        if self.alert_level == AlertLevel.GREEN and self.fusion_score > 0:
            if self.fusion_score< 1.5:
                self.alert_level = AlertLevel.YELLOW
            elif self.fusion_score < 2.5:
                self.alert_level = AlertLevel.ORANGE
            else:
                self.alert_level = AlertLevel.RED