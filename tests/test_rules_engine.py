"""
单元测试 - 规则引擎
"""
from datetime import date, timedelta
import pytest

from src.models import EnvMonitoringRecord, InfectionCaseRecord, AUDRecord, AlertLevel
from src.rules_engine import RulesEngine, RuleViolation


class TestRuleEnvPositive:
    """环境培养阳性规则测试"""

    def test_positive_culture_triggers_orange(self):
        """阳性环境培养应触发ORANGE预警"""
        engine = RulesEngine()
        env_records = [
            EnvMonitoringRecord(
                record_date=date(2024, 1, 15),
                dept_name="ICU",
                culture_result="阳性",
                location="呼吸机管道",
                colony_count=150
            )
        ]
        violations = engine.rule_env_positive(env_records, "ICU", date(2024, 1, 15))
        assert len(violations) == 1
        assert violations[0].severity == AlertLevel.ORANGE
        assert "阳性" in violations[0].description

    def test_negative_culture_no_violation(self):
        """阴性环境培养不触发预警"""
        engine = RulesEngine()
        env_records = [
            EnvMonitoringRecord(
                record_date=date(2024, 1, 15),
                dept_name="ICU",
                culture_result="阴性",
                location="手术床",
                colony_count=0
            )
        ]
        violations = engine.rule_env_positive(env_records, "ICU", date(2024, 1, 15))
        assert len(violations) == 0

    def test_no_matching_dept_no_violation(self):
        """无匹配科室不触发预警"""
        engine = RulesEngine()
        env_records = [
            EnvMonitoringRecord(
                record_date=date(2024, 1, 15),
                dept_name="ICU",
                culture_result="阳性",
                location="呼吸机管道"
            )
        ]
        violations = engine.rule_env_positive(env_records, "内科", date(2024, 1, 15))
        assert len(violations) == 0

    def test_lookback_3_days(self):
        """阳性结果在3天内也能检测到"""
        engine = RulesEngine()
        env_records = [
            EnvMonitoringRecord(
                record_date=date(2024, 1, 13),
                dept_name="ICU",
                culture_result="阳性",
                location="呼吸机管道"
            )
        ]
        # 检查日期为1月15日，向前追溯3天
        violations = engine.rule_env_positive(env_records, "ICU", date(2024, 1, 15))
        assert len(violations) == 1

    def test_same_day_multiple_records_one_violation(self):
        """同一天多条阳性记录只记一次"""
        engine = RulesEngine()
        env_records = [
            EnvMonitoringRecord(
                record_date=date(2024, 1, 15),
                dept_name="ICU",
                culture_result="阳性",
                location="呼吸机管道"
            ),
            EnvMonitoringRecord(
                record_date=date(2024, 1, 15),
                dept_name="ICU",
                culture_result="阳性",
                location="ICU床栏"
            )
        ]
        violations = engine.rule_env_positive(env_records, "ICU", date(2024, 1, 15))
        assert len(violations) == 1


class TestRuleAudSpike:
    """AUD突增规则测试"""

    def test_aud_spike_above_threshold(self):
        """AUD值超出阈值触发预警"""
        engine = RulesEngine()
        aud_records = [
            AUDRecord(record_date=date(2024, 1, 1), dept_name="ICU",
                     aud_value=50.0, bed_count=20, days=30),
            AUDRecord(record_date=date(2024, 1, 5), dept_name="ICU",
                     aud_value=52.0, bed_count=20, days=30),
            AUDRecord(record_date=date(2024, 1, 10), dept_name="ICU",
                     aud_value=48.0, bed_count=20, days=30),
            AUDRecord(record_date=date(2024, 1, 15), dept_name="ICU",
                     aud_value=100.0, bed_count=20, days=30),  # 突增
        ]
        violations = engine.rule_aud_spike(aud_records, "ICU", date(2024, 1, 15))
        assert len(violations) == 1
        assert violations[0].severity == AlertLevel.YELLOW
        assert violations[0].rule_name == "rule_aud_spike"

    def test_aud_normal_no_violation(self):
        """AUD值在正常范围内不触发预警"""
        engine = RulesEngine()
        aud_records = [
            AUDRecord(record_date=date(2024, 1, 1), dept_name="ICU",
                     aud_value=50.0, bed_count=20, days=30),
            AUDRecord(record_date=date(2024, 1, 5), dept_name="ICU",
                     aud_value=52.0, bed_count=20, days=30),
            AUDRecord(record_date=date(2024, 1, 10), dept_name="ICU",
                     aud_value=48.0, bed_count=20, days=30),
            AUDRecord(record_date=date(2024, 1, 15), dept_name="ICU",
                     aud_value=51.0, bed_count=20, days=30),  # 正常
        ]
        violations = engine.rule_aud_spike(aud_records, "ICU", date(2024, 1, 15))
        assert len(violations) == 0

    def test_insufficient_history_no_violation(self):
        """历史数据不足时不计算，避免误判"""
        engine = RulesEngine()
        aud_records = [
            AUDRecord(record_date=date(2024, 1, 14), dept_name="ICU",
                     aud_value=50.0, bed_count=20, days=30),
            AUDRecord(record_date=date(2024, 1, 15), dept_name="ICU",
                     aud_value=100.0, bed_count=20, days=30),
        ]
        violations = engine.rule_aud_spike(aud_records, "ICU", date(2024, 1, 15))
        # 只有2天历史，不足3天
        assert len(violations) == 0

    def test_different_dept_no_effect(self):
        """不同科室的数据不影响本科室计算"""
        engine = RulesEngine()
        aud_records = [
            AUDRecord(record_date=date(2024, 1, 1), dept_name="ICU",
                     aud_value=50.0, bed_count=20, days=30),
            AUDRecord(record_date=date(2024, 1, 5), dept_name="ICU",
                     aud_value=52.0, bed_count=20, days=30),
            AUDRecord(record_date=date(2024, 1, 10), dept_name="ICU",
                     aud_value=48.0, bed_count=20, days=30),
            AUDRecord(record_date=date(2024, 1, 15), dept_name="内科",
                     aud_value=100.0, bed_count=20, days=30),  # 另一个科室
        ]
        violations = engine.rule_aud_spike(aud_records, "ICU", date(2024, 1, 15))
        assert len(violations) == 0


class TestRuleInfectionCluster:
    """感染聚集规则测试"""

    def test_cluster_triggers_orange(self):
        """连续3天感染病例超阈值触发ORANGE预警"""
        engine = RulesEngine()
        # 需要每天超过5例阈值，连续3天
        infection_records = []
        for day in [13, 14, 15]:
            for i in range(6):  # 每天6例，超过阈值5
                infection_records.append(
                    InfectionCaseRecord(
                        record_date=date(2024, 1, day),
                        dept_name="ICU",
                        infection_type="下呼吸道",
                        report_source="临床科室"
                    )
                )
        violations = engine.rule_infection_cluster(
            infection_records, "ICU", date(2024, 1, 15))
        assert len(violations) == 1
        assert violations[0].severity == AlertLevel.ORANGE
        assert "聚集" in violations[0].description

    def test_not_continuous_no_violation(self):
        """不是连续3天超阈值不触发"""
        engine = RulesEngine()
        infection_records = [
            InfectionCaseRecord(record_date=date(2024, 1, 13),
                              dept_name="ICU", infection_type="下呼吸道",
                              report_source="临床科室"),
            # 1月14日无病例
            InfectionCaseRecord(record_date=date(2024, 1, 15),
                              dept_name="ICU", infection_type="下呼吸道",
                              report_source="临床科室"),
        ]
        violations = engine.rule_infection_cluster(
            infection_records, "ICU", date(2024, 1, 15))
        assert len(violations) == 0

    def test_below_threshold_no_violation(self):
        """每日病例数未超阈值不触发"""
        engine = RulesEngine()
        infection_records = [
            InfectionCaseRecord(record_date=date(2024, 1, 13),
                              dept_name="ICU", infection_type="下呼吸道",
                              report_source="临床科室"),
            InfectionCaseRecord(record_date=date(2024, 1, 14),
                              dept_name="ICU", infection_type="下呼吸道",
                              report_source="临床科室"),
            InfectionCaseRecord(record_date=date(2024, 1, 15),
                              dept_name="ICU", infection_type="下呼吸道",
                              report_source="临床科室"),
        ]
        # 默认阈值是5例，此处只有1例，不超阈值
        violations = engine.rule_infection_cluster(
            infection_records, "ICU", date(2024, 1, 15))
        assert len(violations) == 0


class TestRulesEngineEvaluate:
    """规则引擎综合评估测试"""

    def test_evaluate_all_rules(self):
        """evaluate方法执行所有规则"""
        engine = RulesEngine()
        env_records = [
            EnvMonitoringRecord(record_date=date(2024, 1, 15),
                              dept_name="ICU", culture_result="阳性",
                              location="呼吸机管道")
        ]
        infection_records = [
            InfectionCaseRecord(record_date=date(2024, 1, 13),
                              dept_name="ICU", infection_type="下呼吸道",
                              report_source="临床科室"),
            InfectionCaseRecord(record_date=date(2024, 1, 14),
                              dept_name="ICU", infection_type="下呼吸道",
                              report_source="临床科室"),
            InfectionCaseRecord(record_date=date(2024, 1, 15),
                              dept_name="ICU", infection_type="下呼吸道",
                              report_source="临床科室"),
               ]
        # 每天6例感染病例，超过阈值5
        for day in [13, 14, 15]:
            for i in range(6):
                infection_records.append(
                    InfectionCaseRecord(
                        record_date=date(2024, 1, day),
                        dept_name="ICU",
                        infection_type="下呼吸道",
                        report_source="临床科室"
                    )
                )
        aud_records = [
            AUDRecord(record_date=date(2024, 1, 1), dept_name="ICU",
                     aud_value=50.0, bed_count=20, days=30),
            AUDRecord(record_date=date(2024, 1, 5), dept_name="ICU",
                     aud_value=52.0, bed_count=20, days=30),
            AUDRecord(record_date=date(2024, 1, 10), dept_name="ICU",
                     aud_value=48.0, bed_count=20, days=30),
            AUDRecord(record_date=date(2024, 1, 15), dept_name="ICU",
                     aud_value=100.0, bed_count=20, days=30),
        ]

        result = engine.evaluate(
            env_records, infection_records, aud_records, "ICU", date(2024, 1, 15))

        assert result["dept_name"] == "ICU"
        assert result["check_date"] == date(2024, 1, 15)
        # 环境阳性 + AUD突增 + 感染聚集 = 3个违背
        assert result["total_violations"] == 3
        assert len(result["violations"]) == 3

    def test_get_rule_violations_simplified(self):
        """简化接口返回违背列表"""
        engine = RulesEngine()
        env_records = [
            EnvMonitoringRecord(record_date=date(2024, 1, 15),
                              dept_name="ICU", culture_result="阳性",
                              location="呼吸机管道")
        ]

        violations = engine.get_rule_violations(
            env_records, [], [], "ICU", date(2024, 1, 15))

        assert len(violations) == 1
        assert violations[0].rule_name == "rule_env_positive"

    def test_get_max_severity(self):
        """获取最高预警级别"""
        engine = RulesEngine()
        violations = [
            RuleViolation(
                rule_name="rule1",
                dept_name="ICU",
                violation_date=date(2024, 1, 15),
                severity=AlertLevel.YELLOW,
                description="test"
            ),
            RuleViolation(
                rule_name="rule2",
                dept_name="ICU",
                violation_date=date(2024, 1, 15),
                severity=AlertLevel.ORANGE,
                description="test"
            ),
        ]

        max_severity = engine.get_max_severity(violations)
        assert max_severity == AlertLevel.ORANGE

    def test_get_max_severity_empty(self):
        """空违背列表返回GREEN"""
        engine = RulesEngine()
        max_severity = engine.get_max_severity([])
        assert max_severity == AlertLevel.GREEN


if __name__ == "__main__":
    pytest.main([__file__, "-v"])