"""
日志模块 - 院感多源数据融合先行指标预警系统
提供统一的日志配置和输出
"""
import logging
import sys
from pathlib import Path
from typing import Optional


# 默认 logger 实例
_default_logger: Optional[logging.Logger] = None


class LogLevel:
    """日志级别常量"""
    DEBUG = logging.DEBUG
    INFO = logging.INFO
    WARNING = logging.WARNING
    ERROR = logging.ERROR
    CRITICAL = logging.CRITICAL


def setup_logging(
    level: int = logging.INFO,
    log_file: Optional[str] = None,
    log_dir: Optional[str] = None,
    name: str = "infection_fusion_sentry"
) -> logging.Logger:
    """
    配置日志系统

    Args:
        level: 日志级别（默认 INFO）
        log_file: 日志文件名（可选，如指定则同时输出到文件）
        log_dir: 日志目录（可选，与 log_file 配合使用）
        name: logger 名称

    Returns:
        配置好的 logger 实例
    """
    global _default_logger

    logger = logging.getLogger(name)
    logger.setLevel(level)

    # 清除已有的 handler，避免重复
    if logger.handlers:
        logger.handlers.clear()

    # 日志格式
    formatter = logging.Formatter(
        fmt="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    # 控制台 handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(level)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    # 文件 handler（可选）
    if log_file:
        if log_dir:
            log_path = Path(log_dir)
            log_path.mkdir(parents=True, exist_ok=True)
            file_path = log_path / log_file
        else:
            file_path = Path(log_file)

        file_handler = logging.FileHandler(file_path, encoding="utf-8")
        file_handler.setLevel(level)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    _default_logger = logger
    return logger


def get_logger(name: Optional[str] = None) -> logging.Logger:
    """
    获取 logger 实例

    Args:
        name: 子模块名称，如 "spc_engine"（可选）

    Returns:
        logger 实例
    """
    if name:
        full_name = f"infection_fusion_sentry.{name}"
    else:
        full_name = "infection_fusion_sentry"

    logger = logging.getLogger(full_name)

    # 如果还未配置过，设置默认配置
    if not logger.handlers and _default_logger is None:
        setup_logging()

    return logger


def set_log_level(level: int) -> None:
    """
    动态设置日志级别

    Args:
        level: 新的日志级别
    """
    global _default_logger

    if _default_logger:
        _default_logger.setLevel(level)
        for handler in _default_logger.handlers:
            handler.setLevel(level)
    else:
        # 还未初始化，先设置默认的
        setup_logging(level=level)


def parse_log_level(level_str: str) -> int:
    """
    将字符串日志级别转换为对应的整数值

    Args:
        level_str: 日志级别字符串（debug, info, warning, error, critical）

    Returns:
        对应的日志级别整数值
    """
    level_map = {
        "debug": logging.DEBUG,
        "info": logging.INFO,
        "warning": logging.WARNING,
        "warn": logging.WARNING,
        "error": logging.ERROR,
        "critical": logging.CRITICAL,
        "fatal": logging.CRITICAL,
    }
    return level_map.get(level_str.lower(), logging.INFO)