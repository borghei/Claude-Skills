# Finance Skills - Claude Code Guidance

This guide covers the finance skill and its Python automation tools.

## Finance Skills Overview

**Available Skills:**
1. **financial-analyst/** - Financial statement analysis, ratio analysis, DCF valuation, budgeting, forecasting (4 Python tools)
2. **launch-economics/** - Pre-launch unit economics, break-even, year-one cash need and a computed VIABLE / UNCONFIRMED / NOT YET verdict that refuses VIABLE on simulated demand alone (2 Python tools: `launch_economics.py`, `viability_verdict.py`)

**Total Tools:** 4 Python automation tools, 3 knowledge bases, 5 templates

## Python Automation Tools

### 1. Ratio Calculator (`financial-analyst/scripts/ratio_calculator.py`)

**Purpose:** Calculate and interpret financial ratios from statement data

**Features:**
- Profitability ratios (ROE, ROA, Gross/Operating/Net Margin)
- Liquidity ratios (Current, Quick, Cash)
- Leverage ratios (Debt-to-Equity, Interest Coverage, DSCR)
- Efficiency ratios (Asset/Inventory/Receivables Turnover, DSO)
- Valuation ratios (P/E, P/B, P/S, EV/EBITDA, PEG)
- Built-in interpretation and benchmarking

**Usage:**
```bash
python3 financial-analyst/scripts/ratio_calculator.py financial-analyst/assets/sample_financial_data.json
python3 financial-analyst/scripts/ratio_calculator.py financial-analyst/assets/sample_financial_data.json --format json
```

### 2. DCF Valuation (`financial-analyst/scripts/dcf_valuation.py`)

**Purpose:** Discounted Cash Flow enterprise and equity valuation

**Features:**
- Revenue and cash flow projections
- WACC calculation (CAPM-based)
- Terminal value (perpetuity growth and exit multiple methods)
- Enterprise and equity value derivation
- Two-way sensitivity analysis
- No external dependencies (uses math/statistics)

**Usage:**
```bash
python3 financial-analyst/scripts/dcf_valuation.py financial-analyst/assets/sample_dcf.json
python3 financial-analyst/scripts/dcf_valuation.py financial-analyst/assets/sample_dcf.json --format json
```

### 3. Budget Variance Analyzer (`financial-analyst/scripts/budget_variance_analyzer.py`)

**Purpose:** Analyze actual vs budget vs prior year performance

**Features:**
- Variance calculation (actual vs budget, actual vs prior year)
- Materiality threshold filtering
- Favorable/unfavorable classification
- Department and category breakdown

**Usage:**
```bash
python3 financial-analyst/scripts/budget_variance_analyzer.py financial-analyst/assets/sample_budget.json
python3 financial-analyst/scripts/budget_variance_analyzer.py financial-analyst/assets/sample_budget.json --format json
```

### 4. Forecast Builder (`financial-analyst/scripts/forecast_builder.py`)

**Purpose:** Driver-based revenue forecasting and cash flow projection

**Features:**
- Driver-based revenue forecast model
- 13-week cash flow projection
- Scenario modeling (base/bull/bear)
- Trend analysis from historical data

**Usage:**
```bash
python3 financial-analyst/scripts/forecast_builder.py financial-analyst/assets/sample_financial_data.json
python3 financial-analyst/scripts/forecast_builder.py financial-analyst/assets/sample_financial_data.json --format json
```

## Quality Standards

**All finance Python tools must:**
- Use standard library only (math, statistics, json, argparse)
- Support both JSON and human-readable output via `--format` flag
- Provide clear error messages for invalid input
- Exit 0 clean, 1 findings, 2 bad input
- Process files locally (no API calls)
- Include argparse CLI with `--help` support

## Related Skills

- **C-Level:** Strategic financial decision-making -> `../c-level-advisor/`
- **Business & Growth:** Revenue operations, sales metrics -> `../business-growth/`
- **Product Team:** Budget allocation, RICE scoring -> `../product-team/`

---

**Last Updated:** February 2026
**Skills Deployed:** 1/1 finance skills production-ready
**Total Tools:** 4 Python automation tools
