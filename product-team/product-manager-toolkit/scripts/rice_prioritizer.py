#!/usr/bin/env python3
"""
rice_prioritizer.py - RICE-score a feature list, flag suspicious inputs, and pack a capacity roadmap.

RICE = (Reach x Impact x Confidence) / Effort
    reach       people or accounts affected per quarter (number)
    impact      massive 3 | high 2 | medium 1 | low 0.5 | minimal 0.25   (label or number)
    confidence  high 100% | medium 80% | low 50%   (label, percent like 80 / 80%, or fraction 0.8)
    effort      person-months (number) or xs 1 | s 3 | m 5 | l 8 | xl 13

Usage:
    python3 rice_prioritizer.py features.csv
    python3 rice_prioritizer.py features.csv --capacity 20 --format json
    python3 rice_prioritizer.py features.csv --format csv --output ranked.csv
    python3 rice_prioritizer.py sample                      # print a sample CSV to stdout
    python3 rice_prioritizer.py sample --output features.csv

Input: CSV or JSON (list of objects). Columns: name (or feature), reach, impact, confidence, effort;
optional evidence (what the confidence rests on: "5 interviews", "A/B test"), description.

Findings (exit 1) flag inputs that make a score untrustworthy: confidence 100% with no evidence,
effort 0, reach 0, duplicate names, every feature rated massive/high impact, identical confidence on
every row, and features larger than the quarterly capacity.

--output writes the result (or the sample) to that path; nothing is ever written without it.
Legacy: --output text|json|csv is still accepted as a format alias.

Exit codes: 0 ranked with no findings, 1 ranked with findings, 2 unusable input (missing or empty
file, missing column, unknown label, non-numeric or negative value).
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from pathlib import Path

IMPACT = {"massive": 3.0, "high": 2.0, "medium": 1.0, "low": 0.5, "minimal": 0.25}
CONFIDENCE = {"high": 100.0, "medium": 80.0, "low": 50.0}
EFFORT = {"xs": 1.0, "s": 3.0, "m": 5.0, "l": 8.0, "xl": 13.0}
REQUIRED = ("reach", "impact", "confidence", "effort")

SAMPLE_CSV = """name,reach,impact,confidence,effort,evidence,description
Onboarding checklist,20000,massive,80,s,"12 interviews; funnel shows 41% drop at step 2",Guide new users through setup
Search improvements,15000,high,80,m,"Support tickets: 210 search complaints in Q3",Better ranking and filters
Social login,12000,high,50,m,,Sign in with an existing account
Push notifications,10000,medium,50,m,,Mobile reminders for due tasks
Dark mode,8000,low,80,s,"Survey: 18% asked for it",Theme toggle
Analytics dashboard,6000,high,80,l,"6 customer calls",Advanced usage reports
Export to PDF,3000,medium,100,xs,"Shipped behind a flag to 5% of users; 22% used it",Export reports as PDF
"""


class InputError(Exception):
    pass


def parse_number(raw, field, row_no, name):
    try:
        return float(str(raw).replace(",", "").replace("%", "").strip())
    except ValueError:
        raise InputError(f"row {row_no} ('{name}'): {field} '{raw}' is not a number or known label")


def parse_row(r: dict, row_no: int) -> dict:
    r = {str(k).strip().lower(): ("" if v is None else str(v).strip()) for k, v in r.items()}
    name = r.get("name") or r.get("feature") or r.get("title")
    if not name:
        raise InputError(f"row {row_no}: missing name (column 'name' or 'feature')")
    for f in REQUIRED:
        if not r.get(f):
            raise InputError(f"row {row_no} ('{name}'): missing {f}")
    reach = parse_number(r["reach"], "reach", row_no, name)
    imp_raw = r["impact"].lower()
    impact = IMPACT[imp_raw] if imp_raw in IMPACT else parse_number(imp_raw, "impact", row_no, name)
    if impact not in IMPACT.values():
        raise InputError(f"row {row_no} ('{name}'): impact {r['impact']} is not on the scale 3, 2, 1, 0.5, 0.25 "
                         "(massive, high, medium, low, minimal)")
    conf_raw = r["confidence"].lower()
    if conf_raw in CONFIDENCE:
        confidence = CONFIDENCE[conf_raw]
    else:
        confidence = parse_number(conf_raw, "confidence", row_no, name)
        if confidence <= 1 and "%" not in conf_raw:
            confidence *= 100  # fraction like 0.8
    if not 0 < confidence <= 100:
        raise InputError(f"row {row_no} ('{name}'): confidence {r['confidence']} must be between 0 and 100%")
    eff_raw = r["effort"].lower()
    effort = EFFORT[eff_raw] if eff_raw in EFFORT else parse_number(eff_raw, "effort", row_no, name)
    if reach < 0 or effort < 0:
        raise InputError(f"row {row_no} ('{name}'): reach and effort cannot be negative")
    return {"row": row_no, "name": name, "reach": reach, "impact": impact, "impact_input": r["impact"],
            "confidence_pct": confidence, "confidence_input": r["confidence"], "effort": effort,
            "effort_input": r["effort"], "evidence": r.get("evidence", ""), "description": r.get("description", ""),
            "has_evidence_column": "evidence" in r}


def load(path: str) -> list[dict]:
    p = Path(path)
    if not p.is_file():
        raise InputError(f"file not found: {path}")
    try:
        text = p.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {path}: {exc}")
    if not text.strip():
        raise InputError(f"{path} is empty")
    if path.lower().endswith(".json"):
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise InputError(f"{path} is not valid JSON (line {exc.lineno}: {exc.msg})")
        if isinstance(data, dict):
            data = data.get("features")
        if not isinstance(data, list) or not all(isinstance(x, dict) for x in data):
            raise InputError("JSON input must be a list of feature objects (or {\"features\": [...]})")
        rows = data
    else:
        reader = csv.DictReader(io.StringIO(text))
        cols = {c.strip().lower() for c in (reader.fieldnames or [])}
        missing = [c for c in REQUIRED if c not in cols]
        if not ({"name", "feature", "title"} & cols):
            missing.insert(0, "name")
        if missing:
            raise InputError(f"missing column(s): {', '.join(missing)} (need name, reach, impact, confidence, effort)")
        rows = list(reader)
    if not rows:
        raise InputError("no features: the file has a header but no rows")
    return [parse_row(r, i) for i, r in enumerate(rows, 2 if not path.lower().endswith(".json") else 1)]


def score(features: list[dict]) -> None:
    for f in features:
        f["rice"] = round(f["reach"] * f["impact"] * f["confidence_pct"] / 100 / f["effort"], 1) if f["effort"] > 0 else None


def check(features: list[dict], capacity: float) -> list[dict]:
    findings = []

    def add(rule, f, quote, problem, fix):
        findings.append({"rule": rule, "feature": f["name"] if f else None, "quote": quote, "problem": problem, "fix": fix})

    for f in features:
        q = f"'{f['name']}': confidence {f['confidence_input']}"
        if f["confidence_pct"] >= 100 and not f["evidence"]:
            add("confidence_untested", f, q + (", evidence empty" if f["has_evidence_column"] else ", no evidence column"),
                "100% confidence with no evidence recorded: the score assumes certainty nobody has.",
                f"Set confidence to 50 (low) until it is tested, or fill evidence with what proves it. "
                f"Score at 50%: {round(f['reach'] * f['impact'] * 0.5 / f['effort'], 1) if f['effort'] else 'n/a'}.")
        if f["effort"] == 0:
            add("effort_zero", f, f"'{f['name']}': effort {f['effort_input']}",
                "Effort 0 makes RICE infinite; the feature is left unscored.",
                "Set effort to the real person-months; anything shippable takes at least 0.25 (one person-week).")
        if f["reach"] == 0:
            add("reach_zero", f, f"'{f['name']}': reach {f['reach']:g}",
                "Reach 0 scores 0 whatever the impact.",
                "Enter how many users or accounts this touches per quarter (from analytics), or drop the row.")
        if capacity and f["effort"] > capacity:
            add("over_capacity", f, f"'{f['name']}': effort {f['effort']:g} person-months vs capacity {capacity:g}",
                "Larger than a whole quarter of capacity, so it can never fit a quarter.",
                f"Split it into slices of at most {capacity:g} person-months and score each slice.")
    names = {}
    for f in features:
        names.setdefault(f["name"].lower(), []).append(f["row"])
    for n, rows in names.items():
        if len(rows) > 1:
            add("duplicate", None, f"'{n}' on rows {', '.join(map(str, rows))}", "Same feature listed twice; it takes capacity twice.",
                f"Merge rows {', '.join(map(str, rows))} into one with the combined reach.")
    if len(features) >= 4:
        big = [f for f in features if f["impact"] >= 2]
        if len(big) / len(features) > 0.6:
            add("impact_inflation", None, f"{len(big)} of {len(features)} features rated high or massive impact",
                "When most features are high impact, impact stops separating them (internal heuristic: >60%).",
                "Re-rate against one anchor: the single biggest item is 'massive'; at most a third may be 'high'.")
        confs = {f["confidence_pct"] for f in features}
        if len(confs) == 1:
            add("confidence_flat", None, f"every feature at confidence {features[0]['confidence_input']}",
                "Identical confidence on every row means it was not assessed per feature.",
                "Rate each: 100 only with test data, 80 with direct customer evidence, 50 for an untested idea.")
    return findings


def roadmap(ranked: list[dict], capacity: float) -> list[dict]:
    quarters, cur = [], {"quarter": 1, "features": [], "used": 0.0}
    for f in ranked:
        if f["rice"] is None:
            continue
        if cur["features"] and cur["used"] + f["effort"] > capacity:
            quarters.append(cur)
            cur = {"quarter": len(quarters) + 1, "features": [], "used": 0.0}
        cur["features"].append(f["name"])
        cur["used"] += f["effort"]
    if cur["features"]:
        quarters.append(cur)
    return quarters


def run(features: list[dict], capacity: float, source: str) -> dict:
    score(features)
    findings = check(features, capacity)
    ranked = sorted(features, key=lambda f: (f["rice"] is None, -(f["rice"] or 0), f["name"]))
    for i, f in enumerate(ranked, 1):
        f["rank"] = i if f["rice"] is not None else None
    quick = [f["name"] for f in ranked if f["impact"] >= 2 and 0 < f["effort"] <= 3]
    bets = [f["name"] for f in ranked if f["impact"] >= 2 and f["effort"] >= 8]
    return {
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
        "read": {"file": source, "features": len(features), "unscored": [f["name"] for f in ranked if f["rice"] is None]},
        "capacity_per_quarter": capacity,
        "ranked": [{k: f[k] for k in ("rank", "name", "rice", "reach", "impact", "confidence_pct", "effort", "evidence")} for f in ranked],
        "quick_wins": quick, "big_bets": bets,
        "roadmap": roadmap(ranked, capacity),
        "findings": findings,
        "next_actions": [f["fix"] for f in findings[:3]],
    }


def render_text(r: dict) -> str:
    out = [f"{r['verdict']}  RICE: {r['read']['features']} features from {r['read']['file']}, capacity {r['capacity_per_quarter']:g} person-months/quarter",
           "", "| Rank | Feature | RICE | Reach | Impact | Confidence | Effort (pm) | Evidence |",
           "|------|---------|------|-------|--------|------------|-------------|----------|"]
    for f in r["ranked"]:
        out.append(f"| {f['rank'] or '-'} | {f['name']} | {f['rice'] if f['rice'] is not None else 'unscored'} | {f['reach']:g} | "
                   f"{f['impact']:g} | {f['confidence_pct']:g}% | {f['effort']:g} | {f['evidence'] or 'none'} |")
    out.append("")
    out.append("Quick wins (impact >= 2, effort <= 3): " + (", ".join(r["quick_wins"]) or "none"))
    out.append("Big bets (impact >= 2, effort >= 8): " + (", ".join(r["big_bets"]) or "none"))
    out.append("")
    out.append("Roadmap:")
    for q in r["roadmap"]:
        out.append(f"  Q{q['quarter']} ({q['used']:g}/{r['capacity_per_quarter']:g} pm): " + ", ".join(q["features"]))
    if r["findings"]:
        out += ["", "Findings:"]
        for i, f in enumerate(r["findings"], 1):
            out.append(f"{i}. [{f['rule']}] {f['quote']}. {f['problem']} Fix: {f['fix']}")
    if r["next_actions"]:
        out += ["", "Next actions:"] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    return "\n".join(out)


def render_csv(r: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["rank", "name", "rice", "reach", "impact", "confidence_pct", "effort", "evidence"])
    for f in r["ranked"]:
        w.writerow([f["rank"] or "", f["name"], "" if f["rice"] is None else f["rice"], f["reach"], f["impact"],
                    f["confidence_pct"], f["effort"], f["evidence"]])
    return buf.getvalue()


def emit(text: str, output: str | None) -> None:
    if output:
        try:
            Path(output).write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")
        except OSError as exc:
            raise InputError(f"cannot write {output}: {exc}")
        print(f"Wrote {output}", file=sys.stderr)
    else:
        print(text, end="" if text.endswith("\n") else "\n")


def main() -> int:
    ap = argparse.ArgumentParser(description="RICE-score features from a CSV/JSON file, flag suspicious inputs, pack a roadmap.")
    ap.add_argument("input", help="features .csv or .json, or the word 'sample' to print a sample CSV")
    ap.add_argument("--capacity", type=float, default=10, help="person-months per quarter (default 10)")
    ap.add_argument("--format", choices=["text", "json", "csv"], default="text", help="output format (default text)")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--output", "-o", default=None, help="write the result (or the sample) to this path instead of stdout")
    args = ap.parse_args()
    fmt = "json" if args.json else args.format
    output = args.output
    if output in ("text", "json", "csv"):  # legacy: --output was the format
        fmt, output = output, None
    try:
        if args.input == "sample":
            emit(SAMPLE_CSV, output)
            return 0
        if args.capacity <= 0:
            raise InputError("--capacity must be greater than 0")
        result = run(load(args.input), args.capacity, args.input)
        text = json.dumps(result, indent=2) if fmt == "json" else render_csv(result) if fmt == "csv" else render_text(result)
        emit(text, output)
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
