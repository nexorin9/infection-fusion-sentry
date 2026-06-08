# InfectionFusion-Sentry

院感多源数据融合先行指标预警系统

## 项目简介

本系统将环境监测报告（消毒效果培养）、住院患者感染数据、抗菌药物使用强度（AUD）三个数据源融合，用加权时序异常检测在临床感染报告之前发出爆发预警信号，生成科室整改工单。

### 背景与痛点

医院感染（院感）控制是医疗质量安全的核心环节。传统院感监测往往依赖临床感染报告上报后才能发现爆发趋势，存在**滞后性**。本系统通过融合环境监测、培养结果、抗菌药物使用强度三个先行指标，用统计过程控制（SPC）方法在临床感染报告之前发出预警，为感控人员争取宝贵的响应时间。

### 核心价值

- **提前预警**：在临床感染报告之前 1-3 天发现爆发信号
- **三源交叉验证**：避免单一数据源的误报和漏报
- **自动化工单**：生成可直接执行的科室整改建议
- **透明可溯**：所有预警信号可追溯到具体数据源和规则

## 核心功能

- **三源数据适配层**：支持环境监测、感染病例、AUD 数据的 CSV/Excel 导入，自动进行数据质量校验
- **SPC 引擎**：EWMA 控制图监控各指标时间序列，自动标记超出控制限的异常点
- **融合评分引擎**：加权融合三源 EWMA 异常信号，综合计算科室预警级别
- **规则引擎**：基于领域知识的硬规则判断（如环境培养阳性立即触发预警）
- **预警推送**：分级预警工单生成（GREEN/YELLOW/ORANGE/RED 四级）
- **CLI 彩色报告**：命令行实时预警输出，支持 verbose/quiet 模式
- **HTML 可视化看板**：科室预警状态矩阵、EWMA 趋势图、预警工单列表
- **降级运行**：当某个数据源缺失时自动切换到降级模式，保持预警能力

## 技术栈

- Python 3.10+
- Click（CLI）
- Rich（彩色输出）
- PyYAML（配置）
- Jinja2（模板）
- Pandas（数据处理）
- pytest（单元测试）

## 安装

```bash
pip install -r requirements.txt
```

## 使用方法

### 1. 分析数据

```bash
python entrypoint.py analyze --input-dir data/ --output-dir output/
```

**参数说明**：
- `--input-dir`：输入数据目录，包含 `env_monitoring.csv`、`infection_cases.csv`、`aud.csv` 三个文件
- `--output-dir`：输出目录，生成 `alerts.json`（预警列表）和 `fusion_signals.json`（融合信号）

**输出示例**：
```
[INFO] 加载环境监测数据: 450 条记录 (15 科室)
[INFO] 加载感染病例数据: 713 条记录 (15 科室)
[INFO] 加载 AUD 数据: 450 条记录 (15 科室)
[WARNING] 系统以降级模式运行（缺少: AUD）
[INFO] 生成 285 条预警（黄色 285，橙色 0，红色 0）
```

### 2. 生成 HTML 报告

```bash
python entrypoint.py report --input-dir data/ --output-dir output/report.html
```

**参数说明**：
- `--input-dir`：输入数据目录
- `--output-dir`：输出 HTML 文件路径

**报告包含内容**：
- 科室预警状态矩阵（15科室 × 30天，色块编码）
- 各科室 EWMA 控制图（SVG 内联）
- 预警工单列表（含整改建议）

### 3. 导出整改工单

```bash
python entrypoint.py workorder --input-dir data/ --output-dir output/workorders.csv
```

**参数说明**：
- `--input-dir`：输入数据目录
- `--output-dir`：输出 CSV 文件路径

**CSV 字段说明**：
| 字段 | 说明 |
|------|------|
| 工单编号 | 唯一标识，格式 `ALERT-{日期}-{科室编号}` |
| 预警级别 | GREEN/YELLOW/ORANGE/RED |
| 科室 | 科室名称 |
| 预警日期 | 预警触发日期 |
| 融合评分 | 0-4 的综合评分 |
| 触发源 | 触发预警的数据源（env/infection/aud） |
| 预警描述 | 预警原因说明 |
| 建议整改措施 | 针对该预警的整改建议 |
| 预警提前天数 | 相对临床感染报告的提前量 |

### 4. 按科室查询

```bash
python entrypoint.py dept --dept ICU --days 7
```

**参数说明**：
- `--dept`：科室名称（支持模糊匹配）
- `--days`：查看最近 N 天趋势（默认 7）

**输出示例**：
```
科室: ICU
当前预警级别: YELLOW
融合评分: 2.3

近 7 天 EWMA 趋势:
  06-03: ████░░░░░░ 1.2 [正常]
  06-04: ████████░░ 2.1 [关注]
  06-05: ██████████ 3.2 [警告] ← AUD 突增
  06-06: █████████░ 2.8 [警告]
  06-07: ██████████ 3.1 [警告]
```

### 全局参数

- `-v, --verbose`：输出详细调试信息
- `-q, --quiet`：只输出警告和错误信息
- `-h, --help`：显示帮助信息

## 目录结构

```
infection-fusion-sentry/
├── entrypoint.py          # CLI 入口
├── requirements.txt       # Python 依赖
├── config.yaml           # 配置文件
├── pytest.ini            # pytest 配置
├── src/                  # 源代码
│   ├── __init__.py       # 模块导出
│   ├── models.py         # 数据模型
│   ├── spc_engine.py     # SPC（统计过程控制）引擎
│   ├── fusion_engine.py  # 融合评分引擎
│   ├── rules_engine.py   # 规则引擎
│   ├── alerter.py        # 预警推送模块
│   ├── reporter.py       # HTML 报告生成器
│   ├── cli.py            # CLI 接口
│   ├── simulator.py      # 模拟数据生成器
│   ├── validators.py     # 数据验证层
│   ├── logger.py         # 日志记录模块
│   └── adapters/         # 数据适配层
│       ├── __init__.py
│       ├── env_adapter.py       # 环境监测数据适配
│       ├── infection_adapter.py # 感染病例数据适配
│       └── aud_adapter.py       # AUD 数据适配
├── templates/            # Jinja2 模板
│   └── report.html       # HTML 报告模板
├── data/                 # 示例数据
│   ├── sample_env_monitoring.csv
│   ├── sample_infection_cases.csv
│   ├── sample_aud.csv
│   └── sample_report.html
└── tests/                # 单元测试（191 个测试用例）
```

## 预警级别

| 级别 | 颜色 | 说明 |
|------|------|------|
| GREEN | 绿色 | 正常 |
| YELLOW | 黄色 | 关注 |
| ORANGE | 橙色 | 警告 |
| RED | 红色 | 紧急 |

## 降级策略

当某个数据源缺失时，系统能自动切换到降级模式运行：

- **权重自动重新分配**：缺失数据源的权重按比例分配给可用数据源
  - 例如：缺少 AUD 时，环境监测(0.3)和感染病例(0.4)的权重分别重新计算为 0.3/0.7 和 0.4/0.7
- **CLI 明确提示**：降级运行时输出黄色警告，明确标注缺失的数据源
- **功能完整保留**：降级模式下仍可进行 SPC 分析、融合评分、预警生成

### 降级模式示例

```bash
$ python entrypoint.py analyze --input-dir data/
# 输出：
# 警告: 系统以降级模式运行（缺少: AUD）
# 注: 缺失数据源的权重将被重新分配给可用数据源
```

## 数据验证

系统内置数据质量校验，在分析前自动检查：

- **环境监测数据**：必填字段（日期、科室、培养结果）、值域检查、日期连续性、重复记录检测、培养结果标准化（阳性/阴性）
- **感染病例数据**：必填字段、类型标准化、入院日期合理性、科室归属校验
- **AUD 数据**：必填字段、负值检查、AUD 值域合理性（参考标准：I级医疗机构 <30 DDD，II级 <35 DDD，III级 <40 DDD）

数据验证结果会输出到日志，包含问题记录数和严重程度。

## 输入数据格式

### 环境监测数据 (env_monitoring.csv)

| 字段 | 类型 | 说明 |
|------|------|------|
| 日期 | 日期 | 格式 YYYY-MM-DD |
| 科室 | 字符串 | 科室名称 |
| 培养结果 | 字符串 | 阳性/阴性 |
| 采样部位 | 字符串 | 如：物体表面、空气、手卫生 |
| turnaround_hours | 数值 | 培养结果回报时间（小时） |

### 感染病例数据 (infection_cases.csv)

| 字段 | 类型 | 说明 |
|------|------|------|
| 日期 | 日期 | 上报日期 |
| 科室 | 字符串 | 科室名称 |
| 感染类型 | 字符串 | 如：下呼吸道感染、泌尿系统感染 |
| 报告来源 | 字符串 | 如：临床上报、实验室上报 |

### AUD 数据 (aud.csv)

| 字段 | 类型 | 说明 |
|------|------|------|
| 日期 | 日期 | 统计日期 |
| 科室 | 字符串 | 科室名称 |
| AUD值 | 数值 | 抗菌药物使用强度（DDD/百人天） |
| 床位数 | 数值 | 当日占用床位数 |

---

## 支持作者

如果您觉得这个项目对您有帮助，欢迎打赏支持！
Wechat:gdgdmp
![Buy Me a Coffee](buymeacoffee.png)

**Buy me a coffee (crypto)**

| 币种 | 地址 |
|------|------|
| BTC | `bc1qc0f5tv577z7yt59tw8sqaq3tey98xehy32frzd` |
| ETH / USDT | `0x3b7b6c47491e4778157f0756102f134d05070704` |
| SOL | `6Xuk373zc6x6XWcAAuqvbWW92zabJdCmN3CSwpsVM6sd` |