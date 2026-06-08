"""
SPC引擎 - 统计过程控制模块
实现EWMA控制图算法，用于对院感监控指标进行时序异常检测
"""
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Tuple
from datetime import date
import math


@dataclass
class EWMAConfig:
    """EWMA控制图配置"""
    lambda_: float = 0.3  # EWMA平滑系数 (0 < lambda <= 1)
    ucl: float = 3.0  # 上控制限（标准差倍数）
    lcl: float = -3.0  # 下控制限（标准差倍数）
    target: float = 0.0  # 目标值（基准线）
    std_dev: float = 1.0  # 标准差

    def __post_init__(self):
        if not 0 < self.lambda_ <= 1:
            raise ValueError(f"lambda must be in (0, 1], got {self.lambda_}")


@dataclass
class EWMAChart:
    """单指标EWMA控制图"""
    config: EWMAConfig
    history: List[float] = field(default_factory=list)  # 历史观测值
    ewma_values: List[float] = field(default_factory=list)  # EWMA统计量序列

    def update(self, value: float) -> float:
        """
        传入新观测值，更新EWMA统计量
        Returns: 新的EWMA值
        """
        self.history.append(value)
        if len(self.ewma_values) == 0:
            # 初始EWMA值设为目标值
            ewma = self.config.target
        else:
            prev_ewma = self.ewma_values[-1]
            ewma = self.config.lambda_ * value + (1 - self.config.lambda_) * prev_ewma
        self.ewma_values.append(ewma)
        return ewma

    def get_control_limits(self) -> Tuple[float, float]:
        """
        获取当前的控制限（随时间收敛）
        EWMA控制限公式: UCL/LCL = target ± k * sigma * sqrt(lambda / (2 - lambda))
        其中 k = 3（标准差倍数）
        """
        lambda_ = self.config.lambda_
        # 收敛因子：sqrt(lambda / (2 - lambda))
        convergence_factor = math.sqrt(lambda_ / (2 - lambda_))
        k = 3.0  # 对应ucl/lcl参数
        margin = k * self.config.std_dev * convergence_factor
        return self.config.target + margin, self.config.target - margin

    def get_last_ewma(self) -> Optional[float]:
        """获取最新的EWMA值"""
        return self.ewma_values[-1] if self.ewma_values else None

    def is_anomaly(self, value: float = None) -> bool:
        """判断最新EWMA是否超出控制限"""
        ewma = value if value is not None else self.get_last_ewma()
        if ewma is None:
            return False
        ucl, lcl = self.get_control_limits()
        return ewma > ucl or ewma < lcl


@dataclass
class SPCResult:
    """SPC分析结果"""
    dept_name: str
    metric_name: str
    dates: List[date]
    values: List[float]
    ewma_values: List[float]
    ucl: float
    lcl: float
    target: float
    anomaly_mask: List[bool]  # True表示异常点
    anomaly_indices: List[int]  # 异常点索引列表


class SPCEngine:
    """SPC分析引擎"""

    def __init__(self, config: Optional[EWMAConfig] = None):
        self.default_config = config or EWMAConfig()

    def analyze_series(
        self,
        dept_name: str,
        metric_name: str,
        dates: List[date],
        values: List[float],
        config: Optional[EWMAConfig] = None
    ) -> SPCResult:
        """
        对单指标时间序列进行EWMA分析

        Args:
            dept_name: 科室名称
            metric_name: 指标名称
            dates: 日期序列
            values: 观测值序列
            config: EWMA配置（可选，使用默认配置）

        Returns:
            SPCResult: SPC分析结果
        """
        if len(dates) != len(values):
            raise ValueError("dates and values must have same length")

        cfg = config or self.default_config
        chart = EWMAChart(config=cfg)

        ewma_values = []
        for val in values:
            ewma = chart.update(val)
            ewma_values.append(ewma)

        ucl, lcl = chart.get_control_limits()

        # 标记异常点
        anomaly_mask = []
        for ewma in ewma_values:
            anomaly_mask.append(ewma > ucl or ewma < lcl)

        anomaly_indices = [i for i, is_anom in enumerate(anomaly_mask) if is_anom]

        return SPCResult(
            dept_name=dept_name,
            metric_name=metric_name,
            dates=dates,
            values=values,
            ewma_values=ewma_values,
            ucl=ucl,
            lcl=lcl,
            target=cfg.target,
            anomaly_mask=anomaly_mask,
            anomaly_indices=anomaly_indices
        )

    def get_anomaly_mask(self, spc_result: SPCResult) -> List[bool]:
        """获取异常点掩码"""
        return spc_result.anomaly_mask

    def get_spc_summary(self, spc_result: SPCResult) -> Dict:
        """
        生成SPC摘要

        Returns:
            dict包含: 科室、指标、异常点数量、异常率、平均EWMA、控制限
        """
        total_points = len(spc_result.values)
        anomaly_count = len(spc_result.anomaly_indices)
        anomaly_rate = anomaly_count / total_points if total_points > 0 else 0

        return {
            "dept_name": spc_result.dept_name,
            "metric_name": spc_result.metric_name,
            "total_points": total_points,
            "anomaly_count": anomaly_count,
            "anomaly_rate": round(anomaly_rate, 4),
            "avg_ewma": round(sum(spc_result.ewma_values) / len(spc_result.ewma_values), 4) if spc_result.ewma_values else None,
            "current_ewma": spc_result.ewma_values[-1] if spc_result.ewma_values else None,
            "ucl": round(spc_result.ucl, 4),
            "lcl": round(spc_result.lcl, 4),
            "target": spc_result.target,
            "anomaly_dates": [spc_result.dates[i] for i in spc_result.anomaly_indices]
        }

    def analyze_multi_dept(
        self,
        dept_data: Dict[str, List[Tuple[date, float]]],
        metric_name: str,
        config: Optional[EWMAConfig] = None
    ) -> Dict[str, SPCResult]:
        """
        批量分析多个科室的同一指标

        Args:
            dept_data: {科室名: [(日期, 值), ...]}
            metric_name: 指标名称
            config: EWMA配置

        Returns:
            {科室名: SPCResult}
        """
        results = {}
        for dept_name, data in dept_data.items():
            if not data:
                continue
            dates = [d for d, v in data]
            values = [v for d, v in data]
            results[dept_name] = self.analyze_series(dept_name, metric_name, dates, values, config)
        return results