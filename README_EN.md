# InfectionFusion-Sentry

Multi-Source Data Fusion Early Warning System for Healthcare-Associated Infections (HAI)

## Project Overview

This system fuses three data sources: environmental monitoring reports (disinfection efficacy cultures), inpatient infection data, and Antibiotic Use Density (AUD), using weighted time-series anomaly detection to issue outbreak warning signals before clinical infection reports are submitted, generating department corrective work orders.

### Background & Pain Points

Healthcare-Associated Infection (HAI) control is a core component of medical quality and safety. Traditional HAI surveillance often relies on clinical infection reports to identify outbreak trends, resulting in **lag**. This system fuses three leading indicators—environmental monitoring, culture results, and antibiotic use intensity—applying Statistical Process Control (SPC) methods to issue warnings before clinical infection reports, buying valuable response time for infection control personnel.

### Core Value

- **Early Warning**: Detects outbreak signals 1-3 days before clinical infection reports
- **Three-Source Cross-Validation**: Avoids false positives and false negatives from single data sources
- **Automated Work Orders**: Generates directly executable department corrective recommendations
- **Transparent & Traceable**: All warning signals traceable to specific data sources and rules

## Core Features

- **Three-Source Data Adapter Layer**: Supports CSV/Excel import for environmental monitoring, infection cases, and AUD data with automatic data quality validation
- **SPC Engine**: EWMA control charts monitor each indicator time series, automatically flagging anomaly points beyond control limits
- **Fusion Scoring Engine**: Weighted fusion of three-source EWMA anomaly signals, comprehensively calculating department warning levels
- **Rules Engine**: Domain-knowledge-based hard rules (e.g., positive environmental culture immediately triggers warning)
- **Alert Push**: Tiered warning work order generation (GREEN/YELLOW/ORANGE/RED four levels)
- **CLI Color Report**: Command-line real-time warning output, supporting verbose/quiet modes
- **HTML Visualization Dashboard**: Department warning status matrix, EWMA trend charts, warning work order list
- **Degraded Operation**: Automatically switches to degraded mode when a data source is missing, maintaining warning capability

## Tech Stack

- Python 3.10+
- Click (CLI)
- Rich (colored output)
- PyYAML (configuration)
- Jinja2 (templates)
- Pandas (data processing)
- pytest (unit testing)

## Installation

```bash
pip install -r requirements.txt
```

## Usage

### 1. Analyze Data

```bash
python entrypoint.py analyze --input-dir data/ --output-dir output/
```

**Parameters**:
- `--input-dir`: Input data directory containing `env_monitoring.csv`, `infection_cases.csv`, `aud.csv` three files
- `--output-dir`: Output directory, generates `alerts.json` (alert list) and `fusion_signals.json` (fusion signals)

**Output Example**:
```
[INFO] Loading environmental monitoring data: 450 records (15 departments)
[INFO] Loading infection cases data: 713 records (15 departments)
[INFO] Loading AUD data: 450 records (15 departments)
[WARNING] System running in degraded mode (missing: AUD)
[INFO] Generated 285 alerts (yellow 285, orange 0, red 0)
```

### 2. Generate HTML Report

```bash
python entrypoint.py report --input-dir data/ --output-dir output/report.html
```

**Parameters**:
- `--input-dir`: Input data directory
- `--output-dir`: Output HTML file path

**Report Contents**:
- Department warning status matrix (15 departments × 30 days, color-coded)
- EWMA control charts for each department (inline SVG)
- Warning work order list (with corrective recommendations)

### 3. Export Corrective Work Orders

```bash
python entrypoint.py workorder --input-dir data/ --output-dir output/workorders.csv
```

**Parameters**:
- `--input-dir`: Input data directory
- `--output-dir`: Output CSV file path

**CSV Field Description**:
| Field | Description |
|------|-------------|
| Work Order ID | Unique identifier, format `ALERT-{date}-{dept-id}` |
| Warning Level | GREEN/YELLOW/ORANGE/RED |
| Department | Department name |
| Alert Date | Date warning was triggered |
| Fusion Score | Composite score 0-4 |
| Trigger Source | Data source that triggered the warning (env/infection/aud) |
| Warning Description | Explanation of warning reason |
| Recommended Corrective Action | Corrective recommendation for this warning |
| Early Warning Days | Lead time relative to clinical infection report |

### 4. Query by Department

```bash
python entrypoint.py dept --dept ICU --days 7
```

**Parameters**:
- `--dept`: Department name (supports fuzzy matching)
- `--days`: View trend for recent N days (default 7)

**Output Example**:
```
Department: ICU
Current Warning Level: YELLOW
Fusion Score: 2.3

EWMA Trend (Last 7 Days):
  06-03: ████░░░░░░ 1.2 [Normal]
  06-04: ████████░░ 2.1 [Attention]
  06-05: ██████████ 3.2 [Warning] ← AUD spike
  06-06: █████████░ 2.8 [Warning]
  06-07: ██████████ 3.1 [Warning]
```

### Global Parameters

- `-v, --verbose`: Output detailed debug information
- `-q, --quiet`: Only output warnings and errors
- `-h, --help`: Show help information

## Directory Structure

```
infection-fusion-sentry/
├── entrypoint.py          # CLI entry point
├── requirements.txt       # Python dependencies
├── config.yaml           # Configuration file
├── pytest.ini            # pytest configuration
├── src/                  # Source code
│   ├── __init__.py       # Module exports
│   ├── models.py         # Data models
│   ├── spc_engine.py     # SPC (Statistical Process Control) engine
│   ├── fusion_engine.py  # Fusion scoring engine
│   ├── rules_engine.py   # Rules engine
│   ├── alerter.py        # Alert push module
│   ├── reporter.py       # HTML report generator
│   ├── cli.py            # CLI interface
│   ├── simulator.py      # Simulated data generator
│   ├── validators.py     # Data validation layer
│   ├── logger.py         # Logging module
│   └── adapters/         # Data adapter layer
│       ├── __init__.py
│       ├── env_adapter.py       # Environmental monitoring data adapter
│       ├── infection_adapter.py # Infection cases data adapter
│       └── aud_adapter.py       # AUD data adapter
├── templates/            # Jinja2 templates
│   └── report.html       # HTML report template
├── data/                 # Sample data
│   ├── sample_env_monitoring.csv
│   ├── sample_infection_cases.csv
│   ├── sample_aud.csv
│   └── sample_report.html
└── tests/                # Unit tests (191 test cases)
```

## Warning Levels

| Level | Color | Description |
|-------|-------|-------------|
| GREEN | Green | Normal |
| YELLOW | Yellow | Attention |
| ORANGE | Orange | Warning |
| RED | Red | Critical |

## Degradation Strategy

When a data source is missing, the system automatically switches to degraded mode:

- **Automatic Weight Redistribution**: Missing data source weight is proportionally distributed to available data sources
  - Example: When AUD is missing, environmental monitoring (0.3) and infection cases (0.4) weights are recalculated to 0.3/0.7 and 0.4/0.7 respectively
- **CLI Clear Notification**: Yellow warning clearly indicates the missing data source when running in degraded mode
- **Full Functionality Preserved**: SPC analysis, fusion scoring, and alert generation all remain functional in degraded mode

### Degraded Mode Example

```bash
$ python entrypoint.py analyze --input-dir data/
# Output:
# Warning: System running in degraded mode (missing: AUD)
# Note: Weights of missing data sources will be redistributed to available data sources
```

## Data Validation

The system includes built-in data quality validation, automatically checking before analysis:

- **Environmental Monitoring Data**: Required fields (date, department, culture result), value range check, date continuity, duplicate record detection, culture result normalization (positive/negative)
- **Infection Cases Data**: Required fields, type standardization, admission date reasonableness, department affiliation validation
- **AUD Data**: Required fields, negative value check, AUD value range reasonableness (reference: Level I medical institutions <30 DDD, Level II <35 DDD, Level III <40 DDD)

Data validation results are output to logs, including problem record count and severity.

## Input Data Format

### Environmental Monitoring Data (env_monitoring.csv)

| Field | Type | Description |
|-------|------|-------------|
| Date | Date | Format YYYY-MM-DD |
| Department | String | Department name |
| Culture Result | String | Positive/Negative |
| Sampling Site | String | e.g., object surface, air, hand hygiene |
| turnaround_hours | Numeric | Culture result reporting time (hours) |

### Infection Cases Data (infection_cases.csv)

| Field | Type | Description |
|-------|------|-------------|
| Date | Date | Report date |
| Department | String | Department name |
| Infection Type | String | e.g., lower respiratory infection, urinary system infection |
| Report Source | String | e.g., clinical report, laboratory report |

### AUD Data (aud.csv)

| Field | Type | Description |
|-------|------|-------------|
| Date | Date | Statistics date |
| Department | String | Department name |
| AUD Value | Numeric | Antibiotic Use Density (DDD/100 patient-days) |
| Bed Count | Numeric | Occupied beds on that day |

---

## Support the Author

If you find this project helpful, feel free to buy me a coffee! ☕

![Buy Me a Coffee](buymeacoffee.png)

**Buy me a coffee (crypto)**

| Chain | Address |
|-------|---------|
| BTC | `bc1qc0f5tv577z7yt59tw8sqaq3tey98xehy32frzd` |
| ETH / USDT | `0x3b7b6c47491e4778157f0756102f134d05070704` |
| SOL | `6Xuk373zc6x6XWcAAuqvbWW92zabJdCmN3CSwpsVM6sd` |
