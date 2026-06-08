"""
报告生成器 - 院感多源数据融合先行指标预警系统
生成可视化HTML看板报告
"""
from datetime import date, datetime
from pathlib import Path
from typing import List, Dict, Optional, Tuple
import json

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .models import AlertLevel, FusionSignals
from .alerter import Alert, Alerter


class Reporter:
    """HTML报告生成器"""

    # 预警级别颜色映射（HTML/CSS格式）
    LEVEL_COLORS = {
        AlertLevel.RED: "#dc2626",
        AlertLevel.ORANGE: "#f97316",
        AlertLevel.YELLOW: "#eab308",
        AlertLevel.GREEN: "#22c55e",
    }

    LEVEL_LABELS = {
        AlertLevel.RED: "红色预警",
        AlertLevel.ORANGE: "橙色预警",
        AlertLevel.YELLOW: "黄色预警",
        AlertLevel.GREEN: "绿色",
    }

    def __init__(self, template_dir: Optional[str] = None):
        """
        初始化报告生成器

        Args:
            template_dir: 模板目录路径，默认为 templates/
        """
        if template_dir is None:
            template_dir = Path(__file__).parent.parent / "templates"
        self.template_dir = Path(template_dir)

        # 初始化Jinja2环境
        self.env = Environment(
            loader=FileSystemLoader(str(self.template_dir)),
            autoescape=select_autoescape(["html", "xml"]),
        )

        self.alerter = Alerter()

    def generate_html_report(
        self,
        fusion_signals: List[FusionSignals],
        alerts: List[Alert],
        output_path: str,
        title: str = "院感多源数据融合先行指标预警报告",
    ) -> str:
        """
        生成完整HTML报告

        Args:
            fusion_signals: 融合信号列表
            alerts: 预警列表
            output_path: 输出文件路径
            title: 报告标题

        Returns:
            生成的HTML文件路径
        """
        # 准备报告数据
        report_data = self._prepare_report_data(fusion_signals, alerts)

        # 加载模板
        template = self.env.get_template("report.html")

        # 渲染HTML
        html_content = template.render(
            title=title,
            generated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            **report_data,
        )

        #写入文件
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(html_content, encoding="utf-8")

        return str(output_path)

    def _prepare_report_data(
        self,
        fusion_signals: List[FusionSignals],
        alerts: List[Alert],
    ) -> Dict:
        """准备报告所需的各项数据"""
        # 科室预警状态矩阵
        dept_matrix = self.render_dept_matrix(fusion_signals)

        # EWMA趋势图数据
        ewma_charts = self.render_ewma_chart(fusion_signals)

        # 预警工单列表
        alert_list = self.render_alert_list(alerts)

        # 预警汇总统计
        alert_summary = self.alerter.get_alert_summary(alerts)

        # 全部科室列表
        all_depts = sorted(set(s.dept_name for s in fusion_signals))

        # 日期范围
        if fusion_signals:
            dates = [s.signal_date for s in fusion_signals]
            date_range = f"{min(dates)} ~ {max(dates)}"
        else:
            date_range = "无数据"

        return {
            "dept_matrix": dept_matrix,
            "ewma_charts": ewma_charts,
            "alert_list": alert_list,
            "alert_summary": alert_summary,
            "all_depts": all_depts,
            "date_range": date_range,
            "total_signals": len(fusion_signals),
            "total_alerts": len(alerts),
        }

    def render_dept_matrix(self, fusion_signals: List[FusionSignals]) -> str:
        """
        渲染科室预警状态矩阵（HTML table）

        Args:
            fusion_signals: 融合信号列表

        Returns:
            HTML格式的科室预警矩阵
        """
        if not fusion_signals:
            return "<p class='no-data'>无数据</p>"

        # 按科室分组，取每个科室最新一天的预警状态
        dept_latest: Dict[str, FusionSignals] = {}
        for sig in fusion_signals:
            key = sig.dept_name
            if key not in dept_latest:
                dept_latest[key] = sig
            elif sig.signal_date > dept_latest[key].signal_date:
                dept_latest[key] = sig

        # 按预警级别排序（RED > ORANGE > YELLOW > GREEN）
        level_order = {AlertLevel.RED: 0, AlertLevel.ORANGE: 1, AlertLevel.YELLOW: 2, AlertLevel.GREEN: 3}
        sorted_depts = sorted(
            dept_latest.items(),
            key=lambda x: (level_order.get(x[1].alert_level, 99), x[0])
        )

        # 构建HTML table
        rows = []
        for dept_name, sig in sorted_depts:
            color = self.LEVEL_COLORS.get(sig.alert_level, "#9ca3af")
            level_label = self.LEVEL_LABELS.get(sig.alert_level, "未知")
            score = f"{sig.fusion_score:.2f}"
            triggered = "、".join(self._get_source_names(sig.triggered_sources)) or "无"

            rows.append(f"""
            <tr>
                <td class="dept-name">{dept_name}</td>
                <td class="level-cell" style="background-color: {color}; color: white;">
                    {level_label}
                </td>
                <td class="score-cell">{score}</td>
                <td class="triggered-cell">{triggered}</td>
                <td class="date-cell">{sig.signal_date}</td>
            </tr>
            """)

        html = f"""
        <table class="dept-matrix">
            <thead>
                <tr>
                    <th>科室</th>
                    <th>预警级别</th>
                    <th>融合评分</th>
                    <th>触发源</th>
                    <th>最新日期</th>
                </tr>
            </thead>
            <tbody>
                {"".join(rows)}
            </tbody>
        </table>
        """
        return html

    def render_ewma_chart(self, fusion_signals: List[FusionSignals]) -> List[Dict]:
        """
        渲染EWMA趋势图（SVG inline）

        Args:
            fusion_signals: 融合信号列表

        Returns:
            包含各科室EWMA趋势图数据的列表
        """
        if not fusion_signals:
            return []

        # 按科室分组
        dept_data: Dict[str, List[FusionSignals]] = {}
        for sig in fusion_signals:
            if sig.dept_name not in dept_data:
                dept_data[sig.dept_name] = []
            dept_data[sig.dept_name].append(sig)

        charts = []
        for dept_name, signals in dept_data.items():
            # 按日期排序
            signals.sort(key=lambda x: x.signal_date)

            # 提取数据
            dates = [s.signal_date.strftime("%m-%d") for s in signals]
            env_values = [s.env_signal for s in signals]
            infection_values = [s.infection_signal for s in signals]
            aud_values = [s.aud_signal for s in signals]
            fusion_scores = [s.fusion_score for s in signals]

            # SVG参数
            width = 600
            height = 200
            padding = 40
            chart_width = width - 2 * padding
            chart_height = height - 2 * padding

            # 计算数据范围
            all_values = env_values + infection_values + aud_values + fusion_scores
            max_val = max(all_values) if all_values else 4
            min_val = min(all_values) if all_values else 0
            val_range = max_val - min_val if max_val != min_val else 1

            # 绘制折线
            def scale_x(i: int, n: int) -> float:
                return padding + i * chart_width / (n - 1) if n > 1 else padding + chart_width / 2

            def scale_y(v: float) -> float:
                return height - padding - (v - min_val) / val_range * chart_height

            def path_for(values: list) -> str:
                if len(values) < 2:
                    return ""
                points = [f"{scale_x(i, len(values)):.1f},{scale_y(values[i]):.1f}" for i in range(len(values))]
                return f"M {' '.join(points)}"

            # 生成图例项
            legend_items = [
                ("环境监测", "#22c55e"),
                ("感染病例", "#3b82f6"),
                ("AUD", "#a855f7"),
                ("融合评分", "#ef4444"),
            ]

            legend_html = "".join([
                f"<span class='legend-item'><span class='legend-color' style='background:{color}'></span>{name}</span>"
                for name, color in legend_items
            ])

            # SVG内容
            svg_content = f"""
            <svg class="ewma-chart" viewBox="0 0 {width} {height}" xmlns="http://www.w3.org/2000/svg">
                <!-- 背景网格 -->
                <rect width="{width}" height="{height}" fill="#f8fafc"/>

                <!-- 控制线 -->
                <line x1="{padding}" y1="{scale_y(0)}" x2="{width - padding}" y2="{scale_y(0)}"
                      stroke="#e2e8f0" stroke-width="1" stroke-dasharray="4"/>

                <!-- 数据线 -->
                <path d="{path_for(env_values)}" stroke="#22c55e" stroke-width="2" fill="none"/>
                <path d="{path_for(infection_values)}" stroke="#3b82f6" stroke-width="2" fill="none"/>
                <path d="{path_for(aud_values)}" stroke="#a855f7" stroke-width="2" fill="none"/>
                <path d="{path_for(fusion_scores)}" stroke="#ef4444" stroke-width="2" fill="none" stroke-dasharray="4"/>

                <!-- 数据点 -->
                {self._render_data_points(env_values, "#22c55e")}
                {self._render_data_points(infection_values, "#3b82f6")}
                {self._render_data_points(aud_values, "#a855f7")}
                {self._render_data_points(fusion_scores, "#ef4444")}

                <!-- X轴标签 -->
                {self._render_x_axis(dates, width, height, padding)}

                <!-- Y轴标签 -->
                {self._render_y_axis(min_val, max_val, height, padding)}

                <!-- 图例 -->
                <g transform="translate({padding},10)">
                    {legend_html.replace("class='legend-item'", "class='legend-item'")}
                </g>
            </svg>
            """

            charts.append({
                "dept_name": dept_name,
                "svg": svg_content,
                "data_count": len(signals),
            })

        return charts

    def _render_data_points(self, values: list, color: str) -> str:
        """渲染数据点"""
        if len(values) < 2:
            return ""
        n = len(values)
        padding = 40
        width = 600
        height = 200
        chart_width = width - 2 * padding
        chart_height = height - 2 * padding
        all_values = values
        max_val = max(all_values)
        min_val = min(all_values)
        val_range = max_val - min_val if max_val != min_val else 1

        def scale_x(i: int) -> float:
            return padding + i * chart_width / (n - 1) if n > 1 else padding + chart_width / 2

        def scale_y(v: float) -> float:
            return height - padding - (v - min_val) / val_range * chart_height

        points = []
        for i, v in enumerate(values):
            x = scale_x(i)
            y = scale_y(v)
            points.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="{color}"/>')
        return "".join(points)

    def _render_x_axis(self, labels: list, width: int, height: int, padding: int) -> str:
        """渲染X轴标签"""
        if not labels:
            return ""
        n = len(labels)
        chart_width = width - 2 * padding
        step = chart_width / (n - 1) if n > 1 else 0

        # 只显示部分标签避免拥挤
        step_labels = max(1, n // 6)
        ticks = []
        for i in range(0, n, step_labels):
            x = padding + i * step
            ticks.append(f'<text x="{x:.1f}" y="{height - 10}" text-anchor="middle" class="axis-label">{labels[i]}</text>')
        return "".join(ticks)

    def _render_y_axis(self, min_val: float, max_val: float, height: int, padding: int) -> str:
        """渲染Y轴标签"""
        chart_height = height - 2 * padding
        ticks = []
        n_ticks = 5
        for i in range(n_ticks + 1):
            v = min_val + i * (max_val - min_val) / n_ticks
            y = height - padding - i * chart_height / n_ticks
            ticks.append(f'<text x="{padding - 5}" y="{y:.1f}" text-anchor="end" class="axis-label">{v:.1f}</text>')
        return "".join(ticks)

    def render_alert_list(self, alerts: List[Alert]) -> str:
        """
        渲染预警工单列表

        Args:
            alerts: 预警列表

        Returns:
            HTML格式的预警列表
        """
        if not alerts:
            return "<p class='no-data'>无预警记录</p>"

        rows = []
        for alert in alerts:
            color = self.LEVEL_COLORS.get(alert.level, "#9ca3af")
            level_label = self.LEVEL_LABELS.get(alert.level, "未知")
            triggered = "、".join(self._get_source_names(alert.triggered_sources)) or "无"
            remediation = alert.remediation or "持续监测"

            rows.append(f"""
            <tr class="alert-row" style="border-left: 4px solid {color};">
                <td class="alert-level" style="color: {color}; font-weight: bold;">
                    {level_label}
                </td>
                <td class="alert-dept">{alert.dept_name}</td>
                <td class="alert-date">{alert.alert_date}</td>
                <td class="alert-sources">{triggered}</td>
                <td class="alert-score">{alert.fusion_score:.2f}</td>
                <td class="alert-remediation">{remediation}</td>
            </tr>
            """)

        html = f"""
        <table class="alert-list">
            <thead>
                <tr>
                    <th>预警级别</th>
                    <th>科室</th>
                    <th>日期</th>
                    <th>触发源</th>
                    <th>融合评分</th>
                    <th>建议整改措施</th>
                </tr>
            </thead>
            <tbody>
                {"".join(rows)}
            </tbody>
        </table>
        """
        return html

    def _get_source_names(self, sources: List[str]) -> List[str]:
        """获取数据源中文名称"""
        source_names = {
            "env": "环境监测",
            "infection": "感染病例",
            "aud": "抗菌药物使用强度",
        }
        return [source_names.get(s, s) for s in sources]

    def get_report_summary(
        self,
        fusion_signals: List[FusionSignals],
        alerts: List[Alert],
    ) -> Dict:
        """
        获取报告汇总信息

        Args:
            fusion_signals: 融合信号列表
            alerts: 预警列表

        Returns:
            汇总信息字典
        """
        summary = self.alerter.get_alert_summary(alerts)

        # 按科室统计
        dept_stats: Dict[str, Dict] = {}
        for sig in fusion_signals:
            if sig.dept_name not in dept_stats:
                dept_stats[sig.dept_name] = {
                    "total":0,
                    "red": 0,
                    "orange": 0,
                    "yellow": 0,
                    "green": 0,
                }
            dept_stats[sig.dept_name]["total"] += 1
            dept_stats[sig.dept_name][sig.alert_level.value] += 1

        summary["dept_stats"] = dept_stats
        summary["total_signals"] = len(fusion_signals)
        summary["total_alerts"] = len(alerts)

        return summary