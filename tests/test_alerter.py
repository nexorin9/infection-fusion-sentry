"""
单元测试 - 预警推送模块
"""
import pytest
from datetime import date
from typing import List

from src.models import AlertLevel, FusionSignals
from src.rules_engine import RuleViolation
from src.alerter import Alert, Alerter, AlertLevelColors


class TestAlerter:
    """预警推送模块测试"""

    def test_get_severity_color(self):
        """测试预警级别对应颜色"""
        alerter = Alerter()

        assert alerter.get_severity_color(AlertLevel.RED) == AlertLevelColors.RED.value
        assert alerter.get_severity_color(AlertLevel.ORANGE) == AlertLevelColors.ORANGE.value
        assert alerter.get_severity_color(AlertLevel.YELLOW) == AlertLevelColors.YELLOW.value
        assert alerter.get_severity_color(AlertLevel.GREEN) == AlertLevelColors.GREEN.value

    def test_generate_alerts_filters_green(self):
        """测试generate_alerts会过滤GREEN级别的信号"""
        alerter = Alerter()

        fusion_signals = [
            FusionSignals(
                dept_name="内科",
                signal_date=date(2024, 1, 1),
                env_signal=0.0,
                infection_signal=0.0,
                aud_signal=0.0,
                fusion_score=0.0,
                alert_level=AlertLevel.GREEN,
                triggered_sources=[],
            ),
            FusionSignals(
                dept_name="内科",
                signal_date=date(2024, 1, 2),
                env_signal=2.0,
                infection_signal=1.0,
                aud_signal=1.5,
                fusion_score=2.0,
                alert_level=AlertLevel.ORANGE,
                triggered_sources=["env", "infection"],
            ),
        ]

        alerts = alerter.generate_alerts(fusion_signals)

        # 应该只有1条非GREEN预警
        assert len(alerts) == 1
        assert alerts[0].dept_name == "内科"
        assert alerts[0].level == AlertLevel.ORANGE

    def test_generate_alerts_creates_correct_alert(self):
        """测试generate_alerts正确创建预警对象"""
        alerter = Alerter()

        fusion_signals = [
            FusionSignals(
                dept_name="ICU",
                signal_date=date(2024, 1, 5),
                env_signal=3.0,
                infection_signal=2.0,
                aud_signal=2.5,
                fusion_score=3.5,
                alert_level=AlertLevel.RED,
                triggered_sources=["env", "infection", "aud"],
                lead_time_days=5,
            ),
        ]

        alerts = alerter.generate_alerts(fusion_signals)

        assert len(alerts) == 1
        alert = alerts[0]
        assert alert.level == AlertLevel.RED
        assert alert.dept_name == "ICU"
        assert alert.alert_date == date(2024, 1, 5)
        assert alert.fusion_score == 3.5
        assert "env" in alert.triggered_sources
        assert alert.lead_time_days == 5

    def test_generate_alerts_sorts_by_level(self):
        """测试generate_alerts按预警级别排序"""
        alerter = Alerter()

        fusion_signals = [
            FusionSignals(
                dept_name="内科",
                signal_date=date(2024, 1, 1),
                env_signal=1.0,
                fusion_score=1.0,
                alert_level=AlertLevel.YELLOW,
                triggered_sources=["env"],
            ),
            FusionSignals(
                dept_name="外科",
                signal_date=date(2024, 1, 1),
                env_signal=3.0,
                fusion_score=3.5,
                alert_level=AlertLevel.RED,
                triggered_sources=["env"],
            ),
            FusionSignals(
                dept_name="ICU",
                signal_date=date(2024, 1, 1),
                env_signal=2.0,
                fusion_score=2.0,
                alert_level=AlertLevel.ORANGE,
                triggered_sources=["env"],
            ),
        ]

        alerts = alerter.generate_alerts(fusion_signals)

        assert len(alerts) == 3
        # RED应该在最前面
        assert alerts[0].level == AlertLevel.RED
        assert alerts[0].dept_name == "外科"
        assert alerts[1].level == AlertLevel.ORANGE
        assert alerts[2].level == AlertLevel.YELLOW

    def test_format_alert_text_no_color(self):
        """测试format_alert_text不使用颜色时的输出"""
        alerter = Alerter()

        alert = Alert(
            level=AlertLevel.ORANGE,
            dept_name="内科",
            alert_date=date(2024, 1, 15),
            triggered_sources=["env", "aud"],
            fusion_score=2.5,
            description="多源信号异常",
            remediation="加强环境消毒",
            lead_time_days=3,
        )

        text = alerter.format_alert_text(alert, use_color=False)

        assert "橙色预警" in text
        assert "内科" in text
        assert "2024-01-15" in text
        assert "2.50" in text
        assert "环境监测" in text
        assert "抗菌药物使用强度" in text
        assert "约3天" in text

    def test_format_alert_text_with_color(self):
        """测试format_alert_text使用颜色时的输出"""
        alerter = Alerter()

        alert = Alert(
            level=AlertLevel.RED,
            dept_name="ICU",
            alert_date=date(2024, 1, 20),
            triggered_sources=["env"],
            fusion_score=4.0,
        )

        text = alerter.format_alert_text(alert, use_color=True)

        # 应该包含ANSI颜色码
        assert "\033[" in text
        assert "红色预警" in text

    def test_format_workorder(self):
        """测试format_workorder生成工单"""
        alerter = Alerter()

        alert = Alert(
            level=AlertLevel.RED,
            dept_name="重症医学科",
            alert_date=date(2024, 1, 10),
            triggered_sources=["env", "infection"],
            fusion_score=3.8,
            description="多源信号异常（环境监测、感染病例）",
            remediation="立即进行消毒处理，加强感染防控",
            lead_time_days=5,
        )

        workorder = alerter.format_workorder(alert)

        assert "工单编号" in workorder
        assert "WO-" in workorder["工单编号"]
        assert workorder["预警级别"] == "红色（紧急）"
        assert workorder["科室"] == "重症医学科"
        assert workorder["预警日期"] == "2024-01-10"
        assert workorder["融合评分"] == "3.80"
        assert "环境监测" in workorder["触发源"]
        assert "感染病例" in workorder["触发源"]
        assert workorder["建议整改措施"] == "立即进行消毒处理，加强感染防控"
        assert workorder["预警提前天数"] == "5"
        assert "生成时间" in workorder

    def test_filter_alerts_by_level(self):
        """测试按最低预警级别过滤"""
        alerter = Alerter()

        alerts = [
            Alert(level=AlertLevel.GREEN, dept_name="A", alert_date=date(2024, 1, 1)),
            Alert(level=AlertLevel.YELLOW, dept_name="B", alert_date=date(2024, 1, 1)),
            Alert(level=AlertLevel.ORANGE, dept_name="C", alert_date=date(2024, 1, 1)),
            Alert(level=AlertLevel.RED, dept_name="D", alert_date=date(2024, 1, 1)),
        ]

        filtered = alerter.filter_alerts_by_level(alerts, AlertLevel.ORANGE)

        assert len(filtered) == 2
        assert all(a.level in [AlertLevel.ORANGE, AlertLevel.RED] for a in filtered)

    def test_filter_alerts_by_dept(self):
        """测试按科室过滤"""
        alerter = Alerter()

        alerts = [
            Alert(level=AlertLevel.RED, dept_name="内科", alert_date=date(2024, 1, 1)),
            Alert(level=AlertLevel.ORANGE, dept_name="外科", alert_date=date(2024, 1, 1)),
            Alert(level=AlertLevel.YELLOW, dept_name="内科", alert_date=date(2024, 1, 2)),
        ]

        filtered = alerter.filter_alerts_by_dept(alerts, "内科")

        assert len(filtered) == 2
        assert all(a.dept_name == "内科" for a in filtered)

    def test_get_alert_summary(self):
        """测试预警汇总统计"""
        alerter = Alerter()

        alerts = [
            Alert(level=AlertLevel.RED, dept_name="A", alert_date=date(2024, 1, 1)),
            Alert(level=AlertLevel.RED, dept_name="B", alert_date=date(2024, 1, 1)),
            Alert(level=AlertLevel.ORANGE, dept_name="C", alert_date=date(2024, 1, 1)),
            Alert(level=AlertLevel.YELLOW, dept_name="D", alert_date=date(2024, 1, 1)),
            Alert(level=AlertLevel.YELLOW, dept_name="E", alert_date=date(2024, 1, 1)),
            Alert(level=AlertLevel.YELLOW, dept_name="F", alert_date=date(2024, 1, 1)),
        ]

        summary = alerter.get_alert_summary(alerts)

        assert summary["total"] == 6
        assert summary["by_level"]["red"] == 2
        assert summary["by_level"]["orange"] == 1
        assert summary["by_level"]["yellow"] == 3
        assert summary["by_level"]["green"] == 0

    def test_build_remediation_env_positive(self):
        """测试环境监测阳性时的整改建议"""
        alerter = Alerter()

        sig = FusionSignals(
            dept_name="手术室",
            signal_date=date(2024, 1, 1),
            env_signal=3.0,
            fusion_score=3.0,
            alert_level=AlertLevel.RED,
            triggered_sources=["env"],
        )

        remediation = alerter._build_remediation(sig, None)

        assert "环境清洁消毒" in remediation or "环境" in remediation

    def test_build_remediation_with_violations(self):
        """测试带规则违背的整改建议"""
        alerter = Alerter()

        sig = FusionSignals(
            dept_name="内科",
            signal_date=date(2024, 1, 1),
            env_signal=1.0,
            infection_signal=1.0,
            fusion_score=2.0,
            alert_level=AlertLevel.ORANGE,
            triggered_sources=["env", "infection"],
        )

        violations = [
            RuleViolation(
                rule_name="rule_env_positive",
                dept_name="内科",
                violation_date=date(2024, 1, 1),
                severity=AlertLevel.ORANGE,
                description="环境培养阳性",
                triggered_value=1.0,
                threshold_value=0.0,
            ),
        ]

        remediation = alerter._build_remediation(sig, violations)

        assert "消毒" in remediation

    def test_empty_fusion_signals(self):
        """测试空融合信号列表"""
        alerter = Alerter()

        alerts = alerter.generate_alerts([])

        assert len(alerts) == 0

    def test_workorder_no_violations(self):
        """测试无规则违背时工单详情"""
        alerter = Alerter()

        alert = Alert(
            level=AlertLevel.YELLOW,
            dept_name="门诊",
            alert_date=date(2024, 2, 1),
            triggered_sources=["aud"],
            fusion_score=1.8,
            remediation="检查药品使用",
        )

        workorder = alerter.format_workorder(alert)

        assert workorder["规则违背详情"] == "无"

    def test_format_violations_empty(self):
        """测试空规则违背列表格式化"""
        alerter = Alerter()

        result = alerter._format_violations([])

        assert result == "无"

    def test_format_violations_with_data(self):
        """测试规则违背列表格式化"""
        alerter = Alerter()

        violations = [
            RuleViolation(
                rule_name="rule_env_positive",
                dept_name="内科",
                violation_date=date(2024, 1, 1),
                severity=AlertLevel.ORANGE,
                description="环境培养阳性",
                triggered_value=1.0,
                threshold_value=0.0,
            ),
            RuleViolation(
                rule_name="rule_aud_spike",
                dept_name="内科",
                violation_date=date(2024, 1, 1),
                severity=AlertLevel.YELLOW,
                description="AUD值突增",
                triggered_value=65.0,
                threshold_value=50.0,
            ),
        ]

        result = alerter._format_violations(violations)

        assert "rule_env_positive" in result
        assert "rule_aud_spike" in result
        assert "1.0" in result
        assert "65.0" in result
