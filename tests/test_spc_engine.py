"""
SPC引擎单元测试
"""
import pytest
from datetime import date, timedelta
from src.spc_engine import (
    EWMAConfig,
    EWMAChart,
    SPCEngine,
    SPCResult
)


class TestEWMAConfig:
    """测试EWMAConfig"""

    def test_default_config(self):
        """测试默认配置"""
        config = EWMAConfig()
        assert config.lambda_ == 0.3
        assert config.ucl == 3.0
        assert config.lcl == -3.0
        assert config.target == 0.0
        assert config.std_dev == 1.0

    def test_custom_config(self):
        """测试自定义配置"""
        config = EWMAConfig(lambda_=0.5, ucl=2.5, lcl=-2.5, target=1.0, std_dev=0.5)
        assert config.lambda_ == 0.5
        assert config.ucl == 2.5
        assert config.lcl == -2.5
        assert config.target == 1.0
        assert config.std_dev == 0.5

    def test_invalid_lambda_zero(self):
        """测试lambda=0时抛出异常"""
        with pytest.raises(ValueError):
            EWMAConfig(lambda_=0)

    def test_invalid_lambda_negative(self):
        """测试lambda<0时抛出异常"""
        with pytest.raises(ValueError):
            EWMAConfig(lambda_=-0.1)

    def test_invalid_lambda_gt_1(self):
        """测试lambda>1时抛出异常"""
        with pytest.raises(ValueError):
            EWMAConfig(lambda_=1.5)


class TestEWMAChart:
    """测试EWMAChart"""

    def test_initial_state(self):
        """测试初始状态"""
        config = EWMAConfig()
        chart = EWMAChart(config=config)
        assert chart.history == []
        assert chart.ewma_values == []

    def test_first_update(self):
        """测试首次更新EWMA值"""
        config = EWMAConfig(target=0.0)
        chart = EWMAChart(config=config)
        # 首次更新：EWMA = target (因为没有历史值)
        ewma = chart.update(10.0)
        assert ewma == 0.0  # 首次用target
        assert len(chart.ewma_values) == 1

    def test_subsequent_updates(self):
        """测试连续更新EWMA值"""
        config = EWMAConfig(lambda_=0.3, target=0.0)
        chart = EWMAChart(config=config)
        # 第1次: history=[10], ewma=0.0 (用target初始化)
        chart.update(10.0)
        # 第2次: ewma = 0.3*20 + 0.7*0.0 = 6.0
        ewma2 = chart.update(20.0)
        assert ewma2 == pytest.approx(6.0)
        # 第3次: ewma = 0.3*15 + 0.7*6.0 = 4.5 + 4.2 = 8.7
        ewma3 = chart.update(15.0)
        assert ewma3 == pytest.approx(8.7)

    def test_control_limits(self):
        """测试控制限计算"""
        config = EWMAConfig(lambda_=0.3, target=0.0, std_dev=1.0)
        chart = EWMAChart(config=config)
        ucl, lcl = chart.get_control_limits()
        # UCL/LCL = target ± k * sigma * sqrt(lambda/(2-lambda))
        # k=3, sigma=1, lambda=0.3
        # sqrt(0.3/(2-0.3)) = sqrt(0.3/1.7) = sqrt(0.1765) = 0.420
        # margin = 3 * 1 * 0.420 = 1.26
        assert ucl == pytest.approx(1.26, abs=0.01)
        assert lcl == pytest.approx(-1.26, abs=0.01)

    def test_control_limits_convergence(self):
        """测试控制限随时间收敛（样本量增加时控制限变窄）"""
        config = EWMAConfig(lambda_=0.3, target=0.0, std_dev=1.0)
        chart = EWMAChart(config=config)
        # 添加一些数据点
        for _ in range(10):
            chart.update(1.0)
        ucl1, lcl1 = chart.get_control_limits()
        for _ in range(10):
            chart.update(1.0)
        ucl2, lcl2 = chart.get_control_limits()
        # 控制限应该保持一致（EWMA控制限是稳态的）
        assert ucl1 == pytest.approx(ucl2, abs=0.001)
        assert lcl1 == pytest.approx(lcl2, abs=0.001)

    def test_is_anomaly_normal(self):
        """测试正常情况不是异常"""
        config = EWMAConfig(lambda_=0.3, target=0.0, std_dev=1.0)
        chart = EWMAChart(config=config)
        chart.update(0.5)  # 正常值
        assert not chart.is_anomaly()

    def test_is_anomaly_above_ucl(self):
        """测试超出上控制限"""
        config = EWMAConfig(lambda_=0.3, target=0.0, std_dev=1.0)
        chart = EWMAChart(config=config)
        # 连续更新使EWMA超出控制限
        for _ in range(20):
            chart.update(10.0)  # 持续高值
        assert chart.is_anomaly()

    def test_is_anomaly_below_lcl(self):
        """测试超出下控制限"""
        config = EWMAConfig(lambda_=0.3, target=0.0, std_dev=1.0)
        chart = EWMAChart(config=config)
        for _ in range(20):
            chart.update(-10.0)  # 持续低值
        assert chart.is_anomaly()

    def test_get_last_ewma(self):
        """测试获取最新EWMA值"""
        config = EWMAConfig()
        chart = EWMAChart(config=config)
        assert chart.get_last_ewma() is None
        chart.update(5.0)
        assert chart.get_last_ewma() == 0.0  # 首次用target
        chart.update(10.0)
        assert chart.get_last_ewma() == pytest.approx(3.0)  # 0.3*10 + 0.7*0


class TestSPCEngine:
    """测试SPCEngine"""

    def setup_method(self):
        """每个测试方法前初始化引擎"""
        self.engine = SPCEngine()

    def test_analyze_series_basic(self):
        """测试基本时间序列分析"""
        dates = [date(2024, 1, 1) + timedelta(days=i) for i in range(10)]
        values = [1.0, 1.5, 2.0, 1.8, 2.2, 3.0, 2.8, 3.5, 3.2, 4.0]
        result = self.engine.analyze_series("ICU", "test_metric", dates, values)
        assert isinstance(result, SPCResult)
        assert result.dept_name == "ICU"
        assert result.metric_name == "test_metric"
        assert len(result.dates) == 10
        assert len(result.values) == 10
        assert len(result.ewma_values) == 10

    def test_analyze_series_mismatched_lengths(self):
        """测试日期和值长度不匹配时抛出异常"""
        dates = [date(2024, 1, 1) + timedelta(days=i) for i in range(10)]
        values = [1.0, 1.5, 2.0]  # 只有3个值
        with pytest.raises(ValueError):
            self.engine.analyze_series("ICU", "test", dates, values)

    def test_analyze_series_detects_anomalies(self):
        """测试异常检测"""
        dates = [date(2024, 1, 1) + timedelta(days=i) for i in range(30)]
        # 正常值后突然出现异常高值
        values = [1.0] * 20 + [10.0] * 10
        result = self.engine.analyze_series("ICU", "test", dates, values)
        # 最后10个点应该被标记为异常
        assert sum(result.anomaly_mask) > 0

    def test_get_anomaly_mask(self):
        """测试获取异常掩码"""
        dates = [date(2024, 1, 1) + timedelta(days=i) for i in range(15)]
        values = [1.0] * 10 + [8.0] * 5
        result = self.engine.analyze_series("ICU", "test", dates, values)
        mask = self.engine.get_anomaly_mask(result)
        assert len(mask) == 15
        assert isinstance(mask[0], bool)

    def test_get_spc_summary(self):
        """测试生成SPC摘要"""
        dates = [date(2024, 1, 1) + timedelta(days=i) for i in range(20)]
        values = [1.0] * 15 + [10.0] * 5
        result = self.engine.analyze_series("ICU", "test", dates, values)
        summary = self.engine.get_spc_summary(result)
        assert summary["dept_name"] == "ICU"
        assert summary["metric_name"] == "test"
        assert summary["total_points"] == 20
        assert summary["anomaly_count"] > 0
        assert "anomaly_rate" in summary
        assert "avg_ewma" in summary
        assert "current_ewma" in summary
        assert "ucl" in summary
        assert "lcl" in summary
        assert "target" in summary
        assert "anomaly_dates" in summary

    def test_get_spc_summary_empty_series(self):
        """测试空序列的摘要"""
        config = EWMAConfig()
        chart = EWMAChart(config=config)
        result = SPCResult(
            dept_name="ICU",
            metric_name="test",
            dates=[],
            values=[],
            ewma_values=[],
            ucl=0, lcl=0, target=0,
            anomaly_mask=[],
            anomaly_indices=[]
        )
        summary = self.engine.get_spc_summary(result)
        assert summary["total_points"] == 0
        assert summary["anomaly_count"] == 0

    def test_analyze_multi_dept(self):
        """测试批量分析多科室"""
        dept_data = {
            "ICU": [(date(2024, 1, i), 1.0) for i in range(1, 11)],
            "内科": [(date(2024, 1, i), 1.5) for i in range(1, 11)],
            "外科": [(date(2024, 1, i), 2.0) for i in range(1, 11)],
        }
        results = self.engine.analyze_multi_dept(dept_data, "test_metric")
        assert len(results) == 3
        assert "ICU" in results
        assert "内科" in results
        assert "外科" in results
        for dept_name, result in results.items():
            assert result.dept_name == dept_name

    def test_analyze_multi_dept_empty_data(self):
        """测试批量分析时处理空数据"""
        dept_data = {
            "ICU": [(date(2024, 1, i), 1.0) for i in range(1, 6)],
            "空科室": [],  # 空数据
        }
        results = self.engine.analyze_multi_dept(dept_data, "test_metric")
        assert "ICU" in results
        assert "空科室" not in results  # 空数据被跳过

    def test_analyze_series_with_custom_config(self):
        """测试使用自定义配置分析"""
        config = EWMAConfig(lambda_=0.5, target=5.0, std_dev=2.0)
        dates = [date(2024, 1, 1) + timedelta(days=i) for i in range(10)]
        values = [5.0 + (i % 3 - 1) * 0.5 for i in range(10)]  # 围绕5.0波动
        result = self.engine.analyze_series("ICU", "test", dates, values, config=config)
        assert len(result.ewma_values) == 10
        # 自定义配置的控制限
        assert result.ucl != 3.0  # 不是默认的3.0
        assert result.target == 5.0


class TestSPCResult:
    """测试SPCResult数据类"""

    def test_spc_result_creation(self):
        """测试SPCResult创建"""
        dates = [date(2024, 1, 1) + timedelta(days=i) for i in range(5)]
        result = SPCResult(
            dept_name="ICU",
            metric_name="test",
            dates=dates,
            values=[1.0, 2.0, 3.0, 4.0, 5.0],
            ewma_values=[0.5, 1.2, 2.1, 3.0, 4.0],
            ucl=3.0,
            lcl=-3.0,
            target=0.0,
            anomaly_mask=[False, False, False, True, True],
            anomaly_indices=[3, 4]
        )
        assert result.dept_name == "ICU"
        assert result.metric_name == "test"
        assert len(result.dates) == 5
        assert result.anomaly_indices == [3, 4]

    def test_spc_result_no_anomalies(self):
        """测试无异常的结果"""
        dates = [date(2024, 1, 1) + timedelta(days=i) for i in range(5)]
        result = SPCResult(
            dept_name="内科",
            metric_name="normal",
            dates=dates,
            values=[1.0, 1.0, 1.0, 1.0, 1.0],
            ewma_values=[0.0, 0.3, 0.6, 0.9, 1.2],
            ucl=2.0,
            lcl=-2.0,
            target=0.0,
            anomaly_mask=[False, False, False, False, False],
            anomaly_indices=[]
        )
        assert len(result.anomaly_indices) == 0
        assert sum(result.anomaly_mask) == 0