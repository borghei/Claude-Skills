#!/usr/bin/env python3
"""Marketing ROI Calculator: per-channel ROI, CAC, MER and pipeline coverage from your channel data.

Reads a JSON file (or stdin with "-"). Reports what it parsed, flags channels that lose money,
CAC above target, MER below 1.0x and thin pipeline coverage, and quotes the input values.

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""
import argparse
import json
import math
import sys

OPTIONAL = ["leads", "mqls", "sqls", "customers_won", "pipeline_generated", "revenue_attributed"]
PIPELINE_COVERAGE_MIN = 3.0  # heuristic: common B2B planning rule of thumb, not a measured benchmark


class BadInput(Exception):
    pass


def load(path):
    try:
        raw = sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()
    except OSError as e:
        raise BadInput(f"cannot read {path}: {e.strerror}")
    if not raw.strip():
        raise BadInput("input is empty")
    try:
        data = json.loads(raw)
    except ValueError as e:
        raise BadInput(f"not valid JSON: {e}")
    return data


def num(v, label):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise BadInput(f"{label} must be a finite number, got {v!r}")
    if v < 0:
        raise BadInput(f"{label} must not be negative, got {v}")
    return v


def money(v):
    return f"${v:,.0f}"


def analyse(data):
    if not isinstance(data, dict):
        raise BadInput("top level must be a JSON object with a 'channels' list")
    chans = data.get("channels")
    if not isinstance(chans, list) or not chans:
        raise BadInput("'channels' must be a non-empty list")
    rows, missing = [], []
    for i, ch in enumerate(chans):
        if not isinstance(ch, dict) or not isinstance(ch.get("name"), str) or not ch["name"].strip():
            raise BadInput(f"channels[{i}] needs a text 'name'")
        name = ch["name"]
        if "spend" not in ch:
            raise BadInput(f"channels[{i}] ({name}) has no 'spend'")
        row = {"name": name, "spend": num(ch["spend"], f"{name}.spend")}
        for k in OPTIONAL:
            if k in ch and ch[k] is not None:
                row[k] = num(ch[k], f"{name}.{k}")
            else:
                row[k] = None
                missing.append(f"{name}.{k}")
        rows.append(row)
    opt = {}
    for k in ("new_arr_period", "total_marketing_spend", "total_revenue", "target_cac"):
        opt[k] = num(data[k], k) if data.get(k) is not None else None

    findings, flagged = [], {}
    for r in rows:
        s = r["spend"]
        r["cost_per_lead"] = s / r["leads"] if r["leads"] else None
        r["cost_per_mql"] = s / r["mqls"] if r["mqls"] else None
        r["cac"] = s / r["customers_won"] if r["customers_won"] else None
        r["roi_pct"] = (r["revenue_attributed"] - s) / s * 100 if r["revenue_attributed"] is not None and s > 0 else None
        r["pipeline_per_dollar"] = r["pipeline_generated"] / s if r["pipeline_generated"] is not None and s > 0 else None

    known = [r for r in rows if r["roi_pct"] is not None]
    best = max(known, key=lambda r: r["roi_pct"]) if known else None

    def add(kind, quote, rule, fix, impact):
        findings.append({"rule": kind, "quote": quote, "threshold": rule, "fix": fix, "impact": impact})

    for r in rows:
        n, s = r["name"], r["spend"]
        if r["roi_pct"] is not None and r["revenue_attributed"] < s:
            rev = r["revenue_attributed"]
            move = f"; redeploy the freed {money(s - rev)} toward {best['name']} (highest ROI, {best['roi_pct']:+.0f}%) only after confirming it can absorb more spend" if best and best is not r and best["roi_pct"] > 0 else ""
            add("channel-loses-money", f"{n}: spend {money(s)}, revenue attributed {money(rev)} (ROI {r['roi_pct']:+.0f}%)",
                "revenue_attributed < spend (break-even rule)",
                f"Cut {n} from {money(s)} to at most {money(rev)}{move}.", s - rev)
        if r["customers_won"] == 0 and s > 0 and not (r["roi_pct"] is not None and r["revenue_attributed"] < s):
            add("spend-without-customers", f"{n}: spend {money(s)}, customers_won 0 (CAC undefined)",
                "spend > 0 with zero customers",
                f"Freeze {n} at {money(s)}; if the next period still shows 0 customers set it to $0, and first check attribution is wired for this channel.", s)
        t = opt["target_cac"]
        if t and r["cac"] and r["cac"] > t:
            keep = t * r["customers_won"]
            add("cac-above-target", f"{n}: CAC {money(r['cac'])} vs target {money(t)} ({r['customers_won']:g} customers on {money(s)})",
                "channel CAC > target_cac",
                f"Cut {n} to {money(keep)} (target CAC x current customers) or lift customers to {s / t:.1f}+ at the same spend.", s - keep)
        for hi, lo, a, b in (("leads", "mqls", "leads", "MQLs"), ("mqls", "sqls", "MQLs", "SQLs"), ("sqls", "customers_won", "SQLs", "customers")):
            if r[hi] is not None and r[lo] is not None and r[lo] > r[hi]:
                add("funnel-inconsistent", f"{n}: {r[lo]:g} {b} > {r[hi]:g} {a}",
                    "each funnel stage must be <= the previous one",
                    f"Fix the {n} row: a later stage cannot exceed an earlier one. Check stage definitions or period alignment before trusting its conversion rates.", 0)

    tot_spend = sum(r["spend"] for r in rows)
    tot_cust = sum(r["customers_won"] for r in rows if r["customers_won"] is not None)
    cust_known = all(r["customers_won"] is not None for r in rows)
    tot_pipe = sum(r["pipeline_generated"] for r in rows if r["pipeline_generated"] is not None)
    pipe_known = all(r["pipeline_generated"] is not None for r in rows)
    mspend = opt["total_marketing_spend"]
    blended = {
        "channel_spend": tot_spend,
        "blended_cac": tot_spend / tot_cust if cust_known and tot_cust else None,
        "customers": tot_cust if cust_known else None,
        "pipeline": tot_pipe if pipe_known else None,
        "mer": opt["new_arr_period"] / mspend if opt["new_arr_period"] is not None and mspend else None,
        "pipeline_coverage": tot_pipe / opt["new_arr_period"] if pipe_known and opt["new_arr_period"] else None,
        "marketing_pct_revenue": mspend / opt["total_revenue"] * 100 if mspend is not None and opt["total_revenue"] else None,
        "unattributed_spend": mspend - tot_spend if mspend is not None and mspend > tot_spend else None,
    }
    if blended["mer"] is not None and blended["mer"] < 1.0:
        add("mer-below-1", f"MER {blended['mer']:.2f}x (new ARR {money(opt['new_arr_period'])} / marketing spend {money(mspend)})",
            "MER < 1.0x means each $1 of marketing buys less than $1 of new ARR (break-even rule)",
            f"Either cut total marketing spend to {money(opt['new_arr_period'])} or raise new ARR to {money(mspend)}.", mspend - opt["new_arr_period"])
    pc = blended["pipeline_coverage"]
    if pc is not None and pc < PIPELINE_COVERAGE_MIN:
        need = PIPELINE_COVERAGE_MIN * opt["new_arr_period"] - tot_pipe
        add("thin-pipeline-coverage", f"Pipeline coverage {pc:.1f}x ({money(tot_pipe)} pipeline / {money(opt['new_arr_period'])} new ARR)",
            f"< {PIPELINE_COVERAGE_MIN:.0f}x (heuristic planning rule, not a measured benchmark)",
            f"Generate {money(need)} more pipeline next period to reach {PIPELINE_COVERAGE_MIN:.0f}x.", need)
    findings.sort(key=lambda f: -f["impact"])
    actions = []
    for f in findings:
        if f["fix"] not in actions:
            actions.append(f["fix"])
        if len(actions) == 3:
            break
    rows.sort(key=lambda r: (r["roi_pct"] is None, -(r["roi_pct"] or 0)))
    return {"period": data.get("period"), "read": {"channels": len(rows), "fields_missing": missing},
            "channels": rows, "blended": blended, "findings": findings, "next_actions": actions}


def fmt(v, kind="$"):
    if v is None:
        return "n/a"
    return money(v) if kind == "$" else f"{v:+.0f}%"


def render(res):
    out = ["MARKETING ROI" + (f" ({res['period']})" if res["period"] else ""),
           f"Read: {res['read']['channels']} channels; {len(res['read']['fields_missing'])} optional fields missing (shown as n/a, never as 0)",
           "", "| Channel | Spend | Customers | CAC | Pipeline | Revenue | ROI |", "|---|---|---|---|---|---|---|"]
    for r in res["channels"]:
        cw = "n/a" if r["customers_won"] is None else "%g" % r["customers_won"]
        out.append(f"| {r['name']} | {money(r['spend'])} | {cw} | {fmt(r['cac'])} | "
                   f"{fmt(r['pipeline_generated'])} | {fmt(r['revenue_attributed'])} | {fmt(r['roi_pct'], '%')} |")
    b = res["blended"]
    mer = "n/a" if b["mer"] is None else "%.2fx" % b["mer"]
    cov = "n/a" if b["pipeline_coverage"] is None else "%.1fx" % b["pipeline_coverage"]
    out += ["", f"Blended CAC {fmt(b['blended_cac'])} | MER {mer} | Pipeline coverage {cov}"]
    if b["unattributed_spend"]:
        out.append(f"Note: {money(b['unattributed_spend'])} of total_marketing_spend is not assigned to any channel.")
    if res["findings"]:
        out += ["", "FINDINGS"]
        for i, f in enumerate(res["findings"], 1):
            out += [f"{i}. [{f['rule']}] {f['quote']}", f"   Rule: {f['threshold']}", f"   Fix: {f['fix']}"]
        out += ["", "NEXT ACTIONS"] + [f"{i}. {a}" for i, a in enumerate(res["next_actions"], 1)]
        out += ["", f"FIX {len(res['findings'])} issue(s)"]
    else:
        out += ["", "PASS: no findings"]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description="Per-channel ROI, CAC, MER and pipeline coverage from a JSON file.",
                                 epilog="Exit codes: 0 clean, 1 findings, 2 unusable input.")
    ap.add_argument("input", nargs="?", help="JSON file, or - for stdin")
    ap.add_argument("--input", "-i", dest="input_opt", help="same as the positional argument")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    path = a.input_opt or a.input
    try:
        if not path:
            raise BadInput("no input file given (pass a JSON file or - for stdin)")
        res = analyse(load(path))
    except BadInput as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.json or a.format == "json" else render(res))
    return 1 if res["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
