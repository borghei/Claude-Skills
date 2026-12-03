#!/usr/bin/env python3
"""Log, list and compare model experiments in a local JSON file, and refuse unfair comparisons.

Subcommands:
  log       append one run (name, parameters, numeric metrics, tags, notes) to the log
  list      table of runs, optionally filtered by tag and sorted by a metric (direction-aware)
  compare   side-by-side table plus the best run per metric, with checks that the runs can be
            compared at all:
              high    NOT_COMPARABLE      runs trained/evaluated on different data or splits
                                          (parameters named like data, dataset, split, version, fold)
              medium  MISSING_METRIC      a metric some runs report and others do not
                      NON_NUMERIC_METRIC  a metric stored as text
                      TRAIN_ONLY_METRIC   a run reports only train_* metrics where others report val/test
              note    WITHIN_NOISE        best and runner-up closer than 0.005 (heuristic)
                      DIFFERENT_SEEDS     runs used different random seeds

Lower-is-better metrics are recognised by name (loss, error, rmse, mae, mape, mse, logloss, brier,
latency); everything else is higher-is-better unless listed in --lower-better.

Usage:
    python3 experiment_tracker.py log --log-file runs.json --name gbm_v2 --params '{"depth":4}' --metrics '{"val_auc":0.82}'
    python3 experiment_tracker.py list --log-file runs.json --sort-by val_auc --top 5
    python3 experiment_tracker.py compare --log-file runs.json --ids 1 2 3 --format json

Exit codes: 0 done / comparison is fair, 1 the comparison has findings, 2 unusable input
(log file not a JSON list, bad --params/--metrics JSON, unknown ids).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import OrderedDict
from datetime import datetime

DEFAULT_LOG_FILE = "experiments.json"
LOWER_RE = re.compile(r"loss|error|rmse|mae|mape|mse|brier|latency|_time$|^time", re.I)
DATA_KEY_RE = re.compile(r"data|dataset|split|version|fold|test_size|holdout|window", re.I)
SEED_KEY_RE = re.compile(r"seed|random_state", re.I)
NOISE = 0.005


class InputError(Exception):
    pass


def load(path: str, must_exist: bool) -> list:
    if not os.path.exists(path):
        if must_exist:
            raise InputError(f"log file not found: {path}")
        return []
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except json.JSONDecodeError as exc:
        raise InputError(f"{path} is not valid JSON (line {exc.lineno}): {exc.msg}") from None
    except UnicodeDecodeError:
        raise InputError(f"{path} is not UTF-8 text") from None
    if not isinstance(data, list) or not all(isinstance(e, dict) and "id" in e and "name" in e for e in data):
        raise InputError(f"{path} must be a JSON list of runs, each with 'id' and 'name'")
    return data


def parse_obj(text, flag):
    if not text:
        return {}
    try:
        obj = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(f"{flag} is not valid JSON: {exc.msg}") from None
    if not isinstance(obj, dict):
        raise InputError(f"{flag} must be a JSON object like {{\"key\": value}}")
    return obj


def lower_is_better(metric, extra):
    return metric in extra or bool(LOWER_RE.search(metric))


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def cmd_log(args):
    runs = load(args.log_file, must_exist=False)
    params = parse_obj(args.params, "--params")
    metrics = parse_obj(args.metrics, "--metrics")
    bad = {k: v for k, v in metrics.items() if not is_num(v)}
    if bad:
        raise InputError(f"metrics must be numbers; got {', '.join(f'{k}={v!r}' for k, v in bad.items())}")
    entry = OrderedDict(id=max((r["id"] for r in runs), default=0) + 1, name=args.name,
                        timestamp=datetime.now().strftime("%Y-%m-%dT%H:%M:%S"), parameters=params,
                        metrics=metrics, tags=[t.strip() for t in (args.tags or "").split(",") if t.strip()],
                        notes=args.notes or "")
    runs.append(entry)
    with open(args.log_file, "w", encoding="utf-8") as handle:
        json.dump(runs, handle, indent=2)
    return OrderedDict(verdict=f"LOGGED run #{entry['id']} '{entry['name']}' to {args.log_file}", run=entry,
                       findings=[], exit_code=0)


def cmd_list(args):
    runs = load(args.log_file, must_exist=True)
    if args.tag:
        runs = [r for r in runs if args.tag in r.get("tags", [])]
    if args.sort_by:
        lower = lower_is_better(args.sort_by, args.lower_better)
        have = [r for r in runs if is_num(r.get("metrics", {}).get(args.sort_by))]
        missing = len(runs) - len(have)
        runs = sorted(have, key=lambda r: r["metrics"][args.sort_by], reverse=not lower)
    else:
        missing = 0
    if args.top:
        runs = runs[:args.top]
    lines = ["| ID | Name | Timestamp | Metrics | Tags |", "|---|---|---|---|---|"]
    for r in runs:
        ms = ", ".join(f"{k}={v}" for k, v in r.get("metrics", {}).items())
        lines.append(f"| {r['id']} | {r['name']} | {r.get('timestamp', '-')} | {ms} | {', '.join(r.get('tags', []))} |")
    verdict = f"LISTED {len(runs)} run(s) from {args.log_file}" + (
        f" sorted by {args.sort_by} ({'lower' if lower_is_better(args.sort_by, args.lower_better) else 'higher'} "
        f"is better; {missing} run(s) without it left out)" if args.sort_by else "")
    return OrderedDict(verdict=verdict, runs=runs, table_markdown="\n".join(lines), findings=[], exit_code=0)


def cmd_compare(args):
    runs = load(args.log_file, must_exist=True)
    if args.ids:
        known = {r["id"] for r in runs}
        unknown = [i for i in args.ids if i not in known]
        if unknown:
            raise InputError(f"no run with id {', '.join(map(str, unknown))}; ids in the log: "
                             f"{', '.join(str(r['id']) for r in runs)}")
        runs = [r for r in runs if r["id"] in args.ids]
    if len(runs) < 2:
        raise InputError("compare needs at least 2 runs")
    findings = []
    params = sorted({k for r in runs for k in r.get("parameters", {})})
    metrics = sorted({k for r in runs for k in r.get("metrics", {})})
    for k in params:
        vals = {json.dumps(r.get("parameters", {}).get(k)) for r in runs}
        if len(vals) > 1 and DATA_KEY_RE.search(k):
            detail = ", ".join(f"#{r['id']} {r.get('parameters', {}).get(k, '(not set)')}" for r in runs)
            findings.append(OrderedDict(rule="NOT_COMPARABLE", severity="high",
                                        problem=f"'{k}' differs between runs: {detail}",
                                        fix=f"Re-run the odd one out with the same '{k}', or compare only runs that share "
                                            f"it. Metrics from different data or splits cannot be ranked against each other."))
        elif len(vals) > 1 and SEED_KEY_RE.search(k):
            findings.append(OrderedDict(rule="DIFFERENT_SEEDS", severity="note",
                                        problem=f"'{k}' differs between runs",
                                        fix="Fine for a final comparison only if each config was run on several seeds; "
                                            "report mean and spread across seeds."))
    for m in metrics:
        have = [r for r in runs if m in r.get("metrics", {})]
        text = [r for r in have if not is_num(r["metrics"][m])]
        if text:
            findings.append(OrderedDict(rule="NON_NUMERIC_METRIC", severity="medium",
                                        problem=f"'{m}' is stored as text in run(s) "
                                                + ", ".join(f"#{r['id']} ({r['metrics'][m]!r})" for r in text),
                                        fix=f"Log '{m}' as a number (e.g. {m}=0.84, not \"0.84\"); it is left out of the ranking."))
        if len(have) < len(runs):
            absent = [r for r in runs if m not in r.get("metrics", {})]
            if m.startswith(("train_",)) and any(k.startswith(("val_", "test_")) for k in metrics):
                continue
            findings.append(OrderedDict(rule="MISSING_METRIC", severity="medium",
                                        problem=f"'{m}' is missing from run(s) {', '.join('#' + str(r['id']) for r in absent)}",
                                        fix=f"Re-evaluate those runs on '{m}' before declaring a winner on it."))
    for r in runs:
        ms = r.get("metrics", {})
        if ms and all(k.startswith("train_") for k in ms if k.endswith(("auc", "f1", "accuracy", "rmse", "mae", "loss"))) \
                and any(k.startswith("train_") for k in ms) and any(k.startswith(("val_", "test_")) for k in metrics):
            findings.append(OrderedDict(rule="TRAIN_ONLY_METRIC", severity="medium",
                                        problem=f"run #{r['id']} '{r['name']}' reports "
                                                f"{', '.join(k for k in ms if k.startswith('train_'))} where other runs "
                                                "report validation metrics",
                                        fix="Evaluate it on the same validation split; training scores overstate quality."))
    best = OrderedDict()
    for m in metrics:
        vals = [(r["id"], r["metrics"][m]) for r in runs if is_num(r.get("metrics", {}).get(m))]
        if not vals:
            continue
        lower = lower_is_better(m, args.lower_better)
        vals.sort(key=lambda x: x[1], reverse=not lower)
        best[m] = OrderedDict(run=vals[0][0], value=vals[0][1], direction="lower" if lower else "higher")
        if len(vals) > 1 and abs(vals[0][1] - vals[1][1]) < NOISE:
            findings.append(OrderedDict(rule="WITHIN_NOISE", severity="note",
                                        problem=f"best '{m}' (#{vals[0][0]}: {vals[0][1]}) and runner-up (#{vals[1][0]}: "
                                                f"{vals[1][1]}) differ by less than {NOISE}",
                                        fix="Treat them as tied unless repeated seeds show a consistent gap; prefer the "
                                            "simpler or cheaper model."))
    head = "| | " + " | ".join(f"#{r['id']} {r['name']}" for r in runs) + " |"
    lines = [head, "|" + "---|" * (len(runs) + 1)]
    for k in params:
        lines.append(f"| param: {k} | " + " | ".join(str(r.get("parameters", {}).get(k, "-")) for r in runs) + " |")
    for m in metrics:
        cells = []
        for r in runs:
            v = r.get("metrics", {}).get(m, "-")
            cells.append(f"**{v}**" if m in best and best[m]["run"] == r["id"] and v == best[m]["value"] else str(v))
        lines.append(f"| {m} ({best[m]['direction'] if m in best else '?'} is better) | " + " | ".join(cells) + " |")
    acting = [f for f in findings if f["severity"] != "note"]
    verdict = (f"FIX {len(acting)} issue(s): these runs cannot be ranked yet" if acting
               else f"PASS: {len(runs)} runs are comparable")
    return OrderedDict(verdict=verdict, compared=[r["id"] for r in runs], best_per_metric=best,
                       table_markdown="\n".join(lines), findings=acting,
                       notes=[f for f in findings if f["severity"] == "note"],
                       next_actions=[f"{f['rule']}: {f['fix']}" for f in acting[:3]],
                       exit_code=1 if acting else 0)


def main() -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--log-file", default=DEFAULT_LOG_FILE, help=f"experiment log (default ./{DEFAULT_LOG_FILE})")
    common.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    common.add_argument("--json", action="store_true", help="alias for --format json")
    parser = argparse.ArgumentParser(
        description="Log, list and compare experiments; flag comparisons across different data or metrics.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="subcommand flags:\n"
               "  log      --name NAME [--params JSON] [--metrics JSON] [--tags a,b] [--notes TEXT]\n"
               "  list     [--sort-by METRIC] [--top N] [--tag TAG] [--lower-better m1 m2]\n"
               "  compare  [--ids 1 2 3] [--lower-better m1 m2]\n"
               "  every subcommand: --log-file PATH --format text|json (--json alias)\n\n"
               "exit codes: 0 done / fair comparison, 1 comparison findings, 2 unusable input")
    sub = parser.add_subparsers(dest="command")
    lg = sub.add_parser("log", parents=[common], help="append a run")
    lg.add_argument("--name", required=True)
    lg.add_argument("--params", help="parameters as a JSON object")
    lg.add_argument("--metrics", help="numeric metrics as a JSON object")
    lg.add_argument("--tags", help="comma-separated tags")
    lg.add_argument("--notes")
    ls = sub.add_parser("list", parents=[common], help="list runs")
    ls.add_argument("--sort-by", help="metric to sort by (direction-aware)")
    ls.add_argument("--top", type=int)
    ls.add_argument("--tag")
    ls.add_argument("--lower-better", nargs="*", default=[], help="extra metrics where lower is better")
    cp = sub.add_parser("compare", parents=[common], help="compare runs side by side")
    cp.add_argument("--ids", nargs="+", type=int, help="run ids (default: all)")
    cp.add_argument("--lower-better", nargs="*", default=[], help="extra metrics where lower is better")
    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return 2
    try:
        rep = {"log": cmd_log, "list": cmd_list, "compare": cmd_compare}[args.command](args)
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    if args.json or args.format == "json":
        print(json.dumps(rep, indent=2))
        return rep["exit_code"]
    print(rep["verdict"])
    if rep.get("run"):
        print(json.dumps(rep["run"], indent=2))
    if rep.get("table_markdown"):
        print()
        print(rep["table_markdown"])
    if rep.get("best_per_metric"):
        print("\nBest per metric: " + "; ".join(f"{m} #{b['run']} ({b['value']}, {b['direction']} is better)"
                                               for m, b in rep["best_per_metric"].items()))
    for title, items in (("Findings", rep.get("findings", [])), ("Notes", rep.get("notes", []))):
        if items:
            print(f"\n## {title}")
        for i, f in enumerate(items, 1):
            print(f"\n{i}. [{f['severity']}] {f['rule']}")
            print(f"   Problem: {f['problem']}")
            print(f"   Fix:     {f['fix']}")
    if rep.get("next_actions"):
        print("\n## Next actions")
        for i, a in enumerate(rep["next_actions"], 1):
            print(f"{i}. {a}")
    return rep["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
