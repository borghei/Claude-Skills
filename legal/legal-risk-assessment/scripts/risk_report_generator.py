#!/usr/bin/env python3
"""
Legal Risk Report Generator

Turns a risk register JSON file (same format as risk_scorer.py --input) into a
markdown assessment memo: risk matrix, distribution, category breakdown, top
risks, actions for ORANGE/RED risks, monitoring plan and escalation summary.
Every risk is validated first; nothing is defaulted.

Usage:
    python3 risk_report_generator.py --input risk_register.json
    python3 risk_report_generator.py --input risk_register.json --output memo.md
    python3 risk_report_generator.py --input risk_register.json --format json

Exit codes: 0 no ORANGE/RED risk, 1 at least one ORANGE/RED risk (memo still printed),
2 unusable input (one-line message on stderr).
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from risk_scorer import InputError, load_risks, score_risk

MONITORING: Dict[str, str] = {
    "GREEN": "Quarterly review", "YELLOW": "Monthly review",
    "ORANGE": "Bi-weekly review", "RED": "Weekly review (daily during active response)",
}
LEVELS = ("RED", "ORANGE", "YELLOW", "GREEN")


def enrich(risks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    for r in risks:
        s = score_risk(r)
        s["monitoring"] = MONITORING[s["level"]]
        out.append(s)
    out.sort(key=lambda r: r["score"], reverse=True)
    return out


def build_matrix(risks: List[Dict[str, Any]]) -> str:
    counts: Dict[tuple, int] = {}
    for r in risks:
        k = (r["severity"], r["likelihood"])
        counts[k] = counts.get(k, 0) + 1
    from risk_scorer import get_risk_level
    lines = ["```", "         L=1    L=2    L=3    L=4    L=5"]
    for sev in range(5, 0, -1):
        row = []
        for lik in range(1, 6):
            n = counts.get((sev, lik), 0)
            cell = f"{n}x" if n else f" {get_risk_level(sev * lik)[0]}"
            row.append(f"{sev * lik:>2d}({cell})")
        lines.append(f"  S={sev}  {'  '.join(row)}")
    lines += ["  Legend: G=GREEN Y=YELLOW O=ORANGE R=RED  Nx=risk count", "```"]
    return "\n".join(lines)


def build_distribution(risks: List[Dict[str, Any]]) -> str:
    dist = {lv: 0 for lv in LEVELS}
    for r in risks:
        dist[r["level"]] += 1
    total = len(risks)
    lines = ["| Level | Count | Percentage |", "|-------|-------|------------|"]
    for lv in LEVELS:
        lines.append(f"| {lv} | {dist[lv]} | {round(100 * dist[lv] / total, 1)}% |")
    lines.append(f"| **Total** | **{total}** | **100%** |")
    return "\n".join(lines)


def build_top_risks(risks: List[Dict[str, Any]], limit: int = 10) -> str:
    lines = ["| # | Score | Level | Category | Description |", "|---|-------|-------|----------|-------------|"]
    for i, r in enumerate(risks[:limit], 1):
        d = r["description"].replace("|", "/")
        lines.append(f"| {i} | {r['score']} | {r['level']} | {r['category']} | {d} |")
    return "\n".join(lines)


def build_category_summary(risks: List[Dict[str, Any]]) -> str:
    cats: Dict[str, List[int]] = {}
    for r in risks:
        cats.setdefault(r["category"], []).append(r["score"])
    lines = ["| Category | Count | Avg Score | Max Score |", "|----------|-------|-----------|-----------|"]
    for c, sc in sorted(cats.items(), key=lambda x: max(x[1]), reverse=True):
        lines.append(f"| {c} | {len(sc)} | {round(sum(sc) / len(sc), 1)} | {max(sc)} |")
    return "\n".join(lines)


def build_monitoring_plan() -> str:
    return "\n".join([
        "| Risk Level | Review Frequency | Suggested Owner | Reporting |",
        "|------------|-----------------|-----------------|-----------|",
        "| RED | Weekly (daily during active response) | General Counsel / outside counsel | Board + executive team |",
        "| ORANGE | Bi-weekly | Senior counsel | Legal leadership |",
        "| YELLOW | Monthly | Assigned risk owner | Legal team |",
        "| GREEN | Quarterly | Legal operations | Internal log |",
    ])


def generate_memo(risks: List[Dict[str, Any]]) -> str:
    now = datetime.now().strftime("%Y-%m-%d")
    e = enrich(risks)
    scores = [r["score"] for r in e]
    red = sum(r["level"] == "RED" for r in e)
    orange = sum(r["level"] == "ORANGE" for r in e)
    s: List[str] = ["# Legal Risk Assessment Memo\n", f"**Date:** {now}  ", f"**Total Risks:** {len(e)}  ",
                    f"**Average Score:** {round(sum(scores) / len(scores), 1)}  ", f"**Highest Score:** {max(scores)}  ", "",
                    "## 1. Executive Summary\n"]
    if red:
        s.append(f"**CRITICAL:** {red} RED-level risk(s) require immediate escalation and response team activation.\n")
    if orange:
        s.append(f"**ATTENTION:** {orange} ORANGE-level risk(s) require senior counsel review and contingency planning.\n")
    if not red and not orange:
        s.append("No RED or ORANGE risks in this register.\n")
    s += ["## 2. Risk Matrix\n", build_matrix(e), "", "## 3. Risk Distribution\n", build_distribution(e), "",
          "## 4. Category Breakdown\n", build_category_summary(e), "", "## 5. Top Risks\n", build_top_risks(e), "",
          "## 6. Recommended Actions\n"]
    flagged = [r for r in e if r["level"] in ("RED", "ORANGE")]
    if not flagged:
        s.append("No ORANGE or RED risks; apply the monitoring plan below.\n")
    for i, r in enumerate(flagged, 1):
        s += [f"### Risk {i}: {r['description']}", f"- **Score:** {r['score']} ({r['level']})",
              f"- **Category:** {r['category']}"]
        if r.get("override"):
            s.append(f"- **Override:** {r['override']}")
        s += [f"- **Action:** {r['recommended_action']}", f"- **Monitoring:** {r['monitoring']}", ""]
    s += ["## 7. Monitoring Plan\n", build_monitoring_plan(), "", "## 8. Escalation Summary\n"]
    if red:
        s.append("- **Outside counsel engagement:** required for RED-level risks")
    if orange:
        s.append("- **Senior counsel review:** required for ORANGE-level risks")
    s.append(f"- **Next review date:** within {'1 week' if red else '2 weeks' if orange else '1 month'} (suggested cadence)")
    s += ["", "---", "*Informational only; not legal advice.*"]
    return "\n".join(s)


def metadata(risks: List[Dict[str, Any]]) -> Dict[str, Any]:
    e = enrich(risks)
    dist = {lv: 0 for lv in LEVELS}
    for r in e:
        dist[r["level"]] += 1
    scores = [r["score"] for r in e]
    return {"generated": datetime.now().isoformat(), "total_risks": len(e), "distribution": dist,
            "average_score": round(sum(scores) / len(scores), 1), "max_score": max(scores),
            "requires_escalation": dist["RED"] > 0, "risks": e}


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Legal Risk Report Generator — markdown memo from a risk register. "
                    "Exit 0 = no ORANGE/RED risk, 1 = ORANGE/RED present, 2 = unusable input.")
    ap.add_argument("--input", required=True, help="Path to risk register JSON file")
    ap.add_argument("--output", type=str, help="Save the markdown memo to this file")
    ap.add_argument("--format", choices=["text", "json"], default="text", help="text = markdown memo, json = metadata (default text)")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    args = ap.parse_args()
    try:
        risks = load_risks(args.input)
        meta = metadata(risks)
        if args.json or args.format == "json":
            print(json.dumps(meta, indent=2))
        else:
            memo = generate_memo(risks)
            if args.output:
                try:
                    Path(args.output).write_text(memo, encoding="utf-8")
                except OSError as exc:
                    raise InputError(f"cannot write {args.output}: {exc.__class__.__name__}")
                print(f"Memo written to {args.output}")
            else:
                print(memo)
        d = meta["distribution"]
        return 1 if d["RED"] or d["ORANGE"] else 0
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
