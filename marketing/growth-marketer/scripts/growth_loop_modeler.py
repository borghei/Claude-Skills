#!/usr/bin/env python3
"""Growth Loop Modeler - forecast a viral, product-led or content loop from the user's own parameters.

Every parameter is required (JSON key or flag); none is defaulted. The forecast is a simple
monthly simulation and says what it ignores. A finding is raised when the loop shrinks or stalls.

Exit codes: 0 loop grows, 1 findings (loop shrinks / stalls), 2 unusable input.

Usage:
    python3 growth_loop_modeler.py config.json
    python3 growth_loop_modeler.py --type viral --users 1000 --k-factor 0.6 --cycle-days 14 --churn 0.05 --months 12
    python3 growth_loop_modeler.py --type plg --users 500 --free-to-paid 0.05 --expansion 0.02 --churn 0.04 --arpu 30 --k-factor 0.1 --months 12
    python3 growth_loop_modeler.py --type content --traffic 2000 --pieces 4 --traffic-per-piece 200 --decay 0.1 --conversion 0.02 --months 12
"""
import argparse
import json
import sys

REQUIRED = {
    "viral": ["initial_users", "k_factor", "cycle_time_days", "churn_rate", "months"],
    "plg": ["initial_users", "free_to_paid_rate", "expansion_rate", "churn_rate", "arpu", "k_factor", "months"],
    "content": ["initial_monthly_traffic", "content_pieces_per_month", "avg_traffic_per_piece",
                "traffic_decay_rate", "conversion_rate", "months"],
}
RATES = {"churn_rate", "free_to_paid_rate", "traffic_decay_rate", "conversion_rate"}
POSITIVE = {"initial_users", "cycle_time_days", "months", "initial_monthly_traffic"}


def viral(c):
    cycles = max(1, round(30 / c["cycle_time_days"]))
    total = float(c["initial_users"])
    cohort = total  # users acquired in the previous cycle are the ones who invite
    rows, acquired = [], 0.0
    for m in range(1, int(c["months"]) + 1):
        start, new = total, 0.0
        for _ in range(cycles):
            cohort *= c["k_factor"]
            new += cohort
            total += cohort
        churned = total * c["churn_rate"]
        total -= churned
        cohort *= (1 - c["churn_rate"])
        acquired += new
        rows.append({"month": m, "total_users": int(total), "new_viral": int(new), "churned": int(churned),
                     "growth_pct": round((total - start) / start * 100, 1)})
    final = rows[-1]["total_users"]
    summ = {"final_users": final, "viral_acquired": int(acquired),
            "growth_multiple": round(final / c["initial_users"], 2)}
    findings = []
    last = rows[-1]
    if last["growth_pct"] < 0:
        findings.append({"rule": "loop shrinks in the final month: churn exceeds new referrals",
                         "quote": f"month {last['month']}: new_viral={last['new_viral']}, churned={last['churned']}, "
                                  f"k_factor={c['k_factor']}, churn_rate={c['churn_rate']}",
                         "fix": f"Raise k_factor to 1 or more (a K below 1 fades out; seed ceiling about "
                                f"{int(c['initial_users'] / (1 - c['k_factor']))} users before churn), cut churn from "
                                f"{c['churn_rate']:.0%}, or add paid seeding each cycle." if c["k_factor"] < 1
                         else "Cut monthly churn; referrals no longer outrun it."})
    return summ, rows, findings, "Cohort model: only users acquired in the previous cycle invite; churn applied monthly to everyone."


def plg(c):
    free, paid, mrr, rev = float(c["initial_users"]), 0.0, 0.0, 0.0
    rows = []
    for m in range(1, int(c["months"]) + 1):
        conv = free * c["free_to_paid_rate"]
        free -= conv
        churned = paid * c["churn_rate"]
        paid_before = paid
        paid = paid - churned + conv
        mrr = (mrr * (1 - c["churn_rate"]) * (1 + c["expansion_rate"])) + conv * c["arpu"]
        free += paid * c["k_factor"]
        rev += mrr
        rows.append({"month": m, "free_users": int(free), "paid_users": int(paid), "new_paid": int(conv),
                     "churned_paid": int(churned), "mrr": round(mrr, 2), "total_revenue": round(rev, 2)})
    findings = []
    if len(rows) >= 2 and rows[-1]["paid_users"] <= rows[-2]["paid_users"]:
        findings.append({"rule": "paid base stops growing",
                         "quote": f"paid users month {rows[-2]['month']}={rows[-2]['paid_users']}, month {rows[-1]['month']}={rows[-1]['paid_users']}; churn_rate={c['churn_rate']}",
                         "fix": f"Free pool is draining (free={rows[-1]['free_users']}). Raise k_factor (now {c['k_factor']}) or free_to_paid_rate (now {c['free_to_paid_rate']}), or cut churn."})
    summ = {"final_free_users": rows[-1]["free_users"], "final_paid_users": rows[-1]["paid_users"],
            "final_mrr": rows[-1]["mrr"], "total_revenue": rows[-1]["total_revenue"],
            "simple_ltv": round(c["arpu"] / c["churn_rate"], 2) if c["churn_rate"] else None}
    return summ, rows, findings, ("Free users convert once and leave the free pool; expansion_rate grows existing MRR monthly; "
                                  "k_factor = new free users per paid user per month. simple_ltv = arpu / churn.")


def content(c):
    rows, cum = [], 0.0
    p = int(c["content_pieces_per_month"])
    for m in range(1, int(c["months"]) + 1):
        t = float(c["initial_monthly_traffic"])
        for pub in range(1, m):  # pieces published in month `pub` start earning in the next month
            t += p * c["avg_traffic_per_piece"] * (1 - c["traffic_decay_rate"]) ** (m - pub - 1)
        cum += t
        rows.append({"month": m, "content_pieces": p * m, "monthly_traffic": int(t),
                     "conversions": int(t * c["conversion_rate"]), "cumulative_traffic": int(cum)})
    findings = []
    d = c["traffic_decay_rate"]
    if len(rows) >= 2:
        g = (rows[-1]["monthly_traffic"] - rows[-2]["monthly_traffic"]) / max(rows[-2]["monthly_traffic"], 1)
        if g < 0.02:
            ceil = int(c["initial_monthly_traffic"] + (p * c["avg_traffic_per_piece"] / d if d else 0))
            findings.append({"rule": "traffic plateau: last-month growth under 2% (heuristic)",
                             "quote": f"traffic month {rows[-2]['month']}={rows[-2]['monthly_traffic']}, month {rows[-1]['month']}={rows[-1]['monthly_traffic']}; decay={d}",
                             "fix": f"Steady state is about {ceil}/month at {p} pieces/month. Publish more than {p}/month or refresh old pieces to slow decay (now {d})."})
    summ = {"total_content": rows[-1]["content_pieces"], "final_monthly_traffic": rows[-1]["monthly_traffic"],
            "traffic_growth_multiple": round(rows[-1]["monthly_traffic"] / c["initial_monthly_traffic"], 2),
            "total_conversions": sum(r["conversions"] for r in rows)}
    return summ, rows, findings, "Each piece earns avg_traffic_per_piece from the month after publishing, decaying geometrically."


def render(r):
    out = [f"GROWTH LOOP: {r['type'].upper()}", "Parameters read: " + ", ".join(f"{k}={v}" for k, v in r["parameters"].items())]
    cols = list(r["timeline"][0].keys())
    out.append("  " + " ".join(f"{k:>14}" for k in cols))
    for t in r["timeline"]:
        out.append("  " + " ".join(f"{v:>14,}" if isinstance(v, int) else f"{v:>14}" for v in t.values()))
    out.append("Summary: " + ", ".join(f"{k}={v}" for k, v in r["summary"].items()))
    out.append("Model: " + r["model_note"])
    for f in r["findings"]:
        out.append(f"Finding: {f['rule']}\n  input: {f['quote']}\n  fix: {f['fix']}")
    if r["next_actions"]:
        out.append("Next actions:")
        out += [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    out.append(r["verdict"])
    return "\n".join(out)


class _OneLineParser(argparse.ArgumentParser):
    def error(self, message):
        print(f"Error: {message}", file=sys.stderr)
        sys.exit(2)


def main():
    p = _OneLineParser(description="Model a viral, PLG or content growth loop")
    p.add_argument("input", nargs="?", help="JSON config with type and parameters")
    p.add_argument("--input", dest="input_opt")
    p.add_argument("--type", choices=list(REQUIRED))
    p.add_argument("--users", type=float, help="initial users (viral, plg)")
    p.add_argument("--k-factor", type=float, help="viral K (plg: new free users per paid user per month)")
    p.add_argument("--cycle-days", type=float, help="viral cycle time in days")
    p.add_argument("--free-to-paid", type=float, help="monthly free-to-paid rate, 0-1")
    p.add_argument("--expansion", type=float, help="monthly MRR expansion rate, >= 0")
    p.add_argument("--churn", type=float, help="monthly churn, 0-1")
    p.add_argument("--arpu", type=float, help="monthly revenue per paid user")
    p.add_argument("--traffic", type=float, help="current monthly organic traffic (content)")
    p.add_argument("--pieces", type=float, help="content pieces per month")
    p.add_argument("--traffic-per-piece", type=float, help="monthly visits a new piece earns")
    p.add_argument("--decay", type=float, help="monthly traffic decay per piece, 0-1")
    p.add_argument("--conversion", type=float, help="visit-to-conversion rate, 0-1")
    p.add_argument("--months", type=int, help="months to forecast")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_const", const="json", dest="format")
    a = p.parse_args()
    cfg = {"initial_users": a.users, "k_factor": a.k_factor, "cycle_time_days": a.cycle_days,
           "free_to_paid_rate": a.free_to_paid, "expansion_rate": a.expansion, "churn_rate": a.churn,
           "arpu": a.arpu, "initial_monthly_traffic": a.traffic, "content_pieces_per_month": a.pieces,
           "avg_traffic_per_piece": a.traffic_per_piece, "traffic_decay_rate": a.decay,
           "conversion_rate": a.conversion, "months": a.months}
    typ = a.type
    path = a.input_opt or a.input
    if path:
        try:
            if path == "-":
                raw = json.load(sys.stdin)
            else:
                with open(path, encoding="utf-8") as fh:
                    raw = json.load(fh)
        except (OSError, ValueError, UnicodeDecodeError) as e:
            print(f"Error: cannot read {path} as JSON: {e}", file=sys.stderr)
            return 2
        if not isinstance(raw, dict):
            print("Error: JSON config must be an object", file=sys.stderr)
            return 2
        typ = raw.get("type", typ)
        for k, v in raw.items():
            if k in cfg:
                cfg[k] = v
    if typ not in REQUIRED:
        print("Error: need type viral|plg|content (JSON \"type\" or --type)", file=sys.stderr)
        return 2
    miss = [k for k in REQUIRED[typ] if cfg[k] is None]
    if miss:
        print(f"Error: {typ} loop is missing {', '.join(miss)} (nothing is defaulted)", file=sys.stderr)
        return 2
    c = {k: cfg[k] for k in REQUIRED[typ]}
    for k, v in c.items():
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
            print(f"Error: {k} must be a non-negative number, got {v!r}", file=sys.stderr)
            return 2
        if k in RATES and v > 1:
            print(f"Error: {k} is a rate between 0 and 1, got {v}", file=sys.stderr)
            return 2
        if k in POSITIVE and v <= 0:
            print(f"Error: {k} must be > 0, got {v}", file=sys.stderr)
            return 2
    if c["months"] > 120:
        print("Error: months must be <= 120", file=sys.stderr)
        return 2
    summ, rows, findings, note = {"viral": viral, "plg": plg, "content": content}[typ](c)
    r = {"type": typ, "parameters": c, "timeline": rows, "summary": summ, "model_note": note,
         "findings": findings, "next_actions": [f["fix"] for f in findings][:3],
         "verdict": "PASS" if not findings else f"FIX {len(findings)} issues"}
    print(json.dumps(r, indent=2) if a.format == "json" else render(r))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
