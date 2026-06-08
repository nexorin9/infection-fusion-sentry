"""
融合引擎单元测试
"""
import pytest
from datetime import date, timedelta
from src.fusion_engine import (
    FusionConfig,
    FusionEngine,
)
from src.models import AlertLevel, FusionSignals


class TestFusionConfig:
    """测试FusionConfig配置验证"""

    def test_default_config(self):
        """测试默认配置"""
        config = FusionConfig()
        assert config.env_weight == 0.3
        assert config.infection_weight == 0.4
        assert config.aud_weight == 0.3
        assert config.decay_per_day == 0.05
        assert config.yellow_threshold == 1.5
        assert config.orange_threshold == 2.5
        assert config.red_threshold == 3.5
        assert config.red_min_sources == 2

    def test_weights_sum_to_one(self):
        """测试权重和为1"""
        config = FusionConfig(env_weight=0.2, infection_weight=0.5, aud_weight=0.3)
        assert config.env_weight + config.infection_weight + config.aud_weight == 1.0

    def test_invalid_weights_sum_not_one(self):
        """测试权重和不等于1时抛出异常"""
        with pytest.raises(ValueError):
            FusionConfig(env_weight=0.2, infection_weight=0.5, aud_weight=0.2)


class TestFusionEngine:
    """测试FusionEngine融合引擎"""

    def setup_method(self):
        """每个测试方法运行前的 setup"""
        self.engine = FusionEngine()
        self.config = self.engine.config

    def test_compute_fusion_score_all_zero(self):
        """测试三源信号都为0时的融合分数"""
        score, triggered = self.engine.compute_fusion_score(0.0, 0.0, 0.0)
        assert score == 0.0
        assert triggered == []

    def test_compute_fusion_score_env_only(self):
        """测试只有环境监测异常时的融合分数"""
        score, triggered = self.engine.compute_fusion_score(4.0, 0.0, 0.0)
        # env_weight = 0.3, 4.0 * 0.3 = 1.2
        assert abs(score - 1.2) < 0.001
        assert "env" in triggered
        assert "infection" not in triggered
        assert "aud" not in triggered

    def test_compute_fusion_score_infection_only(self):
        """测试只有感染病例异常时的融合分数"""
        score, triggered = self.engine.compute_fusion_score(0.0, 4.0, 0.0)
        # infection_weight = 0.4, 4.0 * 0.4 = 1.6
        assert abs(score - 1.6) < 0.001
        assert "infection" in triggered

    def test_compute_fusion_score_aud_only(self):
        """测试只有AUD异常时的融合分数"""
        score, triggered = self.engine.compute_fusion_score(0.0, 0.0, 4.0)
        # aud_weight = 0.3, 4.0 * 0.3 = 1.2
        assert abs(score - 1.2) < 0.001
        assert "aud" in triggered

    def test_compute_fusion_score_all_sources(self):
        """测试三源都有信号时的融合分数"""
        score, triggered = self.engine.compute_fusion_score(4.0, 4.0, 4.0)
        # 4.0*0.3 + 4.0*0.4 + 4.0*0.3 = 1.2 + 1.6 + 1.2 = 4.0
        assert abs(score - 4.0) < 0.001
        assert len(triggered) == 3

    def test_compute_fusion_score_with_decay(self):
        """测试带衰减的融合分数"""
        # 1天未更新，衰减 5%
        score, triggered = self.engine.compute_fusion_score(
            4.0, 0.0, 0.0,
            days_since_env=1, days_since_infection=0, days_since_aud=0
        )
        # 4.0 * 0.3 * (1 - 0.05) = 1.14
        assert abs(score - 1.14) < 0.001

    def test_compute_fusion_score_decay_7_days(self):
        """测试7天未更新的衰减"""
        score, triggered = self.engine.compute_fusion_score(
            4.0, 0.0, 0.0,
            days_since_env=7, days_since_infection=0, days_since_aud=0
        )
        # 4.0 * 0.3 * (1 - 0.05 * 7) = 4.0 * 0.3 * 0.65 = 0.78
        assert abs(score - 0.78) < 0.001

    def test_compute_fusion_score_negative_not_allowed(self):
        """测试权重计算结果不会为负"""
        score, triggered = self.engine.compute_fusion_score(
            0.0, 0.0, 0.0,
            days_since_env=100, days_since_infection=100, days_since_aud=100
        )
        assert score >= 0

    def test_get_fusion_signals_basic(self):
        """测试生成融合信号对象"""
        signal = self.engine.get_fusion_signals(
            dept_name="ICU",
            signal_date=date(2024, 1, 15),
            env_ewma=3.0,
            infection_ewma=2.0,
            aud_ewma=1.0,
        )
        assert isinstance(signal, FusionSignals)
        assert signal.dept_name == "ICU"
        assert signal.signal_date == date(2024, 1, 15)
        assert signal.env_signal == 3.0
        assert signal.infection_signal == 2.0
        assert signal.aud_signal == 1.0
        # 3.0*0.3 + 2.0*0.4 + 1.0*0.3 = 0.9 + 0.8 + 0.3 = 2.0
        assert abs(signal.fusion_score - 2.0) < 0.001

    def test_assign_alert_level_green(self):
        """测试GREEN级别赋值"""
        level = self.engine.assign_alert_level(0.5, [])
        assert level == AlertLevel.GREEN

        level = self.engine.assign_alert_level(1.4, [])
        assert level == AlertLevel.GREEN

    def test_assign_alert_level_yellow(self):
        """测试YELLOW级别赋值"""
        level = self.engine.assign_alert_level(1.5, ["env"])
        assert level == AlertLevel.YELLOW

        level = self.engine.assign_alert_level(2.4, ["env"])
        assert level == AlertLevel.YELLOW

    def test_assign_alert_level_orange(self):
        """测试ORANGE级别赋值"""
        level = self.engine.assign_alert_level(2.5, ["env"])
        assert level == AlertLevel.ORANGE

        level = self.engine.assign_alert_level(3.4, ["env"])
        assert level == AlertLevel.ORANGE

    def test_assign_alert_level_red(self):
        """测试RED级别赋值（高分+多源）"""
        # 高分但只有1个数据源，不触发RED
        level = self.engine.assign_alert_level(4.0, ["env"])
        assert level == AlertLevel.ORANGE

        # 高分且有2个数据源，触发RED
        level = self.engine.assign_alert_level(4.0, ["env", "infection"])
        assert level == AlertLevel.RED

        #分数达到阈值且有多源
        level = self.engine.assign_alert_level(3.5, ["env", "aud"])
        assert level == AlertLevel.RED

    def test_get_lead_time_env_anomaly(self):
        """测试环境监测异常时的预警提前量"""
        lead_time = self.engine.get_lead_time(4.0, 0.0, 0.0)
        assert lead_time == 5 # 环境监测默认5天

    def test_get_lead_time_aud_anomaly(self):
        """测试AUD异常时的预警提前量"""
        lead_time = self.engine.get_lead_time(0.0, 0.0, 4.0)
        assert lead_time == 2  # AUD默认2天

    def test_get_lead_time_no_anomaly(self):
        """测试无异常时的预警提前量"""
        lead_time = self.engine.get_lead_time(0.0, 0.0, 0.0)
        assert lead_time is None

    def test_batch_get_fusion_signals_dedup(self):
        """测试批量处理去重"""
        signals = [
            FusionSignals(
                dept_name="ICU",
                signal_date=date(2024, 1, 15),
                env_signal=2.0,
                infection_signal=1.0,
                aud_signal=0.5,
                fusion_score=1.5,
            ),
            # 同科室同日期，但分数更高
            FusionSignals(
                dept_name="ICU",
                signal_date=date(2024, 1, 15),
                env_signal=3.0,
                infection_signal=2.0,
                aud_signal=1.0,
                fusion_score=2.5,
            ),
        ]
        result = self.engine.batch_get_fusion_signals(signals)
        assert len(result) == 1
        assert result[0].fusion_score == 2.5

    def test_batch_get_fusion_signals_different_dept(self):
        """测试不同科室保留"""
        signals = [
            FusionSignals(
                dept_name="ICU",
                signal_date=date(2024, 1, 15),
                env_signal=2.0,
                infection_signal=1.0,
                aud_signal=0.5,
                fusion_score=1.5,
            ),
            FusionSignals(
                dept_name="急诊",
                signal_date=date(2024, 1, 15),
                env_signal=3.0,
                infection_signal=2.0,
                aud_signal=1.0,
                fusion_score=2.5,
            ),
        ]
        result = self.engine.batch_get_fusion_signals(signals)
        assert len(result) == 2

    def test_get_dept_summary(self):
        """测试科室预警汇总"""
        signals = [
            FusionSignals(
                dept_name="ICU",
                signal_date=date(2024, 1, 15),
                env_signal=2.0,
                infection_signal=1.0,
                aud_signal=0.5,
                fusion_score=1.5,
                alert_level=AlertLevel.YELLOW,
            ),
            FusionSignals(
                dept_name="ICU",
                signal_date=date(2024, 1, 16),
                env_signal=3.0,
                infection_signal=2.0,
                aud_signal=1.0,
                fusion_score=2.5,
                alert_level=AlertLevel.ORANGE,
            ),
        ]
        summary = self.engine.get_dept_summary(signals, "ICU")
        assert summary["dept_name"] == "ICU"
        assert summary["total_signals"] == 2
        assert summary["alert_counts"]["yellow"] == 1
        assert summary["alert_counts"]["orange"] == 1
        assert summary["current_level"] == AlertLevel.ORANGE

    def test_get_dept_summary_no_data(self):
        """测试无数据时的科室汇总"""
        summary = self.engine.get_dept_summary([], "ICU")
        assert summary["dept_name"] == "ICU"
        assert summary["total_signals"] == 0
        assert summary["current_level"] == AlertLevel.GREEN

    def test_custom_config_weights(self):
        """测试自定义权重配置"""
        config = FusionConfig(
            env_weight=0.2,
            infection_weight=0.5,
            aud_weight=0.3,
        )
        engine = FusionEngine(config=config)

        # infection_weight = 0.5, 4.0 * 0.5 = 2.0
        score, triggered = engine.compute_fusion_score(0.0, 4.0, 0.0)
        assert abs(score - 2.0) < 0.001

    def test_build_alert_reason(self):
        """测试预警原因描述构建"""
        reason = self.engine._build_alert_reason(["env", "infection"], 3.5)
        assert "环境监测" in reason
        assert "感染病例" in reason
        assert "3.5" in reason

    def test_build_alert_reason_no_trigger(self):
        """测试无触发时的预警原因"""
        reason = self.engine._build_alert_reason([], 0.0)
        assert "无异常信号" in reason