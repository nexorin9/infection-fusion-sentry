"""
融合引擎降级模式单元测试
"""
import pytest
from datetime import date
from src.fusion_engine import (
    FusionConfig,
    FusionEngine,
)
from src.models import AlertLevel


class TestFusionEngineFallback:
    """测试FusionEngine降级模式"""

    def setup_method(self):
        """每个测试方法运行前的 setup"""
        self.engine = FusionEngine()
        self.config = self.engine.config

    def test_normal_mode_all_sources_available(self):
        """测试正常模式下所有数据源可用"""
        self.engine.set_available_sources(True, True, True)
        assert not self.engine.is_fallback_mode()
        assert self.engine.get_available_sources() == {"env": True, "infection": True, "aud": True}

    def test_fallback_mode_one_source_missing(self):
        """测试降级模式：缺少一个数据源"""
        self.engine.set_available_sources(True, True, False)
        assert self.engine.is_fallback_mode()
        sources = self.engine.get_available_sources()
        assert sources["env"] is True
        assert sources["infection"] is True
        assert sources["aud"] is False

    def test_fallback_mode_two_sources_missing(self):
        """测试降级模式：缺少两个数据源"""
        self.engine.set_available_sources(True, False, False)
        assert self.engine.is_fallback_mode()
        sources = self.engine.get_available_sources()
        assert sources["env"] is True
        assert sources["infection"] is False
        assert sources["aud"] is False

    def test_fallback_weights_env_only(self):
        """测试降级模式只有环境监测时的权重重新分配"""
        # 原始权重: env=0.3, infection=0.4, aud=0.3
        # 降级后: env=1.0（因为只有env可用）
        self.engine.set_available_sources(True, False, False)
        env_w, infection_w, aud_w = self.engine._get_fallback_weights()
        assert abs(env_w - 1.0) < 0.001
        assert abs(infection_w - 0.0) < 0.001
        assert abs(aud_w - 0.0) < 0.001

    def test_fallback_weights_infection_only(self):
        """测试降级模式只有感染病例时的权重重新分配"""
        self.engine.set_available_sources(False, True, False)
        env_w, infection_w, aud_w = self.engine._get_fallback_weights()
        assert abs(env_w - 0.0) < 0.001
        assert abs(infection_w - 1.0) < 0.001
        assert abs(aud_w - 0.0) < 0.001

    def test_fallback_weights_aud_only(self):
        """测试降级模式只有AUD时的权重重新分配"""
        self.engine.set_available_sources(False, False, True)
        env_w, infection_w, aud_w = self.engine._get_fallback_weights()
        assert abs(env_w - 0.0) < 0.001
        assert abs(infection_w - 0.0) < 0.001
        assert abs(aud_w - 1.0) < 0.001

    def test_fallback_weights_env_and_infection(self):
        """测试降级模式有环境监测和感染病例时的权重重新分配"""
        # 原始权重: env=0.3, infection=0.4, aud=0.3
        # 降级后: env=0.3/(0.3+0.4)=0.4286, infection=0.4/(0.3+0.4)=0.5714
        self.engine.set_available_sources(True, True, False)
        env_w, infection_w, aud_w = self.engine._get_fallback_weights()
        assert abs(env_w - 0.3/0.7) < 0.001
        assert abs(infection_w - 0.4/0.7) < 0.001
        assert abs(aud_w - 0.0) < 0.001

    def test_fallback_weights_env_and_aud(self):
        """测试降级模式有环境监测和AUD时的权重重新分配"""
        # 原始权重: env=0.3, infection=0.4, aud=0.3
        # 降级后: env=0.3/(0.3+0.3)=0.5, aud=0.3/(0.3+0.3)=0.5
        self.engine.set_available_sources(True, False, True)
        env_w, infection_w, aud_w = self.engine._get_fallback_weights()
        assert abs(env_w - 0.5) < 0.001
        assert abs(infection_w - 0.0) < 0.001
        assert abs(aud_w - 0.5) < 0.001

    def test_fallback_weights_infection_and_aud(self):
        """测试降级模式有感染病例和AUD时的权重重新分配"""
        # 原始权重: env=0.3, infection=0.4, aud=0.3
        # 降级后: infection=0.4/(0.4+0.3)=0.5714, aud=0.3/(0.4+0.3)=0.4286
        self.engine.set_available_sources(False, True, True)
        env_w, infection_w, aud_w = self.engine._get_fallback_weights()
        assert abs(env_w - 0.0) < 0.001
        assert abs(infection_w - 0.4/0.7) < 0.001
        assert abs(aud_w - 0.3/0.7) < 0.001

    def test_fallback_score_env_only(self):
        """测试降级模式只有环境监测时的融合分数"""
        self.engine.set_available_sources(True, False, False)
        # 信号: env=4.0, infection=0.0, aud=0.0
        # 降级后权重: env=1.0
        # 融合分数: 4.0 * 1.0 = 4.0
        score, triggered = self.engine.compute_fusion_score(4.0, 0.0, 0.0)
        assert abs(score - 4.0) < 0.001
        assert "env" in triggered
        assert "infection" not in triggered
        assert "aud" not in triggered

    def test_fallback_score_infection_only(self):
        """测试降级模式只有感染病例时的融合分数"""
        self.engine.set_available_sources(False, True, False)
        # 信号: env=0.0, infection=4.0, aud=0.0
        # 降级后权重: infection=1.0
        # 融合分数: 4.0 * 1.0 = 4.0
        score, triggered = self.engine.compute_fusion_score(0.0, 4.0, 0.0)
        assert abs(score - 4.0) < 0.001
        assert "infection" in triggered

    def test_fallback_score_aud_only(self):
        """测试降级模式只有AUD时的融合分数"""
        self.engine.set_available_sources(False, False, True)
        # 信号: env=0.0, infection=0.0, aud=4.0
        # 降级后权重: aud=1.0
        # 融合分数: 4.0 * 1.0 = 4.0
        score, triggered = self.engine.compute_fusion_score(0.0, 0.0, 4.0)
        assert abs(score - 4.0) < 0.001
        assert "aud" in triggered

    def test_fallback_score_env_and_infection(self):
        """测试降级模式有环境监测和感染病例时的融合分数"""
        self.engine.set_available_sources(True, True, False)
        # 信号: env=4.0, infection=4.0, aud=0.0
        # 降级后权重: env=0.3/0.7, infection=0.4/0.7
        # 融合分数: 4.0*(0.3/0.7) + 4.0*(0.4/0.7) = 4.0
        score, triggered = self.engine.compute_fusion_score(4.0, 4.0, 0.0)
        assert abs(score - 4.0) < 0.001
        assert "env" in triggered
        assert "infection" in triggered
        assert "aud" not in triggered

    def test_fallback_score_all_zero(self):
        """测试降级模式下所有信号为0"""
        self.engine.set_available_sources(True, False, False)
        score, triggered = self.engine.compute_fusion_score(0.0, 0.0, 0.0)
        assert score == 0.0
        assert triggered == []

    def test_fallback_score_with_all_sources_zero(self):
        """测试降级模式三个信号都为0"""
        self.engine.set_available_sources(False, True, False)
        score, triggered = self.engine.compute_fusion_score(0.0, 0.0, 0.0)
        assert score == 0.0
        assert triggered == []

    def test_normal_mode_score_matches_fallback(self):
        """测试正常模式和高分数值一致"""
        # 正常模式
        normal_engine = FusionEngine()
        normal_score, _ = normal_engine.compute_fusion_score(4.0, 4.0, 4.0)

        # 降级模式（三源全开应该相同）
        self.engine.set_available_sources(True, True, True)
        fallback_score, _ = self.engine.compute_fusion_score(4.0, 4.0, 4.0)

        assert abs(normal_score - fallback_score) < 0.001

    def test_get_fusion_signals_fallback_mode(self):
        """测试降级模式下生成融合信号"""
        self.engine.set_available_sources(True, False, False)
        signal = self.engine.get_fusion_signals(
            dept_name="ICU",
            signal_date=date(2024, 1, 15),
            env_ewma=4.0,
            infection_ewma=0.0,
            aud_ewma=0.0,
        )
        assert signal.dept_name == "ICU"
        # env=4.0, 降级后权重=1.0, 融合分数=4.0
        assert abs(signal.fusion_score - 4.0) < 0.001
        assert signal.alert_level == AlertLevel.ORANGE  # 4.0 >= 2.5

    def test_all_sources_missing(self):
        """测试所有数据源都缺失的情况"""
        self.engine.set_available_sources(False, False, False)
        assert self.engine.is_fallback_mode()
        env_w, infection_w, aud_w = self.engine._get_fallback_weights()
        assert env_w == 0.0
        assert infection_w == 0.0
        assert aud_w == 0.0
        # 应该不会崩溃，分数为0
        score, triggered = self.engine.compute_fusion_score(0.0, 0.0, 0.0)
        assert score == 0.0
