#!/usr/bin/env python3
"""Integration Planner: build a dated 100-day post-acquisition plan from a deal file or flags.

Input is a JSON deal file (positional or --input) and/or flags; flags override the file.
  {"target_name": "TargetCo", "mode": "absorb|preserve|hybrid", "headcount": 40,
   "start_date": "2027-01-04", "has_product_overlap": true,
   "key_people": 6, "top_accounts": 15}

The plan changes with the inputs: mode decides which workstreams exist (preserve keeps the target's
org, brand and tools), headcount sets the people workload, product overlap adds roadmap and
migration work, key_people and top_accounts size the retention and customer outreach lines.

Exit codes: 0 plan written, 2 unusable input (missing/invalid field, bad date, unreadable file).
"""
import argparse
import json
import os
import sys
from datetime import datetime, timedelta

MODES = {
    "absorb": "Fully integrate the target into acquirer operations (product overlap, same ICP)",
    "preserve": "Target operates independently with shared finance/security only (different market, brand value)",
    "hybrid": "Shared backend and infrastructure, independent product and go-to-market",
}


class Bad(Exception):
    pass


def it(text, owner, day, pri):
    return {"item": text, "owner": owner, "day": day, "priority": pri, "status": "not-started"}


def build(d):
    t, mode, hc = d["target_name"], d["mode"], d["headcount"]
    kp, ta = d["key_people"], d["top_accounts"]
    ov = d["has_product_overlap"]
    ph1 = [
        it(f"CEO welcome communication to the {hc} people at {t}", "CEO", 0, "critical"),
        it("Customer communication (if acquisition is public)", "CMO + CRO", 0, "critical"),
        it(f"1:1 meetings with the key people ({kp}) (schedule within 48 hours)", "CHRO + CEO", 1, "critical"),
        it("Systems access granted to acquired team", "CTO", 1, "critical"),
        it("Reporting structure clarified and communicated", "COO", 1, "critical"),
        it(f"Compensation and benefits confirmed for all {hc} employees", "CHRO", 3, "critical"),
        it("Integration lead appointed and introduced", "CEO", 1, "critical"),
        it(f"Retention agreements executed for the key people ({kp})", "CHRO", 7, "high"),
        it(f"Customer success outreach to top {ta} accounts", "CRO", 7, "high"),
        it("Weekly integration standup established", "Integration Lead", 7, "high"),
        it("Security audit of acquired systems", "CISO", 14, "high"),
        it("Cultural integration assessment initiated", "CHRO", 14, "medium"),
    ]
    ph2 = [it("Financial systems integration (billing, reporting)", "CFO", 45, "high")]
    ph3 = [it("Integration success metrics assessed", "Integration Lead", 85, "high")]
    if mode in ("absorb", "hybrid"):
        ph2 += [it("IT systems integration plan finalized", "CTO", 30, "high"),
                it("Tool consolidation plan (identify overlapping tools)", "CTO + COO", 35, "medium"),
                it("Process mapping: redundant and complementary processes", "COO", 35, "medium")]
        ph3 += [it("Vendor contract consolidation", "CFO + COO", 75, "medium")]
    if mode == "absorb":
        ph2 += [it("Combined org chart finalized and communicated", "CHRO", 40, "high"),
                it("Unified customer support model defined", "CRO", 40, "high"),
                it("Email and chat platform migration", "CTO", 45, "medium"),
                it("Brand and marketing alignment decision", "CMO", 50, "medium")]
        ph3 += [it("Headcount optimization (if planned)", "CHRO + COO", 70, "medium"),
                it("Combined OKRs for next quarter defined", "COO", 80, "high")]
    if mode == "hybrid":
        ph2 += [it("Written boundary between shared backend and independent product/GTM", "COO + CPO", 40, "high")]
    if mode == "preserve":
        ph2 += [it("Shared-services scope agreed (finance, security, legal only)", "COO", 35, "high"),
                it("Governance cadence set: monthly board-level review of the target", "CEO", 40, "high")]
        ph3 += [it("Decision point: stay preserved or move to hybrid, based on 90-day data", "CEO", 85, "high")]
    if ov and mode != "preserve":
        ph2 += [it("Product overlap analysis and roadmap consolidation", "CPO", 35, "high"),
                it("Customer migration plan for overlapping products", "CPO + CRO", 50, "high")]
    if mode != "preserve":
        ph3 += [it("Cross-sell campaign to combined customer base", "CRO + CMO", 60, "high"),
                it("Combined product roadmap published", "CPO", 65, "high")]
    ph4 = [it("Integration retrospective conducted", "Integration Lead", 95, "high"),
           it("100-day integration report to board", "CEO", 100, "critical"),
           it("Transition from integration to business-as-usual", "COO", 100, "high")]
    if mode != "preserve":
        ph4.insert(0, it("Joint go-to-market launched", "CRO + CMO", 90, "high"))
    phases = [{"phase": 1, "name": "Stabilize", "days": "0-30", "items": ph1},
              {"phase": 2, "name": "Integrate", "days": "30-60", "items": ph2},
              {"phase": 3, "name": "Optimize", "days": "60-90", "items": ph3},
              {"phase": 4, "name": "Accelerate", "days": "90-100", "items": ph4}]
    start = d["start_dt"]
    n = 0
    for p in phases:
        p["items"].sort(key=lambda x: x["day"])
        for x in p["items"]:
            x["target_date"] = (start + timedelta(days=x["day"])).strftime("%Y-%m-%d")
            n += 1
    metrics = [
        {"metric": "Key person retention", "target": f"all {kp} key person(s) still employed at day 100 (set your own %; no industry figure is asserted)", "owner": "CHRO"},
        {"metric": "Customer retention", "target": f"no churn among the top {ta} accounts attributed to integration", "owner": "CRO"},
        {"metric": "Employee sentiment", "target": "pulse survey at day 90 not below the pre-close baseline", "owner": "CHRO"},
    ]
    if mode != "preserve":
        metrics.append({"metric": "Systems integrated", "target": "core systems unified by day 60", "owner": "CTO"})
    return {
        "verdict": f"PLAN READY: {n} dated items, {t}, {mode}",
        "read": {"target_name": t, "mode": mode, "mode_description": MODES[mode], "headcount": hc,
                 "key_people": kp, "top_accounts": ta, "has_product_overlap": ov,
                 "start_date": start.strftime("%Y-%m-%d"), "start_date_source": d["start_source"]},
        "end_date": (start + timedelta(days=100)).strftime("%Y-%m-%d"),
        "total_items": n, "phases": phases, "success_metrics": metrics,
        "next_actions": [f"Appoint the integration lead and send the CEO welcome note on {start.strftime('%Y-%m-%d')}.",
                         f"Book the {kp} key-person 1:1s inside 48 hours.",
                         f"Call the top {ta} accounts within 7 days."],
    }


def to_text(r):
    s = r["read"]
    out = [f"100-DAY INTEGRATION PLAN: {s['target_name']} ({s['mode']}: {s['mode_description']})",
           f"Read: headcount {s['headcount']}, key people {s['key_people']}, top accounts {s['top_accounts']}, "
           f"product overlap {'yes' if s['has_product_overlap'] else 'no'}, start {s['start_date']} ({s['start_date_source']}), end {r['end_date']}"]
    for p in r["phases"]:
        out.append(f"\n--- Phase {p['phase']}: {p['name']} (days {p['days']}) ---")
        for x in p["items"]:
            out.append(f"  Day {x['day']:>3} {x['target_date']} [{x['priority'][:4]}] {x['owner']:<17s} {x['item']}")
    out.append("\nSuccess metrics:")
    for m in r["success_metrics"]:
        out.append(f"  {m['metric']}: {m['target']} (owner {m['owner']})")
    out.append("\nNext actions:")
    out += [f"  {n}. {a}" for n, a in enumerate(r["next_actions"], 1)]
    out.append(f"\n{r['verdict']}")
    return "\n".join(out)


def posint(v, name, minimum):
    if isinstance(v, bool) or not isinstance(v, int) or v < minimum:
        raise Bad(f"'{name}' must be an integer >= {minimum}, got {v!r}")
    return v


def main():
    ap = argparse.ArgumentParser(description="Build a dated 100-day integration plan. Exit 0 plan written, 2 unusable input.")
    ap.add_argument("input", nargs="?", help="deal JSON file")
    ap.add_argument("--input", dest="input_opt")
    ap.add_argument("--mode", choices=list(MODES))
    ap.add_argument("--target-name")
    ap.add_argument("--headcount", type=int)
    ap.add_argument("--key-people", type=int, help="people whose departure would hurt (default: 10%% of headcount, min 1)")
    ap.add_argument("--top-accounts", type=int, help="accounts to call in week 1 (default 10)")
    ap.add_argument("--has-product-overlap", action="store_true")
    ap.add_argument("--start-date", help="YYYY-MM-DD (default: today)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    try:
        d = {}
        path = a.input_opt or a.input
        if path:
            if not os.path.isfile(path):
                raise Bad(f"file not found: {path}")
            try:
                with open(path, encoding="utf-8") as f:
                    d = json.load(f)
            except (ValueError, OSError) as e:
                raise Bad(f"{path} is not valid JSON ({e})")
            if not isinstance(d, dict):
                raise Bad(f"{path}: expected a JSON object")
        for k, v in (("mode", a.mode), ("target_name", a.target_name), ("headcount", a.headcount),
                     ("key_people", a.key_people), ("top_accounts", a.top_accounts), ("start_date", a.start_date)):
            if v is not None:
                d[k] = v
        if a.has_product_overlap:
            d["has_product_overlap"] = True
        for k in ("mode", "target_name", "headcount"):
            if k not in d:
                raise Bad(f"missing '{k}' (give it in the deal file or as a flag)")
        if d["mode"] not in MODES:
            raise Bad(f"mode must be one of {', '.join(MODES)}, got {d['mode']!r}")
        if not isinstance(d["target_name"], str) or not d["target_name"].strip():
            raise Bad("'target_name' must be non-empty text")
        d["headcount"] = posint(d["headcount"], "headcount", 1)
        d["key_people"] = posint(d["key_people"], "key_people", 1) if "key_people" in d else max(1, round(d["headcount"] * 0.1))
        d["top_accounts"] = posint(d["top_accounts"], "top_accounts", 1) if "top_accounts" in d else 10
        d["has_product_overlap"] = bool(d.get("has_product_overlap", False))
        if d.get("start_date"):
            try:
                d["start_dt"] = datetime.strptime(str(d["start_date"]), "%Y-%m-%d")
            except ValueError:
                raise Bad(f"start_date {d['start_date']!r} is not YYYY-MM-DD")
            d["start_source"] = "given"
        else:
            d["start_dt"] = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
            d["start_source"] = "today, none given"
        r = build(d)
    except Bad as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else to_text(r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
