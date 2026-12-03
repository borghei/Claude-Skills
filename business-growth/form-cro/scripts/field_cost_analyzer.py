#!/usr/bin/env python3
"""Field Cost Analyzer: estimate what each form field costs and which to cut.

Per-field drop percentages are an internal heuristic table (not measured data);
replace them with your own funnel data where you have it. Dollar figures are
only produced when you supply --monthly-visitors, --current-rate and
--value-per-lead; nothing is defaulted.

Usage:
    python3 field_cost_analyzer.py fields.json
    python3 field_cost_analyzer.py fields.json --monthly-visitors 5000 --current-rate 30 --value-per-lead 100 --format json

Input: {"fields": [{"label": "Phone", "type": "phone", "required": true}, ...]}
Exit codes: 0 nothing to cut, 1 fields to remove/review, 2 unusable input.
"""
import argparse
import json
import sys

FIELD_COSTS = {
    "email": (1, False), "first_name": (3, False), "last_name": (3, False), "full_name": (2, False),
    "phone": (8, False), "company": (4, True), "company_size": (4, True), "job_title": (4, True),
    "industry": (3, True), "message": (6, False), "textarea": (6, False), "budget": (10, False),
    "website": (3, True), "country": (2, True), "dropdown": (3, False), "checkbox": (1, False),
    "radio": (2, False), "custom": (4, False),
}
RECOVERY = 0.7  # share of removed-field drop assumed recovered (heuristic)


class Unusable(Exception):
    pass


def analyze(data, visitors, rate, value):
    if not isinstance(data, dict) or not isinstance(data.get("fields"), list) or not data["fields"]:
        raise Unusable('expected {"fields": [...]} with at least one field')
    rows, skipped = [], []
    for i, f in enumerate(data["fields"]):
        if not isinstance(f, dict) or not isinstance(f.get("type"), str):
            skipped.append(f"fields[{i}]")
            continue
        t = f["type"].lower()
        label = f.get("label", t)
        req = f.get("required", True)
        known = t in FIELD_COSTS
        drop, enrich = FIELD_COSTS.get(t, FIELD_COSTS["custom"])
        if not req:
            drop = max(1, drop // 2)
        if enrich and req:
            action, fix = "REMOVE", f'remove "{label}" and enrich it after submit, or set required=false'
        elif drop >= 8:
            action, fix = "REMOVE", f'remove "{label}" unless sales needs it within 24 hours; otherwise move it to step 2'
        elif drop >= 5:
            action, fix = "REVIEW", f'make "{label}" optional or justify it with the team that uses it'
        else:
            action, fix = "KEEP", ""
        rows.append({"field": label, "type": t, "required": req, "type_recognised": known,
                     "estimated_drop_pct": drop, "action": action, "fix": fix})
    if not rows:
        raise Unusable('no field has a string "type"')
    cut = [r for r in rows if r["action"] == "REMOVE"]
    removable = sum(r["estimated_drop_pct"] for r in cut)
    res = {
        "read": {"fields_parsed": len(rows), "fields_skipped": skipped,
                 "unrecognised_types": [r["type"] for r in rows if not r["type_recognised"]]},
        "basis": "drop percentages are an internal heuristic table, not measured data",
        "field_analysis": rows,
        "money": None,
    }
    if None not in (visitors, rate, value):
        cur = visitors * rate / 100.0
        proj_rate = min(95.0, rate + removable * RECOVERY)
        proj = visitors * proj_rate / 100.0
        for r in rows:
            r["monthly_dollar_impact"] = round(visitors * r["estimated_drop_pct"] / 100.0 * value, 2)
        res["money"] = {
            "current_monthly_leads": round(cur, 1), "current_monthly_value": round(cur * value, 2),
            "projected_rate_pct": round(proj_rate, 1),
            "monthly_value_gain": round((proj - cur) * value, 2),
            "annual_value_gain": round((proj - cur) * value * 12, 2),
            "assumption": f"{int(RECOVERY*100)}% of the drop from removed fields is recovered (heuristic)"}
    else:
        res["money_note"] = "dollar impact not computed: pass --monthly-visitors, --current-rate and --value-per-lead"
    flagged = [r for r in rows if r["action"] != "KEEP"]
    res["next_actions"] = [r["fix"] for r in sorted(flagged, key=lambda r: -r["estimated_drop_pct"])[:3]]
    res["verdict"] = "PASS" if not flagged else f"FIX {len(flagged)} field{'s' if len(flagged) != 1 else ''}"
    return res


def render(r):
    out = [f"Read: {r['read']['fields_parsed']} fields"
           + (f"; skipped {', '.join(r['read']['fields_skipped'])}" if r["read"]["fields_skipped"] else ""),
           "Basis: " + r["basis"], ""]
    out.append(f"{'Field':<20}{'Type':<14}{'Drop%':>6}  Action")
    for f in r["field_analysis"]:
        extra = f"  (${f['monthly_dollar_impact']:,.0f}/mo)" if "monthly_dollar_impact" in f else ""
        out.append(f"{f['field']:<20}{f['type']:<14}{f['estimated_drop_pct']:>5d}%  {f['action']}{extra}")
        if f["fix"]:
            out.append(f"    fix: {f['fix']}")
    if r["read"]["unrecognised_types"]:
        out.append("Unrecognised types treated as custom: " + ", ".join(r["read"]["unrecognised_types"]))
    if r["money"]:
        m = r["money"]
        out += ["", f"Now: {m['current_monthly_leads']} leads/mo = ${m['current_monthly_value']:,.0f}",
                f"After cuts: {m['projected_rate_pct']}% rate, +${m['monthly_value_gain']:,.0f}/mo (+${m['annual_value_gain']:,.0f}/yr)",
                "Assumption: " + m["assumption"]]
    else:
        out += ["", r["money_note"]]
    if r["next_actions"]:
        out += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    out += ["", r["verdict"]]
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Estimate the abandonment cost of each form field.")
    p.add_argument("input_file", nargs="?", help='JSON file: {"fields": [...]}')
    p.add_argument("--input", dest="input_opt")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--monthly-visitors", type=int, help="monthly form visitors (enables dollar impact)")
    p.add_argument("--current-rate", type=float, help="current completion rate in percent")
    p.add_argument("--value-per-lead", type=float, help="dollar value of one lead")
    a = p.parse_args()
    path = a.input_opt or a.input_file
    if not path:
        print("BLOCKED: no input file given", file=sys.stderr)
        return 2
    try:
        if a.monthly_visitors is not None and a.monthly_visitors <= 0:
            raise Unusable("--monthly-visitors must be positive")
        if a.current_rate is not None and not 0 < a.current_rate < 100:
            raise Unusable("--current-rate must be between 0 and 100")
        if a.value_per_lead is not None and a.value_per_lead < 0:
            raise Unusable("--value-per-lead must not be negative")
        try:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
        except OSError as e:
            raise Unusable(f"cannot read {path}: {e.strerror}")
        if not text.strip():
            raise Unusable(f"{path} is empty")
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            raise Unusable(f"{path} is not valid JSON: {e}")
        r = analyze(data, a.monthly_visitors, a.current_rate, a.value_per_lead)
    except Unusable as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else render(r))
    return 0 if r["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
