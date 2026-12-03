#!/usr/bin/env python3
"""Score customer health from a CSV or JSON export.

Three dimensions (product, relationship, outcomes), each field scored 0-10 by
the user. Fields that are blank or unparsable are reported as missing and are
left out of the average; a dimension with no data is left out and the weights
of the remaining dimensions are renormalised. A customer with too little data
is reported as INSUFFICIENT DATA, never scored.

Weights (40/30/30) and the 80/60 thresholds are an internal heuristic, not a
benchmark: calibrate them against your own renewal outcomes.

Usage:
    python3 scripts/health_scorer.py assets/sample_customers.csv
    python3 scripts/health_scorer.py customers.json --format json --weights 40,30,30

Exit codes: 0 all customers green/yellow, 1 any red or insufficient data,
2 unusable input.
"""

import argparse
import csv
import json
import os
import sys

DIMENSIONS = {
    "product": ["login_frequency", "feature_adoption", "active_users_ratio", "support_tickets_inverse"],
    "relationship": ["executive_engagement", "meeting_attendance", "nps_score", "response_time"],
    "outcomes": ["goals_achieved", "roi_demonstrated", "business_impact"],
}
ALL_FIELDS = [f for fs in DIMENSIONS.values() for f in fs]
GREEN, YELLOW = 80, 60  # heuristic thresholds
MIN_FIELDS = 6  # of 11; below this a score would be noise

# (field, threshold, finding, fix)
RISK_RULES = [
    ("support_tickets_inverse", 4, "High support ticket volume",
     "Review open tickets with Support and agree a resolution date with the customer."),
    ("active_users_ratio", 5, "Low user adoption vs. licensed seats",
     "Run the Low Adoption playbook: pull usage by feature, train the idle teams."),
    ("executive_engagement", 4, "Weak executive engagement",
     "Request an executive sponsor meeting within 14 days; bring a value recap."),
    ("nps_score", 5, "Low NPS / negative sentiment",
     "Call the respondent within 48 hours and log the root cause."),
    ("goals_achieved", 4, "Goals not being achieved",
     "Re-baseline the success plan with the customer and agree 2 measurable goals."),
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


def read_score(row, field):
    """Return (value, problem). value None means missing."""
    raw = row.get(field)
    if raw is None or str(raw).strip() == "":
        return None, None
    try:
        v = float(str(raw).strip())
    except ValueError:
        return None, f"{field}={raw!r} is not a number"
    if not 0 <= v <= 10:
        return None, f"{field}={raw!r} is outside 0-10"
    return v, None


def score_customer(row, weights):
    name = row.get("customer_name") or row.get("name") or row.get("account") or "(unnamed)"
    values, problems, missing = {}, [], []
    for f in ALL_FIELDS:
        v, p = read_score(row, f)
        if p:
            problems.append(p)
        if v is None:
            missing.append(f)
        else:
            values[f] = v
    dims, used_w = {}, 0.0
    for d, fields in DIMENSIONS.items():
        got = [values[f] for f in fields if f in values]
        if got:
            dims[d] = round(sum(got) / len(got), 2)
            used_w += weights[d]
    res = {
        "customer_name": name,
        "arr": row.get("arr") or row.get("revenue") or None,
        "renewal_date": row.get("renewal_date") or None,
        "fields_read": len(values),
        "fields_missing": missing,
        "unparsable": problems,
        "dimensions": dims,
        "findings": [],
    }
    if len(values) < MIN_FIELDS or used_w == 0:
        res.update(status="insufficient", health_score=None)
        res["findings"].append({
            "rule": f"fewer than {MIN_FIELDS} of {len(ALL_FIELDS)} score fields present (internal heuristic)",
            "quote": f"{len(values)} fields read",
            "fix": "Add these columns (0-10 each): " + ", ".join(missing[:6]) + (" ..." if len(missing) > 6 else ""),
        })
        return res
    total = sum(dims[d] * weights[d] for d in dims) / used_w
    score = round(total * 10, 1)
    res["health_score"] = score
    res["status"] = "green" if score >= GREEN else "yellow" if score >= YELLOW else "red"
    res["weights_used"] = {d: round(weights[d] / used_w, 3) for d in dims}
    for field, thr, text, fix in RISK_RULES:
        if field in values and values[field] < thr:
            res["findings"].append({"rule": f"{field} < {thr} (internal heuristic)",
                                    "quote": f"{field}={values[field]:g}", "finding": text, "fix": fix})
    if res["status"] != "green":
        weak = sorted(dims, key=dims.get)[0]
        res["findings"].append({
            "rule": f"score {score} below {GREEN} (internal heuristic threshold)",
            "quote": f"weakest dimension: {weak}={dims[weak]:g}/10",
            "finding": "Health below green",
            "fix": f"Raise {weak}: pick its lowest field and set an owner and date this week.",
        })
    return res


def next_actions(results):
    acts = []
    order = {"red": 0, "insufficient": 1, "yellow": 2, "green": 3}
    for r in sorted(results, key=lambda r: (order[r["status"]], r["health_score"] or 0)):
        if r["status"] == "red":
            acts.append(f"Open the risk playbook for {r['customer_name']} (score {r['health_score']}); escalate within 48 hours.")
        elif r["status"] == "insufficient":
            acts.append(f"Collect missing fields for {r['customer_name']} before relying on a score.")
        elif r["status"] == "yellow":
            acts.append(f"Add a touchpoint for {r['customer_name']} (score {r['health_score']}) and fix its weakest dimension.")
    return acts[:3]


def render_text(results, read_info):
    L = [f"Read {read_info['rows']} customer(s); {read_info['scored']} scored, {read_info['insufficient']} with insufficient data.", ""]
    for r in results:
        s = "n/a" if r["health_score"] is None else f"{r['health_score']}/100"
        L.append(f"[{r['status'].upper()}] {r['customer_name']}  score {s}  (fields read {r['fields_read']}/{len(ALL_FIELDS)})")
        if r["dimensions"]:
            L.append("    " + "  ".join(f"{d}={v:g}" for d, v in r["dimensions"].items()))
        if r["unparsable"]:
            L.append("    ignored: " + "; ".join(r["unparsable"]))
        for f in r["findings"]:
            L.append(f"    - {f.get('finding', 'Insufficient data')}: {f['quote']} ({f['rule']})")
            L.append(f"      Fix: {f['fix']}")
    acts = next_actions(results)
    if acts:
        L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(acts, 1)]
    bad = [r for r in results if r["status"] in ("red", "insufficient")]
    L.append("")
    L.append(f"FIX {len(bad)} account(s)" if bad else "PASS: no red accounts")
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="Score customer health from usage, relationship and outcome data.")
    p.add_argument("input", nargs="?", help="CSV or JSON file of customers")
    p.add_argument("--input", "--data", dest="input_opt", help="same as the positional argument")
    p.add_argument("--weights", default="40,30,30", help="product,relationship,outcomes (default 40,30,30)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    fmt = "json" if a.json else a.format
    path = a.input_opt or a.input
    try:
        if not path:
            raise InputError("no input file given")
        try:
            w = [float(x) for x in a.weights.split(",")]
        except ValueError:
            raise InputError("--weights must be three numbers like 40,30,30")
        if len(w) != 3 or any(x < 0 for x in w) or sum(w) <= 0:
            raise InputError("--weights needs three non-negative numbers with a positive sum")
        weights = dict(zip(DIMENSIONS, [x / sum(w) for x in w]))
        rows = load_rows(path)
        results = [score_customer(r, weights) for r in rows]
        if all(r["fields_read"] == 0 for r in results):
            raise InputError("no recognised score columns found; expected: " + ", ".join(ALL_FIELDS))
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    info = {"rows": len(results), "scored": sum(r["status"] != "insufficient" for r in results),
            "insufficient": sum(r["status"] == "insufficient" for r in results)}
    bad = [r for r in results if r["status"] in ("red", "insufficient")]
    if fmt == "json":
        print(json.dumps({"verdict": "FIX" if bad else "PASS", "read": info, "results": results,
                          "next_actions": next_actions(results)}, indent=2))
    else:
        print(render_text(results, info))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
