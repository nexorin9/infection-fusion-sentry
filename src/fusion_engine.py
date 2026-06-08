"""
融合评分引擎 - 院感多源数据融合先行指标预警系统
将三个数据源的EWMA异常信号按权重加权，生成综合融合信号
"""
from dataclasses import dataclass, field
from datetime import date
from typing import List, Dict, Optional, Tuple

from .models import AlertLevel, FusionSignals
from .spc_engine import SPCEngine, EWMAConfig


@dataclass
class FusionConfig:
    """融合引擎配置"""
    # 三个数据源权重（总和为1）
    env_weight: float = 0.3
    infection_weight: float = 0.4
    aud_weight: float = 0.3

    # 超时衰减系数（每天未更新则衰减多少）
    decay_per_day: float = 0.05

    # 预警级别阈值
    yellow_threshold: float = 1.5
    orange_threshold: float = 2.5
    red_threshold: float = 3.5

    # RED预警的最小信号数
    red_min_sources: int = 2

    def __post_init__(self):
        """验证权重配置"""
        total = self.env_weight + self.infection_weight + self.aud_weight
        if abs(total - 1.0) > 0.001:
            raise ValueError(f"Weights must sum to 1.0, got {total}")


class FusionEngine:
    """多源数据融合评分引擎"""

    def __init__(self, config: Optional[FusionConfig] = None):
        self.config = config or FusionConfig()
        self.spc_engine = SPCEngine()
        # 降级模式：标记哪些数据源可用
        self._available_sources = {"env": True, "infection": True, "aud": True}

    def set_available_sources(
        self,
        has_env: bool = True,
        has_infection: bool = True,
        has_aud: bool = True,
    ):
        """
        设置可用数据源，触发降级模式

        Args:
            has_env: 环境监测数据是否可用
            has_infection: 感染病例数据是否可用
            has_aud: AUD数据是否可用
        """
        self._available_sources = {
            "env": has_env,
            "infection": has_infection,
            "aud": has_aud,
        }

    def get_available_sources(self) -> Dict[str, bool]:
        """返回当前可用数据源状态"""
        return self._available_sources.copy()

    def is_fallback_mode(self) -> bool:
        """检查是否处于降级模式（部分数据源不可用）"""
        return not all(self._available_sources.values())

    def _get_fallback_weights(self) -> Tuple[float, float, float]:
        """
        计算降级模式下的权重

        当某个数据源不可用时，将其权重按比例分配给其他可用数据源
        """
        cfg = self.config
        env_w = cfg.env_weight if self._available_sources["env"] else 0.0
        infection_w = cfg.infection_weight if self._available_sources["infection"] else 0.0
        aud_w = cfg.aud_weight if self._available_sources["aud"] else 0.0

        total = env_w + infection_w + aud_w
        if total <= 0:
            return (0.0, 0.0, 0.0)

        # 归一化，使可用数据源的权重之和为1
        return (env_w / total, infection_w / total, aud_w / total)

    def compute_fusion_score(
        self,
        env_ewma: float,
        infection_ewma: float,
        aud_ewma: float,
        days_since_env: int = 0,
        days_since_infection: int = 0,
        days_since_aud: int = 0,
    ) -> Tuple[float, List[str]]:
        """
        加权融合三源EWMA信号

        Args:
            env_ewma: 环境监测EWMA异常信号值（归一化到0-4）
            infection_ewma: 感染病例EWMA异常信号值（归一化到0-4）
            aud_ewma: AUD EWMA异常信号值（归一化到0-4）
            days_since_env: 环境监测数据距今天数（用于衰减）
            days_since_infection: 感染数据距今天数（用于衰减）
            days_since_aud: AUD数据距今天数（用于衰减）

        Returns:
            (融合分数, 触发预警的数据源列表)
        """
        cfg = self.config

        # 获取权重（降级模式下自动重新分配）
        if self.is_fallback_mode():
            env_w, infection_w, aud_w = self._get_fallback_weights()
        else:
            env_w, infection_w, aud_w = cfg.env_weight, cfg.infection_weight, cfg.aud_weight

        # 应用超时衰减
        env_weighted = env_ewma * env_w * (1 - cfg.decay_per_day * days_since_env)
        infection_weighted = infection_ewma * infection_w * (1 - cfg.decay_per_day * days_since_infection)
        aud_weighted = aud_ewma * aud_w * (1 - cfg.decay_per_day * days_since_aud)

        # 确保权重不小于0
        env_weighted = max(0, env_weighted)
        infection_weighted = max(0, infection_weighted)
        aud_weighted = max(0, aud_weighted)

        fusion_score = env_weighted + infection_weighted + aud_weighted

        # 记录触发预警的数据源
        triggered = []
        if env_ewma > 0:
            triggered.append("env")
        if infection_ewma > 0:
            triggered.append("infection")
        if aud_ewma > 0:
            triggered.append("aud")

        return fusion_score, triggered

    def get_fusion_signals(
        self,
        dept_name: str,
        signal_date: date,
        env_ewma: float,
        infection_ewma: float,
        aud_ewma: float,
        days_since_env: int = 0,
        days_since_infection: int = 0,
        days_since_aud: int = 0,
    ) -> FusionSignals:
        """
        生成单个科室某日的融合信号

        Args:
            dept_name: 科室名称
            signal_date: 信号日期
            env_ewma: 环境监测EWMA信号
            infection_ewma: 感染病例EWMA信号
            aud_ewma: AUD EWMA信号
            days_since_*: 各数据源距今天数

        Returns:
            FusionSignals: 融合信号对象
        """
        fusion_score, triggered = self.compute_fusion_score(
            env_ewma, infection_ewma, aud_ewma,
            days_since_env, days_since_infection, days_since_aud
        )

        alert_level = self.assign_alert_level(fusion_score, triggered)
        lead_time = self.get_lead_time(env_ewma, infection_ewma, aud_ewma)
        alert_reason = self._build_alert_reason(triggered, fusion_score)

        return FusionSignals(
            dept_name=dept_name,
            signal_date=signal_date,
            env_signal=env_ewma,
            infection_signal=infection_ewma,
            aud_signal=aud_ewma,
            fusion_score=fusion_score,
            alert_level=alert_level,
            triggered_sources=triggered,
            lead_time_days=lead_time,
            alert_reason=alert_reason,
            env_ewma_raw=env_ewma,
            infection_ewma_raw=infection_ewma,
            aud_ewma_raw=aud_ewma,
        )

    def assign_alert_level(
        self,
        fusion_score: float,
        triggered_sources: List[str],
    ) -> AlertLevel:
        """
        根据融合信号赋值预警级别

        Args:
            fusion_score: 融合分数
            triggered_sources: 触发预警的数据源列表

        Returns:
            AlertLevel: 预警级别
        """
        cfg = self.config

        # RED: 高分或多源触发
        if fusion_score >= cfg.red_threshold and len(triggered_sources) >= cfg.red_min_sources:
            return AlertLevel.RED

        # ORANGE: 中高分
        if fusion_score >= cfg.orange_threshold:
            return AlertLevel.ORANGE

        # YELLOW: 低分
        if fusion_score >= cfg.yellow_threshold:
            return AlertLevel.YELLOW

        return AlertLevel.GREEN

    def get_lead_time(
        self,
        env_ewma: float,
        infection_ewma: float,
        aud_ewma: float,
    ) -> Optional[int]:
        """
        计算相对临床感染报告的预警提前量

        基于各先行指标的预警时间差估算提前天数：
        - 环境培养: 通常提前3-7 天
        - AUD: 通常提前 1-3 天
        - 感染病例: 0 天（同步或滞后）

        Returns:
            预警提前天数，如有异常信号则返回估算值，否则 None
        """
        lead_time = None

        # 环境监测是最强的先行指标
        if env_ewma > 0:
            lead_time = 5  # 默认5天提前量

        # AUD次之
        if aud_ewma > 0:
            if lead_time is None:
                lead_time = 2
            else:
                lead_time = max(lead_time, 2)

        return lead_time

    def batch_get_fusion_signals(
        self,
        signals: List[FusionSignals],
    ) -> List[FusionSignals]:
        """
        批量处理融合信号列表（去重，保留最高级别）

        对于同一科室同一天的多个信号，保留预警级别最高的
        """
        # 按 (科室, 日期) 分组
        signal_map: Dict[Tuple[str, date], FusionSignals] = {}

        for sig in signals:
            key = (sig.dept_name, sig.signal_date)
            if key not in signal_map:
                signal_map[key] = sig
            else:
                # 保留融合分数更高的
                if sig.fusion_score > signal_map[key].fusion_score:
                    signal_map[key] = sig

        return list(signal_map.values())

    def get_dept_summary(
        self,
        signals: List[FusionSignals],
        dept_name: str,
    ) -> Dict:
        """
        获取指定科室的预警汇总

        Returns:
            dict: 包含预警统计、最新级别、各数据源信号均值
        """
        dept_signals = [s for s in signals if s.dept_name == dept_name]

        if not dept_signals:
            return {
                "dept_name": dept_name,
                "total_signals": 0,
                "alert_counts": {"green": 0, "yellow": 0, "orange": 0, "red": 0},
                "current_level": AlertLevel.GREEN,
                "avg_signals": {"env": 0, "infection": 0, "aud": 0},
            }

        #统计各级别数量
        alert_counts = {"green": 0, "yellow": 0, "orange": 0, "red": 0}
        for sig in dept_signals:
            alert_counts[sig.alert_level.value] += 1

        # 当前（最新）预警级别
        current_level = max(sig.alert_level for sig in dept_signals)

        # 各数据源信号均值
        avg_signals = {
            "env": sum(s.env_signal for s in dept_signals) / len(dept_signals),
            "infection": sum(s.infection_signal for s in dept_signals) / len(dept_signals),
            "aud": sum(s.aud_signal for s in dept_signals) / len(dept_signals),
        }

        return {
            "dept_name": dept_name,
            "total_signals": len(dept_signals),
            "alert_counts": alert_counts,
            "current_level": current_level,
            "avg_signals": avg_signals,
        }

    def _build_alert_reason(
        self,
        triggered_sources: List[str],
        fusion_score: float,
    ) -> str:
        """构建预警原因描述"""
        if not triggered_sources:
            return "无异常信号"

        source_names = {
            "env": "环境监测",
            "infection": "感染病例",
            "aud": "抗菌药物使用强度",
        }

        sources = [source_names.get(s, s) for s in triggered_sources]
        sources_str = "、".join(sources)

        return f"多源信号异常（{sources_str}），融合评分{fusion_score:.2f}"