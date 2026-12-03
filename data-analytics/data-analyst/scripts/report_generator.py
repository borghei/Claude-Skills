#!/usr/bin/env python3
"""Build a paste-ready markdown summary report from a CSV or JSON export.

Columns are typed with the same rules as data_profiler.py, so IDs are never
summed, 0/1 flags are reported as rates, and dates become a monthly trend.
The report lists the data-quality issues that change its numbers before the
numbers themselves.

Report sections: key figures (measures), rates (binary flags), breakdown by a
group column (--group-by), monthly trend (--date-col and --metric, defaults
picked from the data), and highlights computed from the figures. Differences
between groups are described, never called significant: test them with the
statistical-analyst skill.

Usage:
    python3 report_generator.py orders.csv --group-by plan
    python3 report_generator.py --file orders.json --metric amount --date-col order_date --format json
    python3 report_generator.py orders.csv --title "Q2 orders" > report.md

Exit codes: 0 report built on clean data, 1 report built but data issues
affect its numbers, 2 unusable input or an unknown column.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, OrderedDict
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from profile_core import (FAMILY_FORMAT, InputError, analyse, load_table, num,  # noqa: E402
                          parse_date, parse_number, quantile)


def _numbers(cells):
    vals = [parse_number(c)[0] for c in cells if c.strip()]
    return [v for v in vals if v is not None]


def _measure_summary(name, cells):
    vals = sorted(_numbers(cells))
    if not vals:
        return None
    return OrderedDict(column=name, n=len(vals), missing_or_unparsed=len(cells) - len(vals),
                       sum=num(round(sum(vals), 2)), mean=num(round(sum(vals) / len(vals), 2)),
                       median=num(round(quantile(vals, 0.5), 2)), min=num(vals[0]), max=num(vals[-1]))


def _is_true(c):
    return c.strip().lower() in {"1", "1.0", "true", "t", "yes", "y"}


def _date_fn(prof):
    formats = prof["stats"].get("formats") or {}
    dominant = max(formats, key=formats.get) if formats else "ISO"

    def parse(cell):
        d, fams = parse_date(cell)
        if d and len(fams) > 1 and dominant in fams:
            d = datetime.strptime(cell.strip(), FAMILY_FORMAT[dominant]).date()
        return d
    return parse


def test_input(rep, prof, col_cells, group_by, test_on, groups_arg, out_path):
    """Write a statistical-analyst run_test.py input comparing two groups on one column."""
    if not group_by:
        raise InputError("--test-json needs --group-by (the column whose groups are compared)")
    if test_on not in prof:
        raise InputError(f"--test-on column '{test_on}' not found")
    kind = prof[test_on]["type"]
    if kind not in ("binary", "numeric"):
        raise InputError(f"--test-on '{test_on}' is {kind}; use a 0/1 flag or a numeric column")
    names = [g.strip() for g in groups_arg.split(",")] if groups_arg else \
        [g["group"] for g in sorted(rep["breakdown"], key=lambda g: -g["rows"])[:2]]
    known = {g["group"] for g in rep["breakdown"]}
    if len(names) != 2 or any(n not in known for n in names):
        raise InputError(f"--test-groups needs two values of '{group_by}' from: {', '.join(sorted(known))}")
    groups = {}
    for name in names:
        idx = [i for i, g in enumerate(col_cells[group_by]) if (g.strip() or "(empty)") == name]
        cells = [col_cells[test_on][i] for i in idx if col_cells[test_on][i].strip()]
        if kind == "binary":
            groups[name] = {"successes": sum(_is_true(c) for c in cells), "trials": len(cells)}
        else:
            groups[name] = [v for v in _numbers(cells)]
    spec = {"test": "two_proportion" if kind == "binary" else "welch_t",
            "description": f"{test_on} by {group_by}: {names[1]} vs {names[0]} (from {rep['source']}; "
                           "observational groups, not a randomized test)",
            "groups": groups}
    try:
        with open(out_path, "w", encoding="utf-8") as handle:
            json.dump(spec, handle, indent=2)
    except OSError as exc:
        raise InputError(f"cannot write --test-json {out_path}: {exc.strerror}") from None
    return {"path": out_path, "test": spec["test"], "column": test_on, "groups": names,
            "command": f"python3 run_test.py --input {out_path} --format json"}


def build(path, title, group_by, metric, date_col, test_json=None, test_on=None, test_groups=None):
    table = load_table(path)
    result = analyse(table)
    cols = table["columns"]
    prof = {p["column"]: p for p in result["columns"]}
    col_cells = {c: [r[i] for r in table["rows"]] for i, c in enumerate(cols)}
    for flag, name in (("--group-by", group_by), ("--metric", metric), ("--date-col", date_col)):
        if name and name not in prof:
            raise InputError(f"{flag} column '{name}' not found; columns are: {', '.join(cols)}")
    measures = [c for c in cols if prof[c]["type"] == "numeric"]
    binaries = [c for c in cols if prof[c]["type"] == "binary"]
    dates = [c for c in cols if prof[c]["type"] == "date"]
    if metric and prof[metric]["type"] != "numeric":
        raise InputError(f"--metric '{metric}' is {prof[metric]['type']}, not numeric; numeric columns: "
                         f"{', '.join(measures) or 'none'}")
    if date_col and prof[date_col]["type"] != "date":
        raise InputError(f"--date-col '{date_col}' is {prof[date_col]['type']}, not a date column")
    if group_by and prof[group_by]["type"] not in ("categorical", "binary", "constant") \
            and prof[group_by]["distinct"] > 30:
        raise InputError(f"--group-by '{group_by}' has {prof[group_by]['distinct']} distinct values "
                         f"({prof[group_by]['type']}); pick a categorical column such as "
                         f"{', '.join(c for c in cols if prof[c]['type'] == 'categorical') or 'none found'}")
    metric = metric or next((c for c in measures if prof[c]["role"] == "measure"), measures[0] if measures else None)
    date_col = date_col or (dates[0] if dates else None)
    n = len(table["rows"])

    rep = OrderedDict(title=title, source=path,
                      read={"rows": n, "columns": len(cols),
                            "types": dict(Counter(p["type"] for p in result["columns"]))},
                      metric=metric, date_col=date_col, group_by=group_by)
    rep["data_caveats"] = [OrderedDict(column=f["column"], rule=f["rule"], severity=f["severity"],
                                       problem=f["problem"], fix=f["fix"])
                           for f in result["findings"] if f["severity"] != "note"]
    rep["key_figures"] = [s for s in (_measure_summary(c, col_cells[c]) for c in measures) if s]
    rep["rates"] = []
    for c in binaries:
        present = [x for x in col_cells[c] if x.strip()]
        pos = sum(_is_true(x) for x in present)
        rep["rates"].append(OrderedDict(column=c, true=pos, n=len(present),
                                        rate_pct=round(100 * pos / len(present), 1)))

    groups = []
    if group_by:
        idx = OrderedDict()
        for i, g in enumerate(col_cells[group_by]):
            idx.setdefault(g.strip() or "(empty)", []).append(i)
        for g, rows in idx.items():
            entry = OrderedDict(group=g, rows=len(rows), share_pct=round(100 * len(rows) / n, 1))
            if metric:
                vals = _numbers([col_cells[metric][i] for i in rows])
                entry[f"{metric}_sum"] = num(round(sum(vals), 2)) if vals else None
                entry[f"{metric}_mean"] = num(round(sum(vals) / len(vals), 2)) if vals else None
            for b in binaries:
                present = [col_cells[b][i] for i in rows if col_cells[b][i].strip()]
                entry[f"{b}_true"] = sum(_is_true(x) for x in present)
                entry[f"{b}_n"] = len(present)
                entry[f"{b}_rate_pct"] = round(100 * entry[f"{b}_true"] / len(present), 1) if present else None
            groups.append(entry)
        key = f"{metric}_sum" if metric else "rows"
        groups.sort(key=lambda e: -(e.get(key) or 0))
    rep["breakdown"] = groups
    if test_json:
        rep["test_input"] = test_input(rep, prof, col_cells, group_by, test_on or metric, test_groups, test_json)

    trend = []
    if date_col:
        parse = _date_fn(prof[date_col])
        months = {}
        for i, cell in enumerate(col_cells[date_col]):
            d = parse(cell) if cell.strip() else None
            if d:
                m = months.setdefault(d.strftime("%Y-%m"), {"rows": 0, "vals": []})
                m["rows"] += 1
                if metric:
                    v = parse_number(col_cells[metric][i])[0] if col_cells[metric][i].strip() else None
                    if v is not None:
                        m["vals"].append(v)
        for month in sorted(months):
            m = months[month]
            entry = OrderedDict(month=month, rows=m["rows"])
            if metric:
                entry[f"{metric}_sum"] = num(round(sum(m["vals"]), 2))
            trend.append(entry)
    rep["monthly_trend"] = trend
    rep["highlights"] = highlights(rep, prof)
    rep["next_actions"] = next_actions(rep)
    issues = len(rep["data_caveats"])
    rep["verdict"] = (f"FIX {issues} data issue(s) affect these numbers (see Data caveats)" if issues
                      else f"PASS: report built from {n} rows with no data issue to fix")
    rep["exit_code"] = 1 if issues else 0
    rep["markdown"] = to_markdown(rep)
    return rep


def highlights(rep, prof):
    out, metric = [], rep["metric"]
    fig = next((f for f in rep["key_figures"] if f["column"] == metric), None)
    if fig and fig["median"] and fig["mean"] > 1.25 * fig["median"]:
        out.append(f"{metric} is right-skewed: mean {fig['mean']} vs median {fig['median']}. Lead with the median; "
                   "a few large values pull the mean up.")
    if rep["breakdown"] and metric and rep["breakdown"][0].get(f"{metric}_sum") is not None:
        total = sum(g.get(f"{metric}_sum") or 0 for g in rep["breakdown"])
        top = rep["breakdown"][0]
        if total:
            out.append(f"{rep['group_by']} = {top['group']} contributes {top[f'{metric}_sum']} of {num(round(total, 2))} "
                       f"{metric} ({100 * top[f'{metric}_sum'] / total:.1f}%) from {top['share_pct']}% of rows.")
    for r in rep["rates"]:
        rates = [(g["group"], g.get(f"{r['column']}_rate_pct"), g["rows"]) for g in rep["breakdown"]
                 if g.get(f"{r['column']}_rate_pct") is not None]
        if len(rates) >= 2:
            hi, lo = max(rates, key=lambda x: x[1]), min(rates, key=lambda x: x[1])
            if hi[1] != lo[1]:
                out.append(f"{r['column']} rate ranges from {lo[1]}% ({lo[0]}, n={lo[2]}) to {hi[1]}% ({hi[0]}, "
                           f"n={hi[2]}). Not tested for significance: run the statistical-analyst run_test.py "
                           "two_proportion test before calling it a real difference.")
    tr = rep["monthly_trend"]
    key = f"{metric}_sum" if metric else "rows"
    if len(tr) >= 2 and tr[-2].get(key):
        a, b = tr[-2][key], tr[-1][key]
        out.append(f"{key.replace('_', ' ')}: {tr[-1]['month']} = {b} vs {tr[-2]['month']} = {a} "
                   f"({100 * (b - a) / a:+.1f}%). Check that {tr[-1]['month']} is a complete month before reading this "
                   "as a change.")
    return out


def next_actions(rep):
    acts = [f"{c['column']}: {c['fix']}" for c in rep["data_caveats"][:2]]
    if rep["data_caveats"]:
        acts.append("Re-run this report after the fixes; the figures above include the affected rows.")
    elif any("Not tested" in h for h in rep["highlights"]):
        acts.append("Test the group difference with statistical-analyst run_test.py before reporting it as real.")
    return acts[:3]


def _table(rows):
    if not rows:
        return []
    keys = list(rows[0].keys())
    lines = ["| " + " | ".join(k.replace("_", " ") for k in keys) + " |", "|" + "---|" * len(keys)]
    lines += ["| " + " | ".join("-" if r.get(k) is None else str(r.get(k)) for k in keys) + " |" for r in rows]
    return lines


def to_markdown(rep):
    r = rep["read"]
    lines = [f"# {rep['title']}", "",
             f"Source: `{rep['source']}`: {r['rows']} rows x {r['columns']} columns "
             f"({', '.join(f'{v} {k}' for k, v in r['types'].items())}).", ""]
    if rep["data_caveats"]:
        lines += ["## Data caveats", "", "These issues change the figures below; fix them and re-run.", ""]
        lines += [f"- **{c['column']}** ({c['rule']}, {c['severity']}): {c['problem']}" for c in rep["data_caveats"]]
        lines.append("")
    if rep["key_figures"]:
        lines += ["## Key figures", ""] + _table(rep["key_figures"]) + [""]
    if rep["rates"]:
        lines += ["## Rates", ""] + _table(rep["rates"]) + [""]
    if rep["breakdown"]:
        lines += [f"## Breakdown by {rep['group_by']}", ""] + _table(rep["breakdown"]) + [""]
    if rep["monthly_trend"]:
        lines += [f"## Monthly trend ({rep['date_col']})", ""] + _table(rep["monthly_trend"]) + [""]
    if rep["highlights"]:
        lines += ["## Highlights", ""] + [f"- {h}" for h in rep["highlights"]] + [""]
    if rep["next_actions"]:
        lines += ["## Next actions", ""] + [f"{i}. {a}" for i, a in enumerate(rep["next_actions"], 1)]
    return "\n".join(lines).rstrip()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build a markdown summary report (key figures, rates, breakdown, monthly trend) from CSV/JSON.",
        epilog="Exit codes: 0 report on clean data, 1 report with data issues that affect it, 2 unusable input.")
    parser.add_argument("input", nargs="?", help="CSV, TSV, JSON or JSONL file")
    parser.add_argument("--file", help="same as the positional input (kept for older commands)")
    parser.add_argument("--title", default="Data Summary Report", help="report title")
    parser.add_argument("--group-by", help="categorical column to break the figures down by")
    parser.add_argument("--metric", help="numeric column for breakdown and trend (default: first continuous measure)")
    parser.add_argument("--date-col", help="date column for the monthly trend (default: first date column)")
    parser.add_argument("--test-json", help="write a statistical-analyst run_test.py input comparing two groups "
                                            "of --group-by to this path")
    parser.add_argument("--test-on", help="column to compare in --test-json: a 0/1 flag (two_proportion) or "
                                          "numeric (welch_t); default --metric")
    parser.add_argument("--test-groups", help="the two groups to compare, e.g. free,pro (default: the two largest)")
    parser.add_argument("--format", choices=["text", "markdown", "json"], default="text",
                        help="text and markdown both print the markdown report; json prints the same content")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    args = parser.parse_args()
    path = args.input or args.file
    if not path:
        print("BLOCKED: give a CSV or JSON file, e.g. report_generator.py orders.csv", file=sys.stderr)
        return 2
    try:
        rep = build(path, args.title, args.group_by, args.metric, args.date_col,
                    args.test_json, args.test_on, args.test_groups)
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    if args.json or args.format == "json":
        print(json.dumps(rep, indent=2))
    else:
        print(rep["verdict"])
        print()
        print(rep["markdown"])
        if rep.get("test_input"):
            t = rep["test_input"]
            print(f"\nWrote {t['test']} input for {t['column']} ({' vs '.join(t['groups'])}) to {t['path']}; run "
                  "statistical-analyst run_test.py --input on it before calling the difference real.")
    return rep["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
