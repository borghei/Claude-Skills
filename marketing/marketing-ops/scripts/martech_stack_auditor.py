#!/usr/bin/env python3
"""MarTech Stack Auditor - audit a marketing tool inventory for gaps, overlaps and waste.

Reads a JSON inventory (a list of tools, or {"tools": [...]}). Every finding quotes the
tool record and gives a concrete fix. Thresholds are internal heuristics (see --help).

Usage:
    python martech_stack_auditor.py stack.json
    python martech_stack_auditor.py stack.json --format json
    python martech_stack_auditor.py --demo            # labelled DEMO DATA

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import json
import sys

REQUIRED_CATEGORIES = {
    "crm": ("critical", "customer relationship management"),
    "marketing_automation": ("critical", "email workflows, lead scoring"),
    "analytics": ("critical", "traffic and behavior tracking"),
    "email": ("critical", "email sending and deliverability"),
    "ad_platforms": ("high", "paid advertising management"),
    "seo": ("high", "keyword research and tracking"),
    "content_management": ("high", "content creation and hosting"),
    "social_management": ("medium", "social publishing and scheduling"),
    "attribution": ("medium", "multi-touch attribution"),
    "abm": ("medium", "account-based marketing (B2B only)"),
}
# Categories where a CRM link is not meaningful for the tool itself.
CRM_EXEMPT = {"crm"}
FIELDS = ("annual_cost", "utilization_pct", "crm_connected", "owner", "active_users")


class Unusable(Exception):
    pass


def norm(cat):
    return str(cat).strip().lower().replace(" ", "_").replace("-", "_")


def parse(data):
    tools = data if isinstance(data, list) else (
        data.get("tools", data.get("stack")) if isinstance(data, dict) else None)
    if not isinstance(tools, list) or not tools:
        raise Unusable('expected a non-empty JSON list of tools (or {"tools": [...]})')
    out = []
    for i, t in enumerate(tools, 1):
        if not isinstance(t, dict) or not str(t.get("name", "")).strip() or not str(t.get("category", "")).strip():
            raise Unusable(f"tool #{i} needs a non-empty 'name' and 'category': {json.dumps(t)[:80]}")
        for f in ("annual_cost", "utilization_pct", "active_users"):
            v = t.get(f)
            if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0):
                raise Unusable(f"tool '{t['name']}': '{f}' must be a non-negative number, got {json.dumps(v)}")
        if t.get("utilization_pct") is not None and t["utilization_pct"] > 100:
            raise Unusable(f"tool '{t['name']}': 'utilization_pct' must be 0-100, got {t['utilization_pct']}")
        out.append(t)
    return out


def audit(tools, min_util=30):
    findings, by_cat = [], {}
    missing = {f: 0 for f in FIELDS}
    cost_known, cost = 0, 0.0
    for t in tools:
        name, cat = t["name"], norm(t["category"])
        by_cat.setdefault(cat, []).append(t)
        for f in FIELDS:
            if t.get(f) is None:
                missing[f] += 1
        if t.get("annual_cost") is not None:
            cost += t["annual_cost"]
            cost_known += 1
        rec = json.dumps({k: t[k] for k in t if k in ("name", "category") + FIELDS})
        owner = t.get("owner")
        if owner is None or str(owner).strip().lower() in ("", "unassigned", "none"):
            findings.append({"severity": "medium", "rule": "ownership", "tool": name, "quote": rec,
                             "fix": f"Name one accountable owner for {name} in the inventory (a role, not a team alias)."})
        if t.get("crm_connected") is False and cat not in CRM_EXEMPT:
            findings.append({"severity": "high", "rule": "crm-integration", "tool": name, "quote": rec,
                             "fix": f"Connect {name} to the CRM (native integration, else a sync job), or record why it is exempt."})
        u = t.get("utilization_pct")
        if u is not None and u < min_util:
            c = t.get("annual_cost")
            cost_txt = f" It costs ${c:,.0f}/yr." if c else ""
            findings.append({"severity": "high", "rule": "low-utilization", "tool": name, "quote": rec,
                             "fix": f"{name} is at {u}% utilization (heuristic floor {min_util}%).{cost_txt} "
                                    f"Cancel at renewal, or set an adoption target and re-measure in one quarter."})
    for cat, group in by_cat.items():
        if len(group) > 1:
            names = ", ".join(g["name"] for g in group)
            utils = [g for g in group if g.get("utilization_pct") is not None]
            keep = max(utils, key=lambda g: g["utilization_pct"])["name"] if utils else None
            drop = [g for g in group if g["name"] != keep]
            saved = sum(g.get("annual_cost") or 0 for g in drop)
            fix = (f"Keep {keep} (highest utilization), migrate users off {', '.join(g['name'] for g in drop)}"
                   + (f"; frees ${saved:,.0f}/yr." if saved else "."))if keep else \
                  "Record utilization_pct for each, then keep the highest and migrate users off the rest."
            findings.append({"severity": "medium", "rule": "redundancy", "tool": names,
                             "quote": f"category '{cat}' has {len(group)} tools: {names}", "fix": fix})
    gaps = []
    for cat, (prio, desc) in REQUIRED_CATEGORIES.items():
        if cat not in by_cat:
            gaps.append({"category": cat, "priority": prio, "description": desc})
            if prio in ("critical", "high"):
                findings.append({"severity": prio, "rule": "coverage-gap", "tool": cat,
                                 "quote": f"no tool with category '{cat}' in {len(tools)} tools read",
                                 "fix": f"Add a tool for ({desc}) or label an existing one as category '{cat}'. If you have one under another label, rename its category."})
    order = {"critical": 0, "high": 1, "medium": 2}
    findings.sort(key=lambda f: order[f["severity"]])
    low = [t for t in tools if t.get("utilization_pct") is not None and t["utilization_pct"] < min_util]
    return {
        "read": {"tools": len(tools), "categories": sorted(by_cat), "annual_cost_known_for": cost_known,
                 "missing_fields": {k: v for k, v in missing.items() if v}},
        "annual_cost_total": round(cost, 2),
        "low_utilization_cost": round(sum(t.get("annual_cost") or 0 for t in low), 2),
        "threshold_note": f"utilization floor {min_util}% and the category list are internal heuristics, not benchmarks",
        "gaps": gaps, "findings": findings,
    }


def next_actions(res):
    acts = []
    crit = [f for f in res["findings"] if f["rule"] == "coverage-gap" and f["severity"] == "critical"]
    if crit:
        acts.append("Close critical gaps first: " + ", ".join(f["tool"] for f in crit))
    red = [f for f in res["findings"] if f["rule"] == "redundancy"]
    if red:
        acts.append("Consolidate overlapping tools: " + "; ".join(f["quote"] for f in red))
    low = [f for f in res["findings"] if f["rule"] == "low-utilization"]
    if low:
        acts.append(f"Decide keep/cancel for {len(low)} low-utilization tool(s) before their renewal dates.")
    return acts[:3]


def render(res, demo):
    r = res["read"]
    n = len(res["findings"])
    L = []
    if demo:
        L.append("DEMO DATA - not your stack")
    L.append(f"Read {r['tools']} tools in {len(r['categories'])} categories; annual cost known for "
             f"{r['annual_cost_known_for']} (total ${res['annual_cost_total']:,.0f}).")
    if r["missing_fields"]:
        L.append("Not provided (not scored as zero): " + ", ".join(f"{k} on {v}" for k, v in r["missing_fields"].items()))
    L.append(f"Annual cost of tools below the utilization floor: ${res['low_utilization_cost']:,.0f}")
    L.append("")
    for f in res["findings"]:
        L.append(f"[{f['severity'].upper()}] {f['rule']}: {f['tool']}")
        L.append(f"  input: {f['quote']}")
        L.append(f"  fix:   {f['fix']}")
    if res["findings"]:
        L.append("")
        L.append("Next actions:")
        for i, a in enumerate(next_actions(res), 1):
            L.append(f"  {i}. {a}")
    L.append("")
    L.append(f"({res['threshold_note']})")
    L.append("PASS: no findings" if not n else f"FIX {n} issue{'s' if n != 1 else ''}")
    return "\n".join(L)


def demo_data():
    return [
        {"name": "HubSpot", "category": "marketing_automation", "annual_cost": 14400, "utilization_pct": 85, "crm_connected": True, "owner": "Marketing Ops", "active_users": 12},
        {"name": "Salesforce", "category": "crm", "annual_cost": 36000, "utilization_pct": 80, "crm_connected": True, "owner": "Sales Ops", "active_users": 25},
        {"name": "Ahrefs", "category": "seo", "annual_cost": 2388, "utilization_pct": 45, "crm_connected": False, "owner": "Content Lead", "active_users": 3},
        {"name": "SEMrush", "category": "seo", "annual_cost": 2400, "utilization_pct": 20, "crm_connected": False, "owner": "unassigned", "active_users": 1},
    ]


def main():
    p = argparse.ArgumentParser(description="Audit a MarTech stack inventory (JSON) for gaps, overlaps and waste")
    p.add_argument("input", nargs="?", help="JSON file with the tool inventory")
    p.add_argument("--min-utilization", type=float, default=30, help="utilization %% below which a tool is flagged (default 30, heuristic)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", dest="json_alias", help="alias for --format json")
    p.add_argument("--demo", action="store_true", help="run on built-in DEMO DATA")
    a = p.parse_args()
    fmt = "json" if a.json_alias else a.format
    try:
        if a.demo:
            tools = parse(demo_data())
        elif a.input:
            try:
                with open(a.input, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, UnicodeDecodeError) as e:
                raise Unusable(f"cannot read {a.input}: {e.__class__.__name__}")
            except json.JSONDecodeError as e:
                raise Unusable(f"{a.input} is not valid JSON ({e.msg} at line {e.lineno})")
            tools = parse(data)
        else:
            raise Unusable("no input: pass a JSON file (or --demo)")
    except Unusable as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)
    res = audit(tools, a.min_utilization)
    res["next_actions"] = next_actions(res)
    res["verdict"] = "PASS" if not res["findings"] else f"FIX {len(res['findings'])} issues"
    if a.demo:
        res["demo"] = True
    print(json.dumps(res, indent=2) if fmt == "json" else render(res, a.demo))
    sys.exit(1 if res["findings"] else 0)


if __name__ == "__main__":
    main()
