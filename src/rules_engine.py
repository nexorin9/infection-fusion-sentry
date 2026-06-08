"""
规则引擎 - 院感多源数据融合先行指标预警系统
实现基于领域知识的硬规则，与SPC信号联合判断
"""
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional
import statistics

from .models import EnvMonitoringRecord, InfectionCaseRecord, AUDRecord, AlertLevel


@dataclass
class RuleViolation:
    """规则违背记录"""
    rule_name: str
    dept_name: str
    violation_date: date
    severity: AlertLevel
    description: str
    triggered_value: Optional[float] = None
    threshold_value: Optional[float] = None


@dataclass
class RulesEngine:
    """辅助规则引擎"""
    # 环境培养阳性预警阈值（阳性即触发ORANGE及以上）
    env_positive_min_alert: AlertLevel = AlertLevel.ORANGE

    # AUD突增规则参数
    aud_spike_std_multiplier: float = 2.0  # 超出历史均值2倍标准差
    aud_spike_min_cases: int = 3  # 至少3天数据才计算均值

    # 感染聚集规则参数
    infection_cluster_days: int = 3  # 连续天数
    infection_cluster_threshold: int = 5  # 每天最大感染病例数阈值

    def rule_env_positive(
        self,
        env_records: list[EnvMonitoringRecord],
        dept_name: str,
        check_date: date
    ) -> list[RuleViolation]:
        """
        环境培养阳性立即预警规则
        当环境培养结果为阳性时，立即触发ORANGE及以上预警
        """
        violations = []
        # 检查当日及前3天的环境监测记录
        for days_back in range(4):
            check_day = check_date - timedelta(days=days_back)
            for record in env_records:
                if (record.dept_name == dept_name and
                    record.record_date == check_day and
                    record.culture_result == "阳性"):
                    violations.append(RuleViolation(
                        rule_name="rule_env_positive",
                        dept_name=dept_name,
                        violation_date=check_day,
                        severity=AlertLevel.ORANGE,
                        description=f"环境培养阳性：采样部位{record.location or '未知'}，"
                                   f"菌落数{record.colony_count or '未知'}CFU，培养结果{record.culture_result}",
                        triggered_value=1.0,
                        threshold_value=0.0
                    ))
                    break  # 同一天只记一次
        return violations

    def rule_aud_spike(
        self,
        aud_records: list[AUDRecord],
        dept_name: str,
        check_date: date,
        lookback_days: int = 14
    ) -> list[RuleViolation]:
        """
        AUD突增规则
        当AUD值超出历史均值 + 2倍标准差时触发预警
        """
        violations = []

        # 获取历史AUD数据（前N天的该科室数据）
        history_records = [
            r for r in aud_records
            if r.dept_name == dept_name
            and r.record_date < check_date
            and r.record_date >= check_date - timedelta(days=lookback_days)
        ]

        if len(history_records) < self.aud_spike_min_cases:
            return violations

        history_values = [r.aud_value for r in history_records]
        if not history_values:
            return violations

        mean = statistics.mean(history_values)
        # 标准差可能为0（如果历史值都相同）
        if len(history_values) > 1:
            stdev = statistics.stdev(history_values)
        else:
            stdev = 0.0

        threshold = mean + (self.aud_spike_std_multiplier * stdev)

        # 检查当日AUD是否超出阈值
        for record in aud_records:
            if (record.dept_name == dept_name and
                record.record_date == check_date):
                if record.aud_value > threshold:
                    violations.append(RuleViolation(
                        rule_name="rule_aud_spike",
                        dept_name=dept_name,
                        violation_date=check_date,
                        severity=AlertLevel.YELLOW,
                        description=f"AUD值突增：当前AUD={record.aud_value:.2f}，"
                                   f"历史均值={mean:.2f}，阈值={threshold:.2f}",
                        triggered_value=record.aud_value,
                        threshold_value=threshold
                    ))
                break

        return violations

    def rule_infection_cluster(
        self,
        infection_records: list[InfectionCaseRecord],
        dept_name: str,
        check_date: date
    ) -> list[RuleViolation]:
        """
        同科室连续N天感染病例聚集规则
        当连续3天每天感染病例数超过阈值时触发预警
        """
        violations = []

        # 检查连续N天
        daily_counts = []
        for days_back in range(self.infection_cluster_days):
            check_day = check_date - timedelta(days=days_back)
            count = sum(
                1 for r in infection_records
                if r.dept_name == dept_name and r.record_date == check_day
            )
            daily_counts.append((check_day, count))

        # 如果所有天数都超阈值
        if all(count > self.infection_cluster_threshold
               for _, count in daily_counts):
            total_cases = sum(count for _, count in daily_counts)
            violations.append(RuleViolation(
                rule_name="rule_infection_cluster",
                dept_name=dept_name,
                violation_date=check_date,
                severity=AlertLevel.ORANGE,
                description=f"感染病例聚集：连续{self.infection_cluster_days}天"
                           f"每日超阈值{self.infection_cluster_threshold}例，"
                           f"近{self.infection_cluster_days}天共{total_cases}例",
                triggered_value=float(total_cases),
                threshold_value=float(self.infection_cluster_threshold)
            ))

        return violations

    def evaluate(
        self,
        env_records: list[EnvMonitoringRecord],
        infection_records: list[InfectionCaseRecord],
        aud_records: list[AUDRecord],
        dept_name: str,
        check_date: date
    ) -> dict:
        """
        对输入数据执行所有规则
        返回各规则的违背情况
        """
        violations = []

        # 环境培养阳性规则
        violations.extend(self.rule_env_positive(env_records, dept_name, check_date))

        # AUD突增规则
        violations.extend(self.rule_aud_spike(aud_records, dept_name, check_date))

        # 感染聚集规则
        violations.extend(self.rule_infection_cluster(infection_records, dept_name, check_date))

        # 按日期分组
        by_date = {}
        for v in violations:
            date_key = v.violation_date.isoformat()
            if date_key not in by_date:
                by_date[date_key] = []
            by_date[date_key].append(v)

        return {
            "dept_name": dept_name,
            "check_date": check_date,
            "total_violations": len(violations),
            "violations": violations,
            "by_date": by_date
        }

    def get_rule_violations(
        self,
        env_records: list[EnvMonitoringRecord],
        infection_records: list[InfectionCaseRecord],
        aud_records: list[AUDRecord],
        dept_name: str,
        check_date: date
    ) -> list[RuleViolation]:
        """
        返回规则违背列表（简化接口）
        """
        result = self.evaluate(env_records, infection_records, aud_records, dept_name, check_date)
        return result["violations"]

    def get_max_severity(
        self,
        violations: list[RuleViolation]
    ) -> AlertLevel:
        """
        从违背列表中获取最高预警级别
        """
        if not violations:
            return AlertLevel.GREEN

        severity_order = [AlertLevel.GREEN, AlertLevel.YELLOW,
                         AlertLevel.ORANGE, AlertLevel.RED]
        max_severity = AlertLevel.GREEN
        for v in violations:
            if severity_order.index(v.severity) > severity_order.index(max_severity):
                max_severity = v.severity
        return max_severity