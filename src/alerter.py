"""
预警推送模块 - 院感多源数据融合先行指标预警系统
将SPC+规则双重判断结果生成分级预警工单
"""
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import List, Optional, Dict
from enum import Enum

from .models import AlertLevel, FusionSignals
from .rules_engine import RuleViolation, RulesEngine


class AlertLevelColors(Enum):
    """预警级别对应颜色（终端ANSI颜色码）"""
    RED = "\033[91m"      # 红色
    ORANGE = "\033[33m"   # 橙色/黄色
    YELLOW = "\033[93m"  # 浅黄色
    GREEN = "\033[92m"    # 绿色
    RESET = "\033[0m"     # 重置


@dataclass
class Alert:
    """预警记录"""
    level: AlertLevel
    dept_name: str
    alert_date: date
    # 触发该预警的信号/规则
    triggered_sources: List[str] = field(default_factory=list)
    fusion_score: float = 0.0
    # 规则引擎触发的规则违背列表
    rule_violations: List[RuleViolation] = field(default_factory=list)
    # 预警描述
    description: str = ""
    # 建议整改措施
    remediation: str = ""
    # 预警提前量（天）
    lead_time_days: Optional[int] = None


class Alerter:
    """预警推送模块"""

    def __init__(self, rules_engine: Optional[RulesEngine] = None):
        self.rules_engine = rules_engine or RulesEngine()

    def generate_alerts(
        self,
        fusion_signals: List[FusionSignals],
        rule_violations: Optional[List[RuleViolation]] = None,
    ) -> List[Alert]:
        """
        从融合信号生成预警列表

        Args:
            fusion_signals: 融合信号列表
            rule_violations: 规则违背列表（可选）

        Returns:
            Alert列表
        """
        alerts = []

        for sig in fusion_signals:
            # 只处理非GREEN级别的预警
            if sig.alert_level == AlertLevel.GREEN:
                continue

            # 构建预警描述
            description = self._build_description(sig)

            # 关联规则违背（只取本科室的）
            related = []
            if rule_violations:
                related = [v for v in rule_violations if v.dept_name == sig.dept_name]

            # 生成建议整改措施（使用过滤后的violations，避免重复）
            remediation = self._build_remediation(sig, related if related else None)

            alert = Alert(
                level=sig.alert_level,
                dept_name=sig.dept_name,
                alert_date=sig.signal_date,
                triggered_sources=sig.triggered_sources,
                fusion_score=sig.fusion_score,
                rule_violations=related,
                description=description,
                remediation=remediation,
                lead_time_days=sig.lead_time_days,
            )

            alerts.append(alert)

        # 按预警级别排序（RED > ORANGE > YELLOW > GREEN）
        level_order = {
            AlertLevel.RED: 0,
            AlertLevel.ORANGE: 1,
            AlertLevel.YELLOW: 2,
            AlertLevel.GREEN: 3,
        }
        alerts.sort(key=lambda a: (level_order[a.level], a.dept_name, a.alert_date))

        return alerts

    def get_severity_color(self, level: AlertLevel) -> str:
        """
        预警级别对应颜色

        Args:
            level: 预警级别

        Returns:
            ANSI颜色码字符串
        """
        color_map = {
            AlertLevel.RED: AlertLevelColors.RED.value,
            AlertLevel.ORANGE: AlertLevelColors.ORANGE.value,
            AlertLevel.YELLOW: AlertLevelColors.YELLOW.value,
            AlertLevel.GREEN: AlertLevelColors.GREEN.value,
        }
        return color_map.get(level, AlertLevelColors.RESET.value)

    def format_alert_text(self, alert: Alert, use_color: bool = True) -> str:
        """
        格式化预警文本（用于CLI输出）

        Args:
            alert: 预警对象
            use_color: 是否使用颜色

        Returns:
            格式化的预警文本
        """
        color_reset = AlertLevelColors.RESET.value if use_color else ""
        color = self.get_severity_color(alert.level) if use_color else ""

        level_names = {
            AlertLevel.RED: "🔴 红色预警",
            AlertLevel.ORANGE: "🟠 橙色预警",
            AlertLevel.YELLOW: "🟡 黄色预警",
            AlertLevel.GREEN: "🟢 绿色",
        }
        level_name = level_names.get(alert.level, "未知")

        # 时间格式化
        date_str = alert.alert_date.strftime("%Y-%m-%d")

        # 构建触发源描述
        source_names = {
            "env": "环境监测",
            "infection": "感染病例",
            "aud": "抗菌药物使用强度",
        }
        sources_str = "、".join([source_names.get(s, s) for s in alert.triggered_sources])

        lines = [
            f"{color}{level_name}{color_reset}",
            f"  科室: {alert.dept_name}",
            f"  日期: {date_str}",
            f"  融合评分: {alert.fusion_score:.2f}",
            f"  触发源: {sources_str}",
        ]

        if alert.lead_time_days is not None:
            lines.append(f"  预警提前: 约{alert.lead_time_days}天")

        if alert.description:
            lines.append(f"  描述: {alert.description}")

        if alert.remediation:
            lines.append(f"  建议: {alert.remediation}")

        return "\n".join(lines)

    def format_workorder(self, alert: Alert) -> Dict:
        """
        生成整改工单文本

        Args:
            alert: 预警对象

        Returns:
            dict: 包含工单各字段的字典
        """
        level_names = {
            AlertLevel.RED: "红色（紧急）",
            AlertLevel.ORANGE: "橙色（重要）",
            AlertLevel.YELLOW: "黄色（一般）",
            AlertLevel.GREEN: "绿色",
        }

        # 生成工单编号
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        dept_code = alert.dept_name[:4] if len(alert.dept_name) >= 4 else alert.dept_name
        order_no = f"WO-{dept_code}-{timestamp}"

        # 构建触发源描述
        source_names = {
            "env": "环境监测",
            "infection": "感染病例",
            "aud": "抗菌药物使用强度",
        }
        sources_str = "、".join([source_names.get(s, s) for s in alert.triggered_sources])

        return {
            "工单编号": order_no,
            "预警级别": level_names.get(alert.level, "未知"),
            "科室": alert.dept_name,
            "预警日期": alert.alert_date.strftime("%Y-%m-%d"),
            "融合评分": f"{alert.fusion_score:.2f}",
            "触发源": sources_str,
            "预警描述": alert.description,
            "建议整改措施": alert.remediation,
            "预警提前天数": str(alert.lead_time_days) if alert.lead_time_days else "N/A",
            "规则违背详情": self._format_violations(alert.rule_violations),
            "生成时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

    def _build_description(self, sig: FusionSignals) -> str:
        """构建预警描述"""
        source_names = {
            "env": "环境监测",
            "infection": "感染病例",
            "aud": "抗菌药物使用强度",
        }

        if not sig.triggered_sources:
            return "无明显异常"

        sources = [source_names.get(s, s) for s in sig.triggered_sources]
        sources_str = "、".join(sources)

        return f"多源信号异常（{sources_str}），融合评分{sig.fusion_score:.2f}"

    def _build_remediation(
        self,
        sig: FusionSignals,
        rule_violations: Optional[List[RuleViolation]] = None,
    ) -> str:
        """构建建议整改措施"""
        remendations = []

        # 基于融合信号的建议
        if "env" in sig.triggered_sources:
            remendations.append("加强环境清洁消毒，增加采样频次")

        if "infection" in sig.triggered_sources:
            remendations.append("关注感染病例，必要时进行隔离措施")

        if "aud" in sig.triggered_sources:
            remendations.append("审查抗菌药物使用合理性，降低AUD值")

        # 基于规则违背的建议（使用set去重，避免同一规则多次触发的重复文本）
        if rule_violations:
            seen_rules = set()
            for v in rule_violations:
                if v.rule_name not in seen_rules:
                    seen_rules.add(v.rule_name)
                    if v.rule_name == "rule_env_positive":
                        remendations.append("环境培养阳性：立即复查并进行消毒处理")
                    elif v.rule_name == "rule_aud_spike":
                        remendations.append("AUD突增：检查抗菌药物使用情况")
                    elif v.rule_name == "rule_infection_cluster":
                        remendations.append("感染聚集：加强科室感染防控措施")

        if not remendations:
            remendations.append("持续监测，关注后续数据变化")

        return "; ".join(remendations)

    def _format_violations(self, violations: List[RuleViolation]) -> str:
        """格式化规则违背详情"""
        if not violations:
            return "无"

        lines = []
        for v in violations:
            lines.append(
                f"- {v.rule_name}: {v.description} "
                f"(触发值={v.triggered_value}, 阈值={v.threshold_value})"
            )
        return "\n".join(lines)

    def filter_alerts_by_level(
        self,
        alerts: List[Alert],
        min_level: AlertLevel,
    ) -> List[Alert]:
        """
        按最低预警级别过滤

        Args:
            alerts: 预警列表
            min_level: 最低预警级别

        Returns:
            过滤后的预警列表
        """
        level_order = {
            AlertLevel.GREEN: 0,
            AlertLevel.YELLOW: 1,
            AlertLevel.ORANGE: 2,
            AlertLevel.RED: 3,
        }
        min_order = level_order[min_level]
        return [
            a for a in alerts
            if level_order[a.level] >= min_order
        ]

    def filter_alerts_by_dept(
        self,
        alerts: List[Alert],
        dept_name: str,
    ) -> List[Alert]:
        """
        按科室过滤

        Args:
            alerts: 预警列表
            dept_name: 科室名称

        Returns:
            过滤后的预警列表
        """
        return [a for a in alerts if a.dept_name == dept_name]

    def get_alert_summary(self, alerts: List[Alert]) -> Dict:
        """
        获取预警汇总统计

        Args:
            alerts: 预警列表

        Returns:
            dict: 包含各级别数量的统计
        """
        counts = {"red": 0, "orange": 0, "yellow": 0, "green": 0}
        for a in alerts:
            counts[a.level.value] += 1

        return {
            "total": len(alerts),
            "by_level": counts,
        }
