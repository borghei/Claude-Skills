#!/usr/bin/env python3
"""Draft a quarterly business review (QBR) per customer from a CSV or JSON export.

Everything in the draft comes from the columns you supply. Nothing is invented:
a section with no data is listed under "Gaps to fill before the meeting" with
the column that would fill it, and the run exits 1.

Usage:
    python3 scripts/qbr_generator.py assets/sample_qbr.json --quarter Q4-2026
    python3 scripts/qbr_generator.py customers.csv --format json --today 2026-12-01

Exit codes: 0 every QBR has achievements, metrics and next-quarter goals,
1 at least one QBR has gaps, 2 unusable input.
"""

import argparse
import csv
import json
import os
import re
import sys
from datetime import datetime

METRICS = [
    ("active_users", "Active Users", ""), ("licensed_seats", "Licensed Seats", ""),
    ("login_frequency", "Avg Logins / Week", ""), ("feature_adoption", "Feature Adoption Score", "/10"),
    ("nps_score", "NPS Score", ""), ("support_tickets", "Support Tickets (Quarter)", ""),
    ("time_saved_hours", "Hours Saved", ""), ("roi", "ROI Achieved", ""),
]


class InputError(Exception):
    pass


def load_rows(path):
    if not os.path.isfile(path):
        raise InputError(f"file not found: {path}")
    ext = os.path.splitext(path)[1].lower()
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            if ext == ".json":
                data = json.load(f)
                if isinstance(data, dict):
                    data = data.get("customers", [data])
            elif ext == ".csv":
                data = list(csv.DictReader(f))
            else:
                raise InputError(f"unsupported file type '{ext}' (use .csv or .json)")
    except (json.JSONDecodeError, UnicodeDecodeError, csv.Error) as e:
        raise InputError(f"cannot parse {path}: {e}")
    if not isinstance(data, list) or not data or not all(isinstance(r, dict) for r in data):
        raise InputError(f"{path} holds no customer records (expected a non-empty list of objects/rows)")
    return data


def num(v):
    try:
        return float(str(v).replace("$", "").replace(",", "").replace("%", "").strip())
    except ValueError:
        return None


def items(row, keys):
    out = []
    for k in keys:
        v = row.get(k)
        if not v:
            continue
        if isinstance(v, list):
            out += [str(x) for x in v if str(x).strip()]
        else:
            out += [x.strip() for x in str(v).split(";") if x.strip()]
    return out


def present(row, *keys):
    for k in keys:
        v = row.get(k)
        if v is not None and str(v).strip() != "":
            return str(v).strip()
    return None


def build(row, quarter, today):
    name = present(row, "customer_name", "name", "account")
    gaps = []
    if not name:
        gaps.append({"section": "Customer name", "fix": "Add a customer_name column."})
    achievements = [{"text": t, "derived": False} for t in items(row, ["achievement_1", "achievement_2", "achievement_3", "achievements"])]
    active, lic = num(row.get("active_users")), num(row.get("licensed_seats"))
    if not achievements:
        if active and lic:
            achievements.append({"text": f"{active / lic * 100:.1f}% seat adoption ({active:g} of {lic:g} seats active)", "derived": True})
        roi = present(row, "roi_achieved", "roi")
        if roi:
            achievements.append({"text": f"ROI reported: {roi}", "derived": True})
        hrs = present(row, "time_saved_hours", "hours_saved")
        if hrs:
            achievements.append({"text": f"{hrs} hours saved", "derived": True})
    if not achievements:
        gaps.append({"section": "Achievements", "fix": "Add an achievements column (separate items with ';') or active_users + licensed_seats."})
    metrics = []
    for f, label, suf in METRICS:
        v = present(row, f)
        if v:
            metrics.append({"metric": label, "actual": v + suf, "target": present(row, f + "_target") or "not given",
                            "trend": present(row, f + "_trend") or "not given"})
    if not metrics:
        gaps.append({"section": "Key metrics", "fix": "Add at least one of: " + ", ".join(m[0] for m in METRICS)})
    goals = items(row, ["goal_1", "goal_2", "goal_3", "next_quarter_goals"])
    if not goals:
        gaps.append({"section": "Next quarter goals", "fix": "Add goal_1..goal_3 or next_quarter_goals with a metric and target in each, e.g. 'Raise seat adoption from 72% to 85% by end of Q1'."})
    value = []
    if present(row, "time_saved_hours"):
        value.append(f"Time saved: {present(row, 'time_saved_hours')} hours")
    if present(row, "cost_reduction"):
        value.append(f"Cost reduction: {present(row, 'cost_reduction')}")
    if present(row, "business_impact", "impact"):
        value.append(f"Business impact: {present(row, 'business_impact', 'impact')}")
    hs = num(row.get("health_score"))
    health = None
    if hs is not None:
        health = {"score": hs, "status": "Healthy" if hs >= 80 else "Needs attention" if hs >= 60 else "At risk"}
    return {
        "customer_name": name or "(unnamed)", "quarter": quarter, "prepared": f"{today:%Y-%m-%d}",
        "csm": present(row, "csm", "account_manager"), "arr": present(row, "arr", "revenue"),
        "customer_since": present(row, "customer_since", "start_date"),
        "active_users": active, "licensed_seats": lic, "health": health,
        "achievements": achievements, "metrics": metrics, "value_delivered": value,
        "next_quarter_goals": goals, "risks": items(row, ["risk_1", "risk_2", "risks"]), "gaps": gaps,
    }


def markdown(q):
    ns = "not provided"
    L = [f"# Quarterly Business Review: {q['customer_name']}", "",
         f"**Quarter:** {q['quarter']}  |  **Prepared:** {q['prepared']}  |  **CSM:** {q['csm'] or ns}", "",
         "## Partnership Summary",
         f"- Customer since: {q['customer_since'] or ns}", f"- Current ARR: {q['arr'] or ns}"]
    if q["active_users"] is not None or q["licensed_seats"] is not None:
        a = f"{q['active_users']:g}" if q["active_users"] is not None else ns
        s = f"{q['licensed_seats']:g}" if q["licensed_seats"] is not None else ns
        L.append(f"- Users: {a} active / {s} licensed")
    L.append("- Health score: " + (f"{q['health']['score']:g}/100 ({q['health']['status']})" if q["health"] else ns))
    L += ["", "## Quarter in Review", "", "### Achievements"]
    L += [f"- {a['text']}" + (" (derived from your metrics)" if a["derived"] else "") for a in q["achievements"]] or ["- none provided"]
    if q["metrics"]:
        L += ["", "### Key Metrics", "| Metric | Actual | Target | Trend |", "|---|---|---|---|"]
        L += [f"| {m['metric']} | {m['actual']} | {m['target']} | {m['trend']} |" for m in q["metrics"]]
    if q["value_delivered"]:
        L += ["", "## Value Delivered"] + [f"- {v}" for v in q["value_delivered"]]
    L += ["", "## Next Quarter Goals"]
    L += [f"{i}. {g}" for i, g in enumerate(q["next_quarter_goals"], 1)] or ["_none provided_"]
    if q["risks"]:
        L += ["", "## Risks & Concerns"] + [f"- {r}" for r in q["risks"]]
    if q["gaps"]:
        L += ["", "## Gaps to fill before the meeting"] + [f"- {g['section']}: {g['fix']}" for g in q["gaps"]]
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="Draft a QBR per customer from supplied data.")
    p.add_argument("input", nargs="?", help="CSV or JSON file of customers")
    p.add_argument("--input", "--data", dest="input_opt", help="same as the positional argument")
    p.add_argument("--quarter", help="label like Q4-2026 (default: from --today)")
    p.add_argument("--today", help="as-of date YYYY-MM-DD (default: today)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    fmt = "json" if a.json else a.format
    path = a.input_opt or a.input
    try:
        if not path:
            raise InputError("no input file given")
        today = datetime.now()
        if a.today:
            try:
                today = datetime.strptime(a.today, "%Y-%m-%d")
            except ValueError:
                raise InputError("--today must be YYYY-MM-DD")
        quarter = a.quarter or f"Q{(today.month - 1) // 3 + 1}-{today.year}"
        if not re.fullmatch(r"Q[1-4]-\d{4}", quarter):
            raise InputError("--quarter must look like Q4-2026")
        rows = load_rows(path)
        if not any(present(r, "customer_name", "name", "account") or any(present(r, m[0]) for m in METRICS) for r in rows):
            raise InputError("no recognised customer columns found (customer_name, active_users, goal_1, ...)")
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    qbrs = [build(r, quarter, today) for r in rows]
    ngap = sum(1 for q in qbrs if q["gaps"])
    if fmt == "json":
        print(json.dumps({"verdict": "FIX" if ngap else "PASS", "quarter": quarter, "qbrs": qbrs,
                          "markdown": [markdown(q) for q in qbrs]}, indent=2))
    else:
        print(f"Read {len(qbrs)} customer(s) for {quarter}.\n")
        print("\n\n---\n\n".join(markdown(q) for q in qbrs))
        print(f"\n\nFIX {ngap} QBR(s) with gaps" if ngap else "\n\nPASS: all QBRs complete")
    return 1 if ngap else 0


if __name__ == "__main__":
    sys.exit(main())
