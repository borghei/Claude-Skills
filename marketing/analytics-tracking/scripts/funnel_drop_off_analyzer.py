#!/usr/bin/env python3
"""Funnel Drop-Off Analyzer - stage-to-stage conversion from your own counts.

Input: JSON file ([{name, count}, ...] or {"stages": [...]}) or --stages "A:100,B:40".
Findings (exit 1):
  - data errors: a stage with MORE users than the one before it (tracking or
    definition problem), or a zero-entry funnel;
  - a stage whose drop-off exceeds --max-drop (default 70%, an internal
    heuristic, not an industry benchmark; tune it to your funnel).
Each finding quotes the numbers and gives what to check plus the extra users a
recovery to the threshold would bring (deterministic arithmetic, not a forecast).

Exit codes: 0 no findings, 1 findings, 2 unusable input.

Usage:
    python3 scripts/funnel_drop_off_analyzer.py assets/sample_funnel.json
    python3 scripts/funnel_drop_off_analyzer.py --stages "Visitors:10000,Signups:1200,Paid:120" --max-drop 90
    python3 scripts/funnel_drop_off_analyzer.py assets/flawed_funnel.json --format json
"""

import argparse
import math
import json
import sys


class InputError(Exception):
    pass


def parse_stages_string(s):
    stages = []
    for pair in s.split(","):
        pair = pair.strip()
        if ":" not in pair:
            raise InputError(f"invalid stage '{pair}': use Name:Count")
        name, count = pair.rsplit(":", 1)
        stages.append({"name": name, "count": count})
    return stages


def normalize(raw):
    if isinstance(raw, dict):
        raw = raw.get("stages", raw.get("funnel"))
    if not isinstance(raw, list):
        raise InputError("expected a list of {name, count} stages")
    stages = []
    for i, st in enumerate(raw):
        if not isinstance(st, dict) or "count" not in st:
            raise InputError(f"stage {i + 1} must be an object with name and count: {st!r}")
        name = str(st.get("name", st.get("stage", f"stage {i + 1}"))).strip() or f"stage {i + 1}"
        try:
            count = float(str(st["count"]).replace(",", "").strip())
        except ValueError:
            raise InputError(f"stage '{name}': count {st['count']!r} is not a number")
        if not math.isfinite(count):
            raise InputError(f"stage '{name}': count {st['count']!r} is not a finite number")
        if count < 0 or count != int(count):
            raise InputError(f"stage '{name}': count must be a non-negative whole number, got {st['count']!r}")
        stages.append({"name": name, "count": int(count)})
    if len(stages) < 2:
        raise InputError("need at least 2 stages")
    return stages


def analyze(stages, max_drop):
    rows, findings = [], []
    entry = stages[0]["count"]
    if entry == 0:
        raise InputError(f"first stage '{stages[0]['name']}' has count 0: nothing entered the funnel")
    for i, st in enumerate(stages):
        row = {"stage": st["name"], "count": st["count"],
               "cumulative_pct": round(st["count"] / entry * 100, 2)}
        if i:
            prev = stages[i - 1]
            row["from_stage"] = prev["name"]
            if prev["count"] == 0:
                row["conversion_pct"] = None
                findings.append({"severity": "error", "stage": f"{prev['name']} -> {st['name']}",
                                 "evidence": f"{prev['name']}=0, {st['name']}={st['count']}",
                                 "rule": "stage has no users, so the next stage cannot be measured",
                                 "fix": f"check that {prev['name']} is tracked; a zero here usually means a broken event"})
            else:
                conv = st["count"] / prev["count"] * 100
                row["conversion_pct"] = round(conv, 2)
                row["drop_off_count"] = prev["count"] - st["count"]
                row["drop_off_pct"] = round(100 - conv, 2)
                if st["count"] > prev["count"]:
                    findings.append({"severity": "error", "stage": f"{prev['name']} -> {st['name']}",
                                     "evidence": f"{prev['name']}={prev['count']:,} but {st['name']}={st['count']:,} ({conv:.0f}%)",
                                     "rule": "a later stage cannot exceed the stage before it",
                                     "fix": f"check event definitions: is {st['name']} counted per user and "
                                            f"{prev['name']} per session, or does {st['name']} fire without {prev['name']}?"})
                elif 100 - conv > max_drop:
                    target = 100 - max_drop
                    gain = int(prev["count"] * target / 100) - st["count"]
                    downstream = stages[-1]["count"] / st["count"] if st["count"] else 0
                    findings.append({"severity": "warning", "stage": f"{prev['name']} -> {st['name']}",
                                     "evidence": f"{prev['count']:,} -> {st['count']:,} ({100 - conv:.1f}% drop, threshold {max_drop:g}%)",
                                     "rule": f"drop-off above {max_drop:g}% (internal heuristic, set with --max-drop)",
                                     "fix": f"inspect the {st['name']} step (form length, errors, load time) and its tracking; "
                                            f"reaching {target:g}% conversion here adds {gain:,} users at this stage"
                                            + (f" and about {int(gain * downstream):,} at {stages[-1]['name']} if later rates hold"
                                               if st is not stages[-1] and downstream else ""),
                                     "extra_users_at_stage": gain})
        rows.append(row)
    return rows, findings


def render_text(res):
    lines = [f"Read: {len(res['stages'])} stages, entry {res['entry_count']:,}, final {res['final_count']:,} "
             f"(overall {res['overall_conversion_pct']:.2f}%)", "",
             f"{'Stage':<24}{'Count':>10}{'Conv':>9}{'Drop':>9}{'Cum':>8}"]
    for r in res["stages"]:
        conv = "entry" if "from_stage" not in r else ("n/a" if r["conversion_pct"] is None else f"{r['conversion_pct']:.1f}%")
        drop = "-" if r.get("drop_off_pct") is None else f"{r['drop_off_pct']:.1f}%"
        lines.append(f"{r['stage'][:23]:<24}{r['count']:>10,}{conv:>9}{drop:>9}{r['cumulative_pct']:>7.1f}%")
    if res["findings"]:
        lines.append("")
        for f in res["findings"]:
            lines.append(f"{f['severity'].upper()} {f['stage']}: {f['evidence']}")
            lines.append(f"    rule: {f['rule']}")
            lines.append(f"    fix:  {f['fix']}")
    lines += ["", res["verdict"]]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="Analyze conversion funnel drop-off from stage counts")
    ap.add_argument("input", nargs="?", help="JSON file with [{name, count}, ...]")
    ap.add_argument("--stages", help='inline stages: "Visitors:10000,Signups:1200,Paid:120"')
    ap.add_argument("--max-drop", type=float, default=70.0,
                    help="flag a stage whose drop-off exceeds this percent (default 70, heuristic)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", dest="json_alias", help="alias for --format json")
    args = ap.parse_args()
    fmt = "json" if args.json_alias else args.format
    try:
        if not 0 <= args.max_drop < 100:
            raise InputError("--max-drop must be between 0 and 100")
        if args.stages:
            raw = parse_stages_string(args.stages)
        elif args.input:
            try:
                with open(args.input, "r", encoding="utf-8") as f:
                    raw = json.load(f)
            except FileNotFoundError:
                raise InputError(f"file not found: {args.input}")
            except (json.JSONDecodeError, UnicodeDecodeError, OSError) as e:
                raise InputError(f"cannot read {args.input} as JSON: {e}")
        else:
            raise InputError("give a JSON file or --stages")
        stages = normalize(raw)
        rows, findings = analyze(stages, args.max_drop)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    entry, final = stages[0]["count"], stages[-1]["count"]
    verdict = f"FIX {len(findings)} issue(s)" if findings else "PASS"
    res = {"verdict": verdict, "entry_count": entry, "final_count": final,
           "overall_conversion_pct": round(final / entry * 100, 2), "max_drop_pct": args.max_drop,
           "stages": rows, "findings": findings}
    print(json.dumps(res, indent=2) if fmt == "json" else render_text(res))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
