#!/usr/bin/env python3
"""
InfectionFusion-Sentry CLI 入口脚本
院感多源数据融合先行指标预警系统
"""
import subprocess
import sys
from pathlib import Path

# 获取项目根目录
project_root = Path(__file__).parent

# 运行 src.cli 作为模块（正确处理相对导入）
# 传递命令行参数
result = subprocess.run(
    [sys.executable, "-m", "src.cli"] + sys.argv[1:],
    cwd=str(project_root),
)
sys.exit(result.returncode)