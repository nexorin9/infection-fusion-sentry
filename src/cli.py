"""
CLI接口 - 院感多源数据融合先行指标预警系统
支持 analyze、report、workorder、dept 四个子命令
"""
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional, List, Dict, Tuple

import click
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich import print as rprint

from .models import AlertLevel, FusionSignals, EnvMonitoringRecord, InfectionCaseRecord, AUDRecord
from .spc_engine import SPCEngine, EWMAConfig
from .fusion_engine import FusionEngine, FusionConfig
from .rules_engine import RulesEngine
from .alerter import Alerter, Alert
from .reporter import Reporter
from .adapters import EnvAdapter, InfectionAdapter, AUDAdapter
from .validators import DataValidator
from .logger import setup_logging, get_logger, parse_log_level, logging


console = Console()

# 全局日志级别（通过 --verbose/--quiet 设置）
_log_level = logging.INFO


def _set_log_level(verbose: bool, quiet: bool):
    """根据 verbose/quiet 设置全局日志级别"""
    global _log_level
    if verbose:
        _log_level = logging.DEBUG
    elif quiet:
        _log_level = logging.WARNING
    else:
        _log_level = logging.INFO
    setup_logging(level=_log_level)
    get_logger("cli").debug(f"日志级别设置为: {logging.getLevelName(_log_level)}")


def load_all_data(input_dir: str) -> Tuple[
    List[EnvMonitoringRecord],
    List[InfectionCaseRecord],
    List[AUDRecord],
    List[str]
]:
    """
    加载三个数据源的数据

    Returns:
        (env_records, infection_records, aud_records, dept_names)
    """
    input_path = Path(input_dir)

    # 加载环境监测数据
    env_adapter = EnvAdapter()
    env_file = input_path / "sample_env_monitoring.csv"
    if env_file.exists():
        env_adapter.load_from_csv(str(env_file))
    else:
        console.print(f"[yellow]警告: 环境监测数据文件不存在: {env_file}[/yellow]")
        env_adapter.records = []

    # 加载感染病例数据
    infection_adapter = InfectionAdapter()
    infection_file = input_path / "sample_infection_cases.csv"
    if infection_file.exists():
        infection_adapter.load_from_csv(str(infection_file))
    else:
        console.print(f"[yellow]警告: 感染病例数据文件不存在: {infection_file}[/yellow]")
        infection_adapter.records = []

    # 加载AUD数据
    aud_adapter = AUDAdapter()
    aud_file = input_path / "sample_aud.csv"
    if aud_file.exists():
        aud_adapter.load_from_csv(str(aud_file))
    else:
        console.print(f"[yellow]警告: AUD数据文件不存在: {aud_file}[/yellow]")
        aud_adapter.records = []

    # 获取所有科室名称
    all_depts = set()
    all_depts.update(r.dept_name for r in env_adapter.records)
    all_depts.update(r.dept_name for r in infection_adapter.records)
    all_depts.update(r.dept_name for r in aud_adapter.records)

    return (
        env_adapter.records,
        infection_adapter.records,
        aud_adapter.records,
        sorted(all_depts)
    )


def analyze_data(
    env_records: List[EnvMonitoringRecord],
    infection_records: List[InfectionCaseRecord],
    aud_records: List[AUDRecord],
    dept_names: List[str],
    spc_config: Optional[EWMAConfig] = None,
    fusion_config: Optional[FusionConfig] = None,
    has_env: bool = True,
    has_infection: bool = True,
    has_aud: bool = True,
) -> Tuple[List[FusionSignals], List, RulesEngine]:
    """
    执行完整的分析流程：SPC分析 → 融合 → 规则引擎

    Returns:
        (fusion_signals, rule_violations, rules_engine)
    """
    spc_config = spc_config or EWMAConfig()
    fusion_config = fusion_config or FusionConfig()

    spc_engine = SPCEngine()
    fusion_engine = FusionEngine(fusion_config)
    fusion_engine.set_available_sources(has_env, has_infection, has_aud)
    rules_engine = RulesEngine()

    # 确定分析日期范围
    all_dates: set = set()
    for r in env_records:
        all_dates.add(r.record_date)
    for r in infection_records:
        all_dates.add(r.record_date)
    for r in aud_records:
        all_dates.add(r.record_date)

    if not all_dates:
        console.print("[yellow]警告: 所有数据源均为空，无法进行分析[/yellow]")
        return [], [], rules_engine

    min_date = min(all_dates)
    max_date = max(all_dates)

    fusion_signals: List[FusionSignals] = []
    all_rule_violations: List = []

    for dept_name in dept_names:
        #遍历每一天
        current_date = min_date
        while current_date <= max_date:
            # 获取该科室当日的各数据源EWMA信号
            env_ewma = _get_env_ewma(spc_engine, env_records, dept_name, current_date)
            infection_ewma = _get_infection_ewma(spc_engine, infection_records, dept_name, current_date)
            aud_ewma = _get_aud_ewma(spc_engine, aud_records, dept_name, current_date)

            # 计算数据距今天数（用于衰减）
            days_since_env = (current_date - min_date).days
            days_since_infection = days_since_env
            days_since_aud = days_since_env

            # 生成融合信号
            sig = fusion_engine.get_fusion_signals(
                dept_name=dept_name,
                signal_date=current_date,
                env_ewma=env_ewma,
                infection_ewma=infection_ewma,
                aud_ewma=aud_ewma,
                days_since_env=days_since_env,
                days_since_infection=days_since_infection,
                days_since_aud=days_since_aud,
            )
            fusion_signals.append(sig)

            # 规则评估
            violations = rules_engine.get_rule_violations(
                env_records, infection_records, aud_records, dept_name, current_date
            )
            all_rule_violations.extend(violations)

            current_date += timedelta(days=1)

    return fusion_signals, all_rule_violations, rules_engine


def _get_env_ewma(
    spc_engine: SPCEngine,
    records: List[EnvMonitoringRecord],
    dept_name: str,
    current_date: date
) -> float:
    """计算环境监测EWMA信号"""
    dept_records = [
        r for r in records
        if r.dept_name == dept_name and r.record_date <= current_date
    ]
    if not dept_records:
        return 0.0

    dates = [r.record_date for r in dept_records]
    values = []
    for r in dept_records:
        # 阳性 = 1.0，阴性 = 0.0
        if r.culture_result in ["阳性", "阳性(+)", "+", "positive", "POSITIVE"]:
            values.append(1.0)
        else:
            values.append(0.0)

    if not dates:
        return 0.0

    result = spc_engine.analyze_series(dept_name, "env_culture", dates, values)
    last_ewma = result.ewma_values[-1] if result.ewma_values else 0.0

    # 归一化到 0-4
    return max(0.0, min(4.0, last_ewma * 4))


def _get_infection_ewma(
    spc_engine: SPCEngine,
    records: List[InfectionCaseRecord],
    dept_name: str,
    current_date: date
) -> float:
    """计算感染病例EWMA信号"""
    # 按日期聚合
    date_counts: Dict[date, int] = {}
    for r in records:
        if r.dept_name == dept_name and r.record_date <= current_date:
            date_counts[r.record_date] = date_counts.get(r.record_date, 0) + 1

    if not date_counts:
        return 0.0

    dates = sorted(date_counts.keys())
    values = [date_counts[d] for d in dates]

    result = spc_engine.analyze_series(dept_name, "infection_count", dates, values)
    last_ewma = result.ewma_values[-1] if result.ewma_values else 0.0

    # 归一化到 0-4（假设每天超过5例为异常）
    return max(0.0, min(4.0, last_ewma / 5 * 4))


def _get_aud_ewma(
    spc_engine: SPCEngine,
    records: List[AUDRecord],
    dept_name: str,
    current_date: date
) -> float:
    """计算AUD EWMA信号"""
    dept_records = [
        r for r in records
        if r.dept_name == dept_name and r.record_date <= current_date
    ]
    if not dept_records:
        return 0.0

    dates = [r.record_date for r in dept_records]
    values = [r.aud_value for r in dept_records]

    result = spc_engine.analyze_series(dept_name, "aud_value", dates, values)
    last_ewma = result.ewma_values[-1] if result.ewma_values else 0.0

    # 归一化到 0-4（假设AUD超过100为异常）
    return max(0.0, min(4.0, last_ewma / 100 * 4))


@click.group()
@click.version_option(version="1.0.0")
@click.option("--verbose", "-v", is_flag=True, help="输出详细日志（DEBUG级别）")
@click.option("--quiet", "-q", is_flag=True, help="仅输出警告和错误日志")
@click.pass_context
def main(ctx, verbose, quiet):
    """InfectionFusion-Sentry - 院感多源数据融合先行指标预警系统"""
    # 设置日志级别
    _set_log_level(verbose, quiet)
    # 传递日志级别到子命令上下文
    ctx.ensure_object(dict)
    ctx.obj["log_level"] = _log_level


@main.command()
@click.option("--input-dir", "-i", default="data", help="输入数据目录路径")
@click.option("--output-dir", "-o", default="output/analyze_out", help="输出目录路径")
@click.option("--threshold", "-t", type=float, help="预警阈值（融合评分）")
@click.option("--min-level", "-l",
              type=click.Choice(["green", "yellow", "orange", "red"], case_sensitive=False),
              default="yellow", help="最低预警级别")
@click.pass_context
def analyze(ctx, input_dir: str, output_dir: str, threshold: Optional[float], min_level: str):
    """
    分析三源数据，输出预警结果

    示例:
        python entrypoint.py analyze -i data/ -o output/
    """
    logger = get_logger("cli.analyze")
    logger.info("开始分析任务")
    console.print(Panel.fit("[bold cyan]InfectionFusion-Sentry 分析引擎[/bold cyan]"))

    # 加载数据
    console.print("[cyan]加载数据...[/cyan]")
    logger.debug(f"从目录加载数据: {input_dir}")
    env_records, infection_records, aud_records, dept_names = load_all_data(input_dir)
    logger.info(f"数据加载完成: 环境监测 {len(env_records)} 条, 感染病例 {len(infection_records)} 条, AUD {len(aud_records)} 条, 科室数 {len(dept_names)}")

    if not dept_names:
        console.print("[red]错误: 未找到任何科室数据[/red]")
        logger.error("未找到任何科室数据，任务终止")
        sys.exit(1)

    console.print(f"已加载: 环境监测 {len(env_records)} 条, 感染病例 {len(infection_records)} 条, AUD {len(aud_records)} 条")
    console.print(f"涉及科室: {', '.join(dept_names)}")

    # 数据质量验证
    console.print("[cyan]执行数据质量检查...[/cyan]")
    logger.debug("执行数据质量验证")
    validator = DataValidator()
    env_report, infection_report, aud_report = validator.validate_all(
        env_records, infection_records, aud_records
    )

    # 输出数据质量报告
    if not env_report.is_acceptable() or not infection_report.is_acceptable() or not aud_report.is_acceptable():
        console.print("[yellow]数据质量存在问题:[/yellow]")
        logger.warning("数据质量检查未通过，存在问题")
        if not env_report.is_acceptable():
            console.print(validator.format_report(env_report))
            logger.warning(f"环境监测数据质量问题: {env_report.issue_count} 个")
        if not infection_report.is_acceptable():
            console.print(validator.format_report(infection_report))
            logger.warning(f"感染病例数据质量问题: {infection_report.issue_count} 个")
        if not aud_report.is_acceptable():
            console.print(validator.format_report(aud_report))
            logger.warning(f"AUD数据质量问题: {aud_report.issue_count} 个")
        console.print("[yellow]继续分析，但结果可能受影响[/yellow]")
    else:
        console.print(f"[green]数据质量检查通过[/green]")
        logger.info("数据质量检查通过")
        console.print(f"  环境监测: {env_report.total_records} 条, 日期跨度 {env_report.date_gap_days} 天, 科室 {env_report.dept_count} 个")
        console.print(f"  感染病例: {infection_report.total_records} 条, 日期跨度 {infection_report.date_gap_days} 天, 科室 {infection_report.dept_count} 个")
        console.print(f"  AUD数据: {aud_report.total_records} 条, 日期跨度 {aud_report.date_gap_days} 天, 科室 {aud_report.dept_count} 个")

    # 检查降级模式
    has_env = len(env_records) > 0
    has_infection = len(infection_records) > 0
    has_aud = len(aud_records) > 0

    if not has_env or not has_infection or not has_aud:
        missing = []
        if not has_env:
            missing.append("环境监测")
        if not has_infection:
            missing.append("感染病例")
        if not has_aud:
            missing.append("AUD")
        console.print(f"[yellow]警告: 系统以降级模式运行（缺少: {', '.join(missing)}）[/yellow]")
        logger.warning(f"系统以降级模式运行，缺少数据源: {', '.join(missing)}")
        console.print("[yellow]注: 缺失数据源的权重将被重新分配给可用数据源[/yellow]")
    else:
        logger.info("所有数据源可用")

    # 分析
    console.print("[cyan]执行SPC+融合分析...[/cyan]")
    logger.debug("开始SPC+融合分析")
    fusion_signals, rule_violations, rules_engine = analyze_data(
        env_records, infection_records, aud_records, dept_names,
        has_env=has_env, has_infection=has_infection, has_aud=has_aud
    )

    # 生成预警
    alerter = Alerter(rules_engine)
    alerts = alerter.generate_alerts(fusion_signals, rule_violations)
    logger.info(f"生成了 {len(alerts)} 条预警")

    # 按最低级别过滤
    level_map = {"green": AlertLevel.GREEN, "yellow": AlertLevel.YELLOW,
                 "orange": AlertLevel.ORANGE, "red": AlertLevel.RED}
    min_level_enum = level_map.get(min_level.lower(), AlertLevel.YELLOW)
    alerts = alerter.filter_alerts_by_level(alerts, min_level_enum)
    logger.debug(f"按最低级别 {min_level} 过滤后剩余 {len(alerts)} 条预警")

    # 按阈值过滤
    if threshold is not None:
        alerts = [a for a in alerts if a.fusion_score >= threshold]
        logger.debug(f"按阈值 {threshold} 过滤后剩余 {len(alerts)} 条预警")

    # 输出预警摘要
    summary = alerter.get_alert_summary(alerts)
    console.print(f"\n[bold]预警汇总:[/bold] {summary['total']} 条")
    console.print(f" 红色预警: {summary['by_level']['red']} 条")
    console.print(f"  橙色预警: {summary['by_level']['orange']} 条")
    console.print(f"  黄色预警: {summary['by_level']['yellow']} 条")

    # 输出预警列表
    if alerts:
        console.print("\n[bold]预警详情:[/bold]")
        for alert in alerts[:20]:  # 最多显示20条
            console.print(alerter.format_alert_text(alert))
            console.print()
    else:
        console.print("[green]未发现预警[/green]")

    # 保存结果
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    # 保存融合信号
    import json
    signals_data = [
        {
            "dept_name": s.dept_name,
            "signal_date": s.signal_date.isoformat(),
            "env_signal": s.env_signal,
            "infection_signal": s.infection_signal,
            "aud_signal": s.aud_signal,
            "fusion_score": s.fusion_score,
            "alert_level": s.alert_level.value,
            "triggered_sources": s.triggered_sources,
            "lead_time_days": s.lead_time_days,
            "alert_reason": s.alert_reason,
        }
        for s in fusion_signals
    ]
    signals_file = output_path / "fusion_signals.json"
    signals_file.write_text(json.dumps(signals_data, ensure_ascii=False, indent=2), encoding="utf-8")
    console.print(f"[cyan]融合信号已保存: {signals_file}[/cyan]")
    logger.info(f"融合信号已保存到: {signals_file}")

    # 保存预警
    alerts_data = [
        {
            "level": a.level.value,
            "dept_name": a.dept_name,
            "alert_date": a.alert_date.isoformat(),
            "triggered_sources": a.triggered_sources,
            "fusion_score": a.fusion_score,
            "description": a.description,
            "remediation": a.remediation,
            "lead_time_days": a.lead_time_days,
        }
        for a in alerts
    ]
    alerts_file = output_path / "alerts.json"
    alerts_file.write_text(json.dumps(alerts_data, ensure_ascii=False, indent=2), encoding="utf-8")
    console.print(f"[cyan]预警已保存: {alerts_file}[/cyan]")
    logger.info(f"预警已保存到: {alerts_file}, 共 {len(alerts)} 条")
    logger.info("分析任务完成")


@main.command()
@click.option("--input-dir", "-i", default="data", help="输入数据目录路径")
@click.option("--output-dir", "-o", default="output/report.html", help="输出HTML文件路径")
@click.pass_context
def report(ctx, input_dir: str, output_dir: str):
    """
    生成HTML可视化报告

    示例:
        python entrypoint.py report -i data/ -o output/report.html
    """
    logger = get_logger("cli.report")
    logger.info("开始生成HTML报告")
    console.print(Panel.fit("[bold cyan]InfectionFusion-Sentry 报告生成器[/bold cyan]"))

    # 加载数据
    console.print("[cyan]加载数据...[/cyan]")
    logger.debug(f"从目录加载数据: {input_dir}")
    env_records, infection_records, aud_records, dept_names = load_all_data(input_dir)
    logger.info(f"数据加载完成: 环境监测 {len(env_records)} 条, 感染病例 {len(infection_records)} 条, AUD {len(aud_records)} 条")

    if not dept_names:
        console.print("[red]错误: 未找到任何科室数据[/red]")
        logger.error("未找到任何科室数据，任务终止")
        sys.exit(1)

    # 检查降级模式
    has_env = len(env_records) > 0
    has_infection = len(infection_records) > 0
    has_aud = len(aud_records) > 0
    if not has_env or not has_infection or not has_aud:
        missing = []
        if not has_env:
            missing.append("环境监测")
        if not has_infection:
            missing.append("感染病例")
        if not has_aud:
            missing.append("AUD")
        console.print(f"[yellow]警告: 系统以降级模式运行（缺少: {', '.join(missing)}）[/yellow]")
        logger.warning(f"系统以降级模式运行，缺少数据源: {', '.join(missing)}")

    # 分析
    console.print("[cyan]执行分析...[/cyan]")
    logger.debug("开始SPC+融合分析")
    fusion_signals, rule_violations, rules_engine = analyze_data(
        env_records, infection_records, aud_records, dept_names,
        has_env=has_env, has_infection=has_infection, has_aud=has_aud
    )

    # 生成预警
    alerter = Alerter(rules_engine)
    alerts = alerter.generate_alerts(fusion_signals, rule_violations)
    logger.info(f"生成了 {len(alerts)} 条预警")

    # 生成报告
    console.print("[cyan]生成HTML报告...[/cyan]")
    logger.debug("生成HTML报告")
    reporter = Reporter()
    output_path = Path(output_dir)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    report_path = reporter.generate_html_report(
        fusion_signals=fusion_signals,
        alerts=alerts,
        output_path=output_dir,
    )

    console.print(f"[green]报告已生成: {report_path}[/green]")
    logger.info(f"HTML报告已生成: {report_path}")


@main.command()
@click.option("--input-dir", "-i", default="data", help="输入数据目录路径")
@click.option("--output-dir", "-o", default="output/workorders.csv", help="输出CSV文件路径")
@click.option("--min-level", "-l",
              type=click.Choice(["green", "yellow", "orange", "red"], case_sensitive=False),
              default="yellow", help="最低预警级别")
@click.pass_context
def workorder(ctx, input_dir: str, output_dir: str, min_level: str):
    """
    导出整改工单到CSV

    示例:
        python entrypoint.py workorder -i data/ -o output/workorders.csv
    """
    logger = get_logger("cli.workorder")
    logger.info("开始导出整改工单")
    console.print(Panel.fit("[bold cyan]InfectionFusion-Sentry 整改工单导出[/bold cyan]"))

    # 加载数据
    console.print("[cyan]加载数据...[/cyan]")
    logger.debug(f"从目录加载数据: {input_dir}")
    env_records, infection_records, aud_records, dept_names = load_all_data(input_dir)
    logger.info(f"数据加载完成: 环境监测 {len(env_records)} 条, 感染病例 {len(infection_records)} 条, AUD {len(aud_records)} 条")

    if not dept_names:
        console.print("[red]错误: 未找到任何科室数据[/red]")
        logger.error("未找到任何科室数据，任务终止")
        sys.exit(1)

    # 检查降级模式
    has_env = len(env_records) > 0
    has_infection = len(infection_records) > 0
    has_aud = len(aud_records) > 0
    if not has_env or not has_infection or not has_aud:
        missing = []
        if not has_env:
            missing.append("环境监测")
        if not has_infection:
            missing.append("感染病例")
        if not has_aud:
            missing.append("AUD")
        console.print(f"[yellow]警告: 系统以降级模式运行（缺少: {', '.join(missing)}）[/yellow]")
        logger.warning(f"系统以降级模式运行，缺少数据源: {', '.join(missing)}")

    # 分析
    console.print("[cyan]执行分析...[/cyan]")
    logger.debug("开始SPC+融合分析")
    fusion_signals, rule_violations, rules_engine = analyze_data(
        env_records, infection_records, aud_records, dept_names,
        has_env=has_env, has_infection=has_infection, has_aud=has_aud
    )

    # 生成预警
    alerter = Alerter(rules_engine)
    alerts = alerter.generate_alerts(fusion_signals, rule_violations)
    logger.info(f"生成了 {len(alerts)} 条预警")

    # 按最低级别过滤
    level_map = {"green": AlertLevel.GREEN, "yellow": AlertLevel.YELLOW,
                 "orange": AlertLevel.ORANGE, "red": AlertLevel.RED}
    min_level_enum = level_map.get(min_level.lower(), AlertLevel.YELLOW)
    alerts = alerter.filter_alerts_by_level(alerts, min_level_enum)
    logger.debug(f"按最低级别 {min_level} 过滤后剩余 {len(alerts)} 条预警")

    # 导出工单
    import csv
    output_path = Path(output_dir)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        # 写入表头
        writer.writerow([
            "工单编号", "预警级别", "科室", "预警日期", "融合评分",
            "触发源", "预警描述", "建议整改措施", "预警提前天数", "规则违背详情", "生成时间"
        ])
        # 写入数据
        for alert in alerts:
            workorder = alerter.format_workorder(alert)
            writer.writerow([
                workorder["工单编号"],
                workorder["预警级别"],
                workorder["科室"],
                workorder["预警日期"],
                workorder["融合评分"],
                workorder["触发源"],
                workorder["预警描述"],
                workorder["建议整改措施"],
                workorder["预警提前天数"],
                workorder["规则违背详情"],
                workorder["生成时间"],
            ])

    console.print(f"[green]工单已导出: {output_path}[/green]")
    console.print(f"共导出 {len(alerts)} 条工单")
    logger.info(f"工单已导出: {output_path}, 共 {len(alerts)} 条")


@main.command()
@click.option("--input-dir", "-i", default="data", help="输入数据目录路径")
@click.option("--dept", "-d", required=True, help="科室名称")
@click.option("--days", "-n", type=int, default=7, help="查看最近N天趋势")
@click.pass_context
def dept(ctx, input_dir: str, dept: str, days: int):
    """
    按科室查询预警状态和历史趋势

    示例:
        python entrypoint.py dept -i data/ -d 呼吸内科 -n 7
    """
    logger = get_logger("cli.dept")
    logger.info(f"查询科室预警状态: {dept}, 近 {days} 天")
    console.print(Panel.fit(f"[bold cyan]科室预警查询: {dept}[/bold cyan]"))

    # 加载数据
    console.print("[cyan]加载数据...[/cyan]")
    logger.debug(f"从目录加载数据: {input_dir}")
    env_records, infection_records, aud_records, dept_names = load_all_data(input_dir)

    if dept not in dept_names:
        console.print(f"[red]错误: 科室 '{dept}' 不存在[/red]")
        console.print(f"可用科室: {', '.join(dept_names)}")
        logger.error(f"科室 '{dept}' 不存在")
        sys.exit(1)

    # 筛选本科室数据
    dept_env = [r for r in env_records if r.dept_name == dept]
    dept_infection = [r for r in infection_records if r.dept_name == dept]
    dept_aud = [r for r in aud_records if r.dept_name == dept]

    console.print(f"环境监测: {len(dept_env)} 条")
    console.print(f"感染病例: {len(dept_infection)} 条")
    console.print(f"AUD数据: {len(dept_aud)} 条")

    # 检查降级模式
    has_env = len(dept_env) > 0
    has_infection = len(dept_infection) > 0
    has_aud = len(dept_aud) > 0
    if not has_env or not has_infection or not has_aud:
        missing = []
        if not has_env:
            missing.append("环境监测")
        if not has_infection:
            missing.append("感染病例")
        if not has_aud:
            missing.append("AUD")
        console.print(f"[yellow]警告: 系统以降级模式运行（缺少: {', '.join(missing)}）[/yellow]")
        logger.warning(f"系统以降级模式运行，缺少数据源: {', '.join(missing)}")

    # 分析
    console.print("[cyan]执行分析...[/cyan]")
    logger.debug(f"开始分析科室 {dept} 的数据")
    fusion_signals, rule_violations, rules_engine = analyze_data(
        dept_env, dept_infection, dept_aud, [dept],
        has_env=has_env, has_infection=has_infection, has_aud=has_aud
    )

    # 显示趋势
    if fusion_signals:
        # 按日期排序
        sorted_signals = sorted(fusion_signals, key=lambda x: x.signal_date)

        # 显示最近N天
        recent = sorted_signals[-days:] if len(sorted_signals) > days else sorted_signals

        table = Table(title=f"{dept} 近{days}天预警趋势")
        table.add_column("日期", style="cyan")
        table.add_column("预警级别", style="bold")
        table.add_column("融合评分", justify="right")
        table.add_column("环境信号", justify="right")
        table.add_column("感染信号", justify="right")
        table.add_column("AUD信号", justify="right")

        level_colors = {
            AlertLevel.GREEN: "[green]绿色[/green]",
            AlertLevel.YELLOW: "[yellow]黄色[/yellow]",
            AlertLevel.ORANGE: "[orange]橙色[/orange]",
            AlertLevel.RED: "[red]红色[/red]",
        }

        for sig in recent:
            level_display = level_colors.get(sig.alert_level, str(sig.alert_level))
            table.add_row(
                sig.signal_date.strftime("%Y-%m-%d"),
                level_display,
                f"{sig.fusion_score:.2f}",
                f"{sig.env_signal:.2f}",
                f"{sig.infection_signal:.2f}",
                f"{sig.aud_signal:.2f}",
            )

        console.print(table)

        # 显示当前预警状态
        current = sorted_signals[-1]
        console.print(f"\n[bold]当前状态:[/bold]")
        console.print(f"  预警级别: {level_colors.get(current.alert_level)}")
        console.print(f"  融合评分: {current.fusion_score:.2f}")
        console.print(f"  触发源: {', '.join(current.triggered_sources) if current.triggered_sources else '无'}")

        if current.lead_time_days:
            console.print(f"  预警提前量: 约{current.lead_time_days}天")
    else:
        console.print("[yellow]无数据[/yellow]")


if __name__ == "__main__":
    main()