"""
Reporter模块单元测试
"""
import tempfile
import shutil
from datetime import date, timedelta
from pathlib import Path

import pytest

from src.models import AlertLevel, FusionSignals
from src.reporter import Reporter
from src.alerter import Alert


@pytest.fixture
def reporter():
    """创建Reporter实例"""
    return Reporter()


@pytest.fixture
def sample_fusion_signals():
    """创建示例融合信号数据"""
    signals = []
    base_date = date(2024, 1, 1)

    # 创建15个科室，每个科室多天数据
    depts = [
        "ICU", "呼吸内科", "心内科", "消化内科", "神经内科",
        "普外科", "骨科", "泌尿外科", "妇产科", "儿科",
        "急诊科", "血液科", "内分泌科", "肾内科", "感染科"
    ]

    for dept in depts:
        for day_offset in range(10):
            sig_date = base_date + timedelta(days=day_offset)

            # 前5个科室有异常信号
            if dept in ["ICU", "呼吸内科", "心内科", "消化内科", "神经内科"]:
                if day_offset >= 7:  # 后3天有异常
                    fusion_score = 2.5 + (day_offset - 7) * 0.3
                    alert_level = AlertLevel.ORANGE if fusion_score < 3.5 else AlertLevel.RED
                    triggered = ["env", "infection"]
                else:
                    fusion_score = 0.5
                    alert_level = AlertLevel.GREEN
                    triggered = []
            else:
                fusion_score = 0.3
                alert_level = AlertLevel.GREEN
                triggered = []

            signals.append(FusionSignals(
                dept_name=dept,
                signal_date=sig_date,
                env_signal=fusion_score * 0.3 if triggered else 0.0,
                infection_signal=fusion_score * 0.4 if triggered else 0.0,
                aud_signal=fusion_score * 0.3 if triggered else 0.0,
                fusion_score=fusion_score,
                alert_level=alert_level,
                triggered_sources=triggered,
                lead_time_days=5 if triggered else None,
                alert_reason=f"多源信号异常（环境监测、感染病例），融合评分{fusion_score:.2f}" if triggered else "无异常信号",
            ))

    return signals


@pytest.fixture
def sample_alerts():
    """创建示例预警数据"""
    alerts = []
    base_date = date(2024, 1, 8)

    alert_data = [
        ("ICU", AlertLevel.RED, 3.8, ["env", "infection", "aud"]),
        ("呼吸内科", AlertLevel.ORANGE, 2.9, ["env", "infection"]),
        ("心内科", AlertLevel.ORANGE, 2.6, ["infection"]),
        ("消化内科", AlertLevel.YELLOW, 1.8, ["env"]),
        ("神经内科", AlertLevel.YELLOW, 1.6, ["aud"]),
    ]

    for dept, level, score, sources in alert_data:
        alerts.append(Alert(
            level=level,
            dept_name=dept,
            alert_date=base_date,
            triggered_sources=sources,
            fusion_score=score,
            description=f"多源信号异常，融合评分{score:.2f}",
            remediation="加强环境清洁消毒，关注感染病例",
            lead_time_days=5,
        ))

    return alerts


class TestReporter:
    """Reporter类测试"""

    def test_init(self, reporter):
        """测试初始化"""
        assert reporter is not None
        assert reporter.alerter is not None
        assert reporter.env is not None

    def test_get_source_names(self, reporter):
        """测试获取数据源中文名称"""
        sources = ["env", "infection", "aud"]
        names = reporter._get_source_names(sources)
        assert names == ["环境监测", "感染病例", "抗菌药物使用强度"]

        sources = ["unknown"]
        names = reporter._get_source_names(sources)
        assert names == ["unknown"]

    def test_render_dept_matrix(self, reporter, sample_fusion_signals):
        """测试渲染科室预警矩阵"""
        html = reporter.render_dept_matrix(sample_fusion_signals)

        assert "<table" in html
        assert "</table>" in html
        assert "ICU" in html
        assert "呼吸内科" in html
        assert "预警级别" in html
        assert "融合评分" in html

    def test_render_dept_matrix_empty(self, reporter):
        """测试空数据的科室矩阵"""
        html = reporter.render_dept_matrix([])
        assert "<p class='no-data'>无数据</p>" in html

    def test_render_alert_list(self, reporter, sample_alerts):
        """测试渲染预警列表"""
        html = reporter.render_alert_list(sample_alerts)

        assert "<table" in html
        assert "ICU" in html
        assert "红色预警" in html
        assert "橙色预警" in html
        assert "建议整改措施" in html

    def test_render_alert_list_empty(self, reporter):
        """测试空预警列表"""
        html = reporter.render_alert_list([])
        assert "<p class='no-data'>无预警记录</p>" in html

    def test_render_ewma_chart(self, reporter, sample_fusion_signals):
        """测试渲染EWMA趋势图"""
        charts = reporter.render_ewma_chart(sample_fusion_signals)

        assert len(charts) > 0
        assert all("dept_name" in c for c in charts)
        assert all("svg" in c for c in charts)
        assert all("data_count" in c for c in charts)

        # ICU应该有数据
        icu_chart = next((c for c in charts if c["dept_name"] == "ICU"), None)
        assert icu_chart is not None
        assert icu_chart["data_count"] == 10

    def test_render_ewma_chart_empty(self, reporter):
        """测试空EWMA趋势图"""
        charts = reporter.render_ewma_chart([])
        assert charts == []

    def test_generate_html_report(self, reporter, sample_fusion_signals, sample_alerts):
        """测试生成完整HTML报告"""
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "report.html"

            result = reporter.generate_html_report(
                sample_fusion_signals,
                sample_alerts,
                str(output_path),
                title="测试报告"
            )

            assert result == str(output_path)
            assert output_path.exists()

            content = output_path.read_text(encoding="utf-8")
            assert "测试报告" in content
            assert "ICU" in content
            assert "科室预警状态矩阵" in content
            assert "EWMA趋势分析" in content
            assert "预警工单列表" in content

    def test_get_report_summary(self, reporter, sample_fusion_signals, sample_alerts):
        """测试获取报告汇总信息"""
        summary = reporter.get_report_summary(sample_fusion_signals, sample_alerts)

        assert "by_level" in summary
        assert summary["total_signals"] == len(sample_fusion_signals)
        assert summary["total_alerts"] == len(sample_alerts)
        assert "dept_stats" in summary
        assert "ICU" in summary["dept_stats"]


class TestReporterColors:
    """Reporter颜色映射测试"""

    def test_level_colors(self, reporter):
        """测试预警级别颜色映射"""
        assert reporter.LEVEL_COLORS[AlertLevel.RED] == "#dc2626"
        assert reporter.LEVEL_COLORS[AlertLevel.ORANGE] == "#f97316"
        assert reporter.LEVEL_COLORS[AlertLevel.YELLOW] == "#eab308"
        assert reporter.LEVEL_COLORS[AlertLevel.GREEN] == "#22c55e"

    def test_level_labels(self, reporter):
        """测试预警级别标签"""
        assert reporter.LEVEL_LABELS[AlertLevel.RED] == "红色预警"
        assert reporter.LEVEL_LABELS[AlertLevel.ORANGE] == "橙色预警"
        assert reporter.LEVEL_LABELS[AlertLevel.YELLOW] == "黄色预警"
        assert reporter.LEVEL_LABELS[AlertLevel.GREEN] == "绿色"