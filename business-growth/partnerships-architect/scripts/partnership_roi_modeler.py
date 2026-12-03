#!/usr/bin/env python3
"""
partnership_roi_modeler.py - Model 3-year partnership ROI from your revenue and cost estimates.

Reads a partnership spec (YAML subset or JSON) with revenue_year1..3 and a `costs`
block (pm_headcount_y1..y3, eng_integration_y1, eng_ongoing_y2/y3, marketing_y1..y3,
enablement_y1..y3, travel_events_y1..y3, exec_time_y1..y3). Missing cost lines are an
error unless --assume-template-costs is passed; then they are filled from the skill's
ROI template (a generic placeholder, not a benchmark) and labelled ASSUMED.

Findings (thresholds are internal heuristics):
  - no payback within 3 years
  - 3-year net turns negative at 75% of planned revenue
  - revenue falls year over year

Usage:
    python3 partnership_roi_modeler.py partnership.yaml
    python3 partnership_roi_modeler.py partnership.yaml --format json

Exit codes: 0 pays back and survives the 75% case; 1 findings; 2 unusable input.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

# Minimal YAML subset parser (maps, lists, scalars). A JSON object is also accepted.
def parse_yaml(text: str) -> dict[str, Any]:
    if text.lstrip().startswith("{"):
        try:
            obj = json.loads(text)
        except ValueError as e:
            raise InputError(f"invalid JSON: {e}")
        return obj if isinstance(obj, dict) else {}
    lines: list[tuple[int, str]] = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        lines.append((indent, line[indent:]))
    result, _ = _parse_block(lines, 0, 0)
    return result if isinstance(result, dict) else {}


def _parse_block(lines, idx, indent):
    if idx >= len(lines):
        return None, idx
    first_indent = lines[idx][0]
    if first_indent < indent:
        return None, idx
    first_line = lines[idx][1]
    if first_line.startswith("- "):
        return _parse_seq(lines, idx, first_indent)
    return _parse_map(lines, idx, first_indent)


def _parse_map(lines, idx, indent):
    out: dict[str, Any] = {}
    while idx < len(lines):
        cur_indent, content = lines[idx]
        if cur_indent < indent:
            break
        if cur_indent > indent:
            idx += 1
            continue
        if ":" not in content:
            idx += 1
            continue
        key, _, rest = content.partition(":")
        key = key.strip().strip('"').strip("'")
        rest = rest.strip()
        if rest:
            out[key] = _scalar(rest)
            idx += 1
        else:
            idx += 1
            if idx < len(lines) and lines[idx][0] > indent:
                value, idx = _parse_block(lines, idx, lines[idx][0])
                out[key] = value if value is not None else {}
            else:
                out[key] = {}
    return out, idx


def _parse_seq(lines, idx, indent):
    out: list[Any] = []
    while idx < len(lines):
        cur_indent, content = lines[idx]
        if cur_indent < indent:
            break
        if not content.startswith("- "):
            break
        rest = content[2:].strip()
        if not rest:
            idx += 1
            if idx < len(lines) and lines[idx][0] > indent:
                value, idx = _parse_block(lines, idx, lines[idx][0])
                out.append(value if value is not None else {})
            else:
                out.append(None)
        elif ":" in rest:
            synth = [(indent + 2, rest)]
            j = idx + 1
            while j < len(lines) and lines[j][0] > indent:
                synth.append(lines[j])
                j += 1
            value, _ = _parse_map(synth, 0, indent + 2)
            out.append(value)
            idx = j
        else:
            out.append(_scalar(rest))
            idx += 1
    return out, idx


def _scalar(s: str):
    s = s.strip()
    if s.startswith('"') and s.endswith('"'):
        return s[1:-1]
    if s.startswith("'") and s.endswith("'"):
        return s[1:-1]
    if s.lower() in ("true", "yes"):
        return True
    if s.lower() in ("false", "no"):
        return False
    if s.lower() in ("null", "~", ""):
        return None
    try:
        return int(s)
    except ValueError:
        pass
    try:
        return float(s)
    except ValueError:
        pass
    return s


class InputError(Exception):
    """Unusable input; main() prints one line and exits 2."""


def load_spec(path: str) -> dict[str, Any]:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, ValueError) as e:
        raise InputError(f"cannot read {path}: {e}")
    if not text.strip():
        raise InputError(f"{path} is empty")
    spec = parse_yaml(text)
    if not spec:
        raise InputError(f"{path} has no key: value pairs to read")
    return spec


def get_bool(d: dict[str, Any], key: str, where: str = "") -> Any:
    """Return True/False, or None when the key is absent. Raises on a non-boolean."""
    if key not in d or d[key] is None:
        return None
    v = d[key]
    if not isinstance(v, bool):
        raise InputError(f"{where}{key} must be yes/no or true/false, got {v!r}")
    return v


def get_num(d: dict[str, Any], key: str, where: str = "") -> Any:
    """Return a non-negative number, or None when absent. Raises on text or negatives."""
    if key not in d or d[key] is None:
        return None
    v = d[key]
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise InputError(f"{where}{key} must be a plain number (no $ or commas), got {v!r}")
    if v < 0:
        raise InputError(f"{where}{key} must not be negative, got {v!r}")
    return v


def common_args(description: str, flag: str, helptext: str) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=description, formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("input", nargs="?", help=helptext)
    p.add_argument(flag, dest="legacy_input", help=argparse.SUPPRESS)
    p.add_argument("--input", dest="opt_input", help=helptext)
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the report to this file instead of stdout")
    return p


def emit(args: argparse.Namespace, text: str, payload: dict[str, Any]) -> None:
    out = json.dumps(payload, indent=2) if (args.json or args.format == "json") else text
    if args.output:
        Path(args.output).write_text(out + "\n", encoding="utf-8")
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)


def resolve_input(args: argparse.Namespace) -> str:
    path = args.input or args.opt_input or args.legacy_input
    if not path:
        raise InputError("no input file given (pass it as the first argument or with --input)")
    return path


# Template cost lines from SKILL.md "ROI model template" (placeholders, not benchmarks).
TEMPLATE = {
    1: {"pm_headcount_y1": 200000, "eng_integration_y1": 300000, "marketing_y1": 50000,
        "enablement_y1": 50000, "travel_events_y1": 30000, "exec_time_y1": 50000},
    2: {"pm_headcount_y2": 200000, "eng_ongoing_y2": 100000, "marketing_y2": 80000,
        "enablement_y2": 30000, "travel_events_y2": 40000, "exec_time_y2": 30000},
    3: {"pm_headcount_y3": 200000, "eng_ongoing_y3": 80000, "marketing_y3": 70000,
        "enablement_y3": 25000, "travel_events_y3": 40000, "exec_time_y3": 25000},
}
LABEL = {"pm_headcount": "partnership_manager_headcount", "eng_integration": "engineering_integration_onetime",
         "eng_ongoing": "engineering_ongoing", "marketing": "marketing", "enablement": "partner_enablement",
         "travel_events": "travel_events", "exec_time": "exec_time_allocation"}


def label(key: str) -> str:
    return LABEL[key.rsplit("_y", 1)[0]]


def year_pl(year: int, revenue: float, costs: dict[str, float], prior: float) -> dict[str, Any]:
    total = sum(costs.values())
    net = revenue - total
    return {"year": year, "revenue": round(revenue, 2), "costs": {k: round(v, 2) for k, v in costs.items()},
            "total_cost": round(total, 2), "net": round(net, 2), "cumulative_net": round(prior + net, 2)}


def run(rev: list[float], cost_by_year: list[dict[str, float]]) -> list[dict[str, Any]]:
    out, prior = [], 0.0
    for i in range(3):
        y = year_pl(i + 1, rev[i], cost_by_year[i], prior)
        out.append(y)
        prior = y["cumulative_net"]
    return out


def payback(years: list[dict[str, Any]]):
    for y in years:
        if y["cumulative_net"] >= 0:
            return y["year"]
    return None


def model(spec: dict[str, Any], assume: bool) -> dict[str, Any]:
    rev = []
    for i in (1, 2, 3):
        v = get_num(spec, f"revenue_year{i}")
        if v is None:
            raise InputError(f"revenue_year{i} is required (a plain number; your own estimate)")
        rev.append(float(v))
    if sum(rev) == 0:
        raise InputError("revenue_year1..3 are all 0; there is nothing to model")
    raw_costs = spec.get("costs")
    if raw_costs is not None and not isinstance(raw_costs, dict):
        raise InputError("costs must be a block of key: value lines")
    raw_costs = raw_costs or {}
    cost_by_year: list[dict[str, float]] = []
    missing: list[str] = []
    assumed: list[str] = []
    for y in (1, 2, 3):
        cy: dict[str, float] = {}
        for k, default in TEMPLATE[y].items():
            v = get_num(raw_costs, k, "costs.")
            if v is None:
                missing.append(k)
                v = default
                assumed.append(k)
            cy[label(k)] = float(v)
        cost_by_year.append(cy)
    if missing and not assume:
        what = "no `costs` block found" if len(missing) == 18 else "missing cost lines under `costs`: " + ", ".join(missing)
        raise InputError(what + " (add the 18 cost lines listed in --help, or pass --assume-template-costs to use the generic template)")

    years = run(rev, cost_by_year)
    pb = payback(years)
    total_cost = sum(y["total_cost"] for y in years)
    total_rev = sum(rev)
    net3 = years[2]["cumulative_net"]

    sens: dict[str, Any] = {}
    for mult in (0.5, 0.75, 1.0, 1.25, 1.5):
        ys = run([r * mult for r in rev], cost_by_year)
        sens[f"{int(mult * 100)}%_revenue"] = {"3yr_cumulative_net": ys[2]["cumulative_net"], "payback_year": payback(ys)}

    breakeven_mult = round(total_cost / total_rev, 3)
    findings: list[dict[str, str]] = []
    if pb is None:
        need_pct = breakeven_mult * 100
        lines: dict[str, float] = {}
        for y in years:
            for k, v in y["costs"].items():
                lines[k] = lines.get(k, 0.0) + v
        big = max(lines, key=lambda k: lines[k])
        findings.append({"rule": "no payback within 3 years",
                         "input": f"3-year revenue {total_rev:,.0f} vs cost {total_cost:,.0f}; cumulative net {net3:,.0f}",
                         "fix": f"Revenue must reach {need_pct:.0f}% of plan, or cut {-net3:,.0f} of cost. "
                                f"Largest 3-year cost line is {big} ({lines[big]:,.0f}); stage it behind a signed pilot milestone."})
    elif sens["75%_revenue"]["3yr_cumulative_net"] < 0:
        findings.append({"rule": "3-year net turns negative at 75% of planned revenue (internal heuristic)",
                         "input": f"75% case 3-year net {sens['75%_revenue']['3yr_cumulative_net']:,.0f}",
                         "fix": f"Break-even needs {breakeven_mult * 100:.0f}% of planned revenue. Gate the integration spend on pilot revenue, or negotiate a partner-funded share."})
    for i in (1, 2):
        if rev[i] < rev[i - 1]:
            findings.append({"rule": "revenue falls year over year",
                             "input": f"revenue_year{i}: {rev[i-1]:,.0f} -> revenue_year{i+1}: {rev[i]:,.0f}",
                             "fix": "Write down why partner revenue shrinks (churn, one-off deal); if it is a one-off, model the recurring part only."})
    msg = (f"Payback in year {pb}" if pb else f"No payback within 3 years; cumulative deficit {-net3:,.0f}")
    paste = [f"| Year {y['year']} | {y['revenue']:,.0f} | {y['total_cost']:,.0f} | {y['net']:,.0f} | {y['cumulative_net']:,.0f} |" for y in years]
    actions = [f["fix"] for f in findings][:3]
    return {"partnership_name": spec.get("partnership_name"), "years": years, "cumulative_3yr_net": net3,
            "payback_year": pb, "payback_message": msg, "break_even_revenue_multiple": round(breakeven_mult, 3),
            "sensitivity": sens, "read": {"revenue_years": 3, "cost_lines_read": 18 - len(assumed), "cost_lines_assumed": assumed},
            "findings": findings, "next_actions": actions, "pl_table_rows": paste}


def render_text(a: dict[str, Any]) -> str:
    out = [f"# Partnership ROI: {a['partnership_name'] or '(unnamed)'}", ""]
    r = a["read"]
    out.append(f"Read: 3 revenue years, {r['cost_lines_read']}/18 cost lines from your file")
    if r["cost_lines_assumed"]:
        out.append(f"ASSUMED (generic template, not your data): {', '.join(r['cost_lines_assumed'])}")
    out += ["", "## 3-Year P&L", "", "| Year | Revenue | Total Cost | Net | Cumulative Net |", "|---|---|---|---|---|"] + a["pl_table_rows"]
    out += ["", "## Cost breakdown"]
    for y in a["years"]:
        out.append(f"- Year {y['year']}: " + ", ".join(f"{k} {v:,.0f}" for k, v in y["costs"].items()))
    out += ["", f"Payback: {a['payback_message']}. Break-even needs {a['break_even_revenue_multiple'] * 100:.0f}% of planned revenue.",
            "", "## Sensitivity (revenue scaled, costs fixed)", "", "| Scenario | 3yr net | Payback |", "|---|---|---|"]
    for k, v in a["sensitivity"].items():
        out.append(f"| {k} | {v['3yr_cumulative_net']:,.0f} | {'Year ' + str(v['payback_year']) if v['payback_year'] else 'Beyond 3yr'} |")
    if a["findings"]:
        out += ["", "## Findings"]
        for i, f in enumerate(a["findings"], 1):
            out.append(f"{i}. `{f['input']}`. Rule: {f['rule']}. Fix: {f['fix']}")
        out += ["", "## Next actions"] + [f"{i}. {x}" for i, x in enumerate(a["next_actions"], 1)]
    n = len(a["findings"])
    out += ["", "PASS: pays back and survives the 75% case" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}"]
    return "\n".join(out)


def main() -> int:
    p = common_args("Model partnership ROI over 3 years", "--partnership", "partnership spec file (YAML subset or JSON)")
    p.add_argument("--assume-template-costs", action="store_true",
                   help="fill missing cost lines from the skill's generic template (labelled ASSUMED)")
    args = p.parse_args()
    try:
        spec = load_spec(resolve_input(args))
        result = model(spec, args.assume_template_costs)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    emit(args, render_text(result), result)
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
