#!/usr/bin/env python3
"""Marketing Forecast Generator - project leads, revenue or pipeline from history.

Ensemble of linear trend, damped growth and moving average, with a hold-out backtest so
the forecast reports how wrong it would have been on your own history.

Usage:
    python3 marketing_forecast_generator.py history.json --periods 6
    python3 marketing_forecast_generator.py history.json --metric leads --format json
    python3 marketing_forecast_generator.py --demo

Input: a list of period objects [{"month": "Jan", "leads": 100, ...}] or {"leads": [..], ...}.
Exit codes: 0 no findings, 1 findings to act on, 2 unusable input.
"""

import argparse
import json
import math
import sys

# Internal heuristics, not external benchmarks.
MIN_PERIODS = 4        # fewer points cannot be backtested
SHORT_HISTORY = 8      # below this the interval is unreliable
MAX_BACKTEST_MAPE = 20.0
MAX_NOISE_CV = 0.25    # residual std / mean of a linear fit
LABEL_KEYS = ("period", "month", "date", "label", "week", "quarter", "name")


class InputError(Exception):
    pass


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def linreg(ys):
    n = len(ys)
    xs = range(n)
    mx, my = (n - 1) / 2, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx if sxx else 0.0
    return slope, my - slope * mx


def damped_growth(ys, h):
    rates = [(ys[i] - ys[i - 1]) / ys[i - 1] for i in range(1, len(ys)) if ys[i - 1] > 0]
    rs = sorted(rates)
    g = (rs[len(rs) // 2] if len(rs) % 2 else (rs[len(rs) // 2 - 1] + rs[len(rs) // 2]) / 2) if rs else 0.0  # median: robust to spikes
    g = max(-0.25, min(0.25, g))  # cap at +/-25% per period (heuristic)
    out, last = [], ys[-1]
    for i in range(h):
        last = last * (1 + g * 0.95 ** i)  # growth fades 5% per period (heuristic)
        out.append(last)
    return out


def ensemble(ys, h):
    n = len(ys)
    slope, icpt = linreg(ys)
    lin = [slope * (n + i) + icpt for i in range(h)]
    gr = damped_growth(ys, h)
    w = min(3, n)
    ma = [sum(ys[-w:]) / w] * h
    ens = [0.4 * a + 0.4 * b + 0.2 * c for a, b, c in zip(lin, gr, ma)]  # fixed weights: heuristic
    return ens, lin, gr, ma


def forecast_metric(name, ys, h):
    n = len(ys)
    ens, lin, gr, ma = ensemble(ys, h)
    slope, icpt = linreg(ys)
    resid = [y - (slope * i + icpt) for i, y in enumerate(ys)]
    sd = math.sqrt(sum(r * r for r in resid) / max(n - 2, 1))
    mean = sum(ys) / n
    low = [e - 1.96 * sd * math.sqrt(1 + (i + 1) / n) for i, e in enumerate(ens)]
    high = [e + 1.96 * sd * math.sqrt(1 + (i + 1) / n) for i, e in enumerate(ens)]
    # hold-out backtest
    k = min(3, n // 3)
    pred, _, _, _ = ensemble(ys[:-k], k)
    actual = ys[-k:]
    pairs = [(a, p) for a, p in zip(actual, pred) if a != 0]
    mape = sum(abs(a - p) / abs(a) for a, p in pairs) / len(pairs) * 100 if pairs else None
    findings = []
    if n < SHORT_HISTORY:
        findings.append({"metric": name, "rule": "short history",
                         "evidence": f"{name}: {n} periods of data",
                         "threshold": f"< {SHORT_HISTORY} periods makes the interval unreliable (internal heuristic)",
                         "fix": f"Add history back to {SHORT_HISTORY}+ periods, or read only the first 1-2 forecast periods."})
    if mape is not None and mape > MAX_BACKTEST_MAPE:
        findings.append({"metric": name, "rule": "backtest error too high",
                         "evidence": f"{name}: forecasting the last {k} known periods from the earlier ones missed by {mape:.0f}% on average",
                         "threshold": f"MAPE > {MAX_BACKTEST_MAPE:.0f}% (internal heuristic)",
                         "fix": f"Do not plan on this forecast. Use the historical mean ({mean:,.0f}) as a flat baseline or add the missing driver (seasonality, campaign calendar)."})
    cv = sd / mean if mean else None
    if cv is not None and cv > MAX_NOISE_CV:
        findings.append({"metric": name, "rule": "noisy series",
                         "evidence": f"{name}: residual std {sd:,.0f} is {cv:.0%} of the mean {mean:,.0f}",
                         "threshold": f"residual std / mean > {MAX_NOISE_CV:.0%} (internal heuristic)",
                         "fix": f"Plan with the interval ({max(0, low[0]):,.0f} to {high[0]:,.0f} next period), not the point value ({ens[0]:,.0f})."})
    if any(e < 0 for e in ens):
        findings.append({"metric": name, "rule": "forecast goes negative",
                         "evidence": f"{name}: ensemble reaches {min(ens):,.0f}",
                         "threshold": "a count or revenue cannot be negative",
                         "fix": "Shorten --periods; the downward trend has been extrapolated past zero."})
    clamp = lambda v: round(max(0.0, v), 2)
    return {
        "history": ys,
        "stats": {"periods": n, "mean": round(mean, 2), "min": min(ys), "max": max(ys),
                  "trend_per_period": round(slope, 2), "residual_std": round(sd, 2),
                  "backtest_mape_pct": round(mape, 1) if mape is not None else None, "backtest_periods": k},
        "forecast": {"ensemble": [clamp(v) for v in ens], "low": [clamp(v) for v in low],
                     "high": [clamp(v) for v in high], "linear": [clamp(v) for v in lin],
                     "growth": [clamp(v) for v in gr], "moving_average": [clamp(v) for v in ma]},
        "method": "0.4 linear + 0.4 damped growth + 0.2 moving average (fixed weights, heuristic); interval 95% from linear-fit residuals, widening with horizon",
        "findings": findings,
    }


def extract(data, only):
    series, skipped = {}, []
    if isinstance(data, list):
        if not data or not all(isinstance(r, dict) for r in data):
            raise InputError("expected a non-empty list of period objects")
        keys = []
        for r in data:
            for k in r:
                if k not in keys and k not in LABEL_KEYS:
                    keys.append(k)
        for k in keys:
            vals = [r.get(k) for r in data]
            if all(_num(v) for v in vals):
                series[k] = [float(v) for v in vals]
            else:
                skipped.append(f"{k}: missing or non-numeric values in some periods")
    elif isinstance(data, dict):
        for k, v in data.items():
            if isinstance(v, list) and v and all(_num(x) for x in v):
                series[k] = [float(x) for x in v]
            elif k not in LABEL_KEYS:
                skipped.append(f"{k}: not a list of numbers")
    else:
        raise InputError("expected a list of period objects or an object of number lists")
    if only:
        if only not in series:
            raise InputError(f"metric '{only}' not found (numeric metrics: {', '.join(series) or 'none'})")
        series = {only: series[only]}
    if not series:
        raise InputError("no numeric metric found")
    short = [k for k, v in series.items() if len(v) < MIN_PERIODS]
    if short and len(short) == len(series):
        raise InputError(f"need at least {MIN_PERIODS} periods per metric; got {len(next(iter(series.values())))}")
    for k in short:
        skipped.append(f"{k}: only {len(series[k])} periods (< {MIN_PERIODS}), not forecast")
        del series[k]
    return series, skipped


def render(res, skipped, demo, periods):
    findings = [f for m in res.values() for f in m["findings"]]
    out = []
    if demo:
        out.append("DEMO DATA (not your numbers)")
    verdict = "PASS: forecast is usable" if not findings else f"FIX {len(findings)} issue(s)"
    out.append(verdict)
    out.append(f"Read {len(res)} metric(s): " + ", ".join(f"{k} ({v['stats']['periods']} periods)" for k, v in res.items()))
    for name, m in res.items():
        s = m["stats"]
        mape = f"{s['backtest_mape_pct']}%" if s["backtest_mape_pct"] is not None else "n/a"
        out.append(f"\n{name}: mean {s['mean']:,.0f}, trend {s['trend_per_period']:+,.1f}/period, backtest error {mape}")
        out.append(f"  {'Period':>7}{'Forecast':>12}{'Low':>12}{'High':>12}")
        for i in range(periods):
            f = m["forecast"]
            out.append(f"  {'P+'+str(i+1):>7}{f['ensemble'][i]:>12,.0f}{f['low'][i]:>12,.0f}{f['high'][i]:>12,.0f}")
    if findings:
        out.append("\nFindings")
        for i, f in enumerate(findings, 1):
            out.append(f"{i}. [{f['rule']}] {f['evidence']}\n   Rule: {f['threshold']}\n   Fix: {f['fix']}")
    for sk in skipped:
        out.append(f"Skipped: {sk}")
    out.append("Method: 0.4 linear + 0.4 damped growth + 0.2 moving average (heuristic weights); 95% interval from residuals.")
    out.append("\n" + verdict)
    return "\n".join(out)


def demo_data():
    return [{"month": m, "leads": l, "revenue": r} for m, l, r in [
        ("Jan", 850, 125000), ("Feb", 920, 138000), ("Mar", 1050, 152000), ("Apr", 980, 145000),
        ("May", 1120, 168000), ("Jun", 1250, 185000), ("Jul", 1230, 190000), ("Aug", 1340, 201000)]]


def main():
    p = argparse.ArgumentParser(description="Forecast marketing metrics with a hold-out backtest")
    p.add_argument("input", nargs="?", help="JSON file with historical periods")
    p.add_argument("--input", dest="input_opt", help="same as the positional file")
    p.add_argument("--periods", type=int, default=6, help="forecast periods (default 6)")
    p.add_argument("--metric", help="forecast only this metric")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", dest="json_alias", help="alias for --format json")
    p.add_argument("--demo", action="store_true", help="run on labelled demo data")
    a = p.parse_args()
    fmt = "json" if a.json_alias else a.format
    path = a.input_opt or a.input
    try:
        if a.periods < 1 or a.periods > 36:
            raise InputError("--periods must be 1-36")
        if a.demo:
            data = demo_data()
        elif path:
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
            except (IsADirectoryError, PermissionError):
                raise InputError(f"cannot read {path}: not a readable file")
            except FileNotFoundError:
                raise InputError(f"file not found: {path}")
            except (json.JSONDecodeError, UnicodeDecodeError) as e:
                raise InputError(f"{path} is not valid JSON ({e})")
        else:
            p.print_usage(sys.stderr)
            raise InputError("no input: pass a JSON file or --demo")
        series, skipped = extract(data, a.metric)
        res = {k: forecast_metric(k, v, a.periods) for k, v in series.items()}
    except InputError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(2)
    findings = [f for m in res.values() for f in m["findings"]]
    if fmt == "json":
        print(json.dumps({"demo": a.demo, "verdict": "PASS" if not findings else f"FIX {len(findings)} issues",
                          "periods": a.periods, "metrics": res, "skipped": skipped}, indent=2))
    else:
        print(render(res, skipped, a.demo, a.periods))
    sys.exit(1 if findings else 0)


if __name__ == "__main__":
    main()
