#!/usr/bin/env python3
"""Channel Mix Optimizer - judge channel efficiency and propose a budget shift.

Reads channel performance (spend, revenue, optional leads/customers/clicks/impressions),
flags channels that under- or over-perform the blended ROAS, and proposes a capped
reallocation of the same total budget.

Usage:
    python3 channel_mix_optimizer.py channels.json
    python3 channel_mix_optimizer.py channels.json --budget 100000 --format json
    python3 channel_mix_optimizer.py --demo

Exit codes: 0 no findings, 1 findings to act on, 2 unusable input.
"""

import argparse
import json
import sys

# Internal heuristics (not external benchmarks). Tunable with flags.
LOSS_ROAS = 1.0          # revenue below spend: the channel loses money on its own attribution
LOW_REL = 0.5            # ROAS below 50% of blended
HIGH_REL = 1.5           # ROAS above 150% of blended
DEFAULT_MAX_SHIFT = 0.20  # a channel moves at most +/-20% of its current spend per round
DEFAULT_ELASTICITY = 0.7  # assumed revenue elasticity to spend (diminishing returns), a heuristic


class InputError(Exception):
    pass


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def load_channels(data):
    channels = data if isinstance(data, list) else (data.get("channels") if isinstance(data, dict) else None)
    if not isinstance(channels, list) or not channels:
        raise InputError("expected a non-empty list of channels (or {\"channels\": [...]})")
    rows, notes = [], []
    for i, ch in enumerate(channels, 1):
        if not isinstance(ch, dict):
            raise InputError(f"channel #{i} is not an object")
        name = ch.get("name") or ch.get("channel")
        if not name:
            raise InputError(f"channel #{i} has no 'name'")
        for key in ("spend", "revenue"):
            if not _num(ch.get(key)):
                raise InputError(f"channel '{name}': '{key}' missing or not a number")
            if ch[key] < 0:
                raise InputError(f"channel '{name}': '{key}' is negative ({ch[key]})")
        row = {"channel": str(name), "spend": float(ch["spend"]), "revenue": float(ch["revenue"])}
        for key in ("leads", "customers", "clicks", "impressions"):
            v = ch.get(key)
            row[key] = float(v) if _num(v) and v >= 0 else None
            if key in ("leads",) and row[key] is None:
                notes.append(f"{name}: leads not provided, CPL not computed")
        rows.append(row)
    if sum(r["spend"] for r in rows) <= 0:
        raise InputError("total spend is 0; nothing to allocate")
    return rows, notes


def analyze(rows, total_budget=None, max_shift=DEFAULT_MAX_SHIFT, elasticity=DEFAULT_ELASTICITY):
    total_spend = sum(r["spend"] for r in rows)
    total_rev = sum(r["revenue"] for r in rows)
    budget = total_budget if total_budget else total_spend
    blended = total_rev / total_spend
    findings = []
    chans = []
    for r in rows:
        sp = r["spend"]
        roas = r["revenue"] / sp if sp > 0 else None
        c = {
            "channel": r["channel"], "spend": sp, "revenue": r["revenue"],
            "roas": round(roas, 2) if roas is not None else None,
            "cpl": round(sp / r["leads"], 2) if r["leads"] else None,
            "cac": round(sp / r["customers"], 2) if r["customers"] else None,
            "ctr_pct": round(r["clicks"] / r["impressions"] * 100, 2) if r["clicks"] is not None and r["impressions"] else None,
            "spend_share_pct": round(sp / total_spend * 100, 1),
            "revenue_share_pct": round(r["revenue"] / total_rev * 100, 1) if total_rev else None,
        }
        chans.append(c)
        if sp == 0:
            findings.append({
                "channel": r["channel"], "rule": "zero spend",
                "evidence": f"{r['channel']}: spend=0, revenue={r['revenue']:,.0f}",
                "threshold": "ROAS needs spend > 0",
                "fix": f"Exclude {r['channel']} from ROAS ranking (organic/owned) or record its real cost (tooling, staff).",
            })
            continue
        if roas < LOSS_ROAS:
            findings.append({
                "channel": r["channel"], "rule": "revenue below spend",
                "evidence": f"{r['channel']}: spend {sp:,.0f}, revenue {r['revenue']:,.0f}, ROAS {roas:.2f}x",
                "threshold": f"ROAS < {LOSS_ROAS:.1f}x (break-even on attributed revenue; internal heuristic)",
                "fix": f"Cut {r['channel']} by {int(max_shift*100)}% ({sp*max_shift:,.0f}) now and re-test; if the sales cycle is long, check pipeline attribution before cutting further.",
            })
        elif roas < blended * LOW_REL:
            findings.append({
                "channel": r["channel"], "rule": "ROAS far below blended",
                "evidence": f"{r['channel']}: ROAS {roas:.2f}x vs blended {blended:.2f}x",
                "threshold": f"ROAS < {LOW_REL:.0%} of blended (internal heuristic)",
                "fix": f"Reduce {r['channel']} spend by up to {int(max_shift*100)}% ({sp*max_shift:,.0f}) and move it to the top-ROAS channel.",
            })
        elif roas > blended * HIGH_REL:
            findings.append({
                "channel": r["channel"], "rule": "ROAS far above blended (under-funded?)",
                "evidence": f"{r['channel']}: ROAS {roas:.2f}x vs blended {blended:.2f}x, {c['spend_share_pct']}% of spend",
                "threshold": f"ROAS > {HIGH_REL:.0%} of blended (internal heuristic)",
                "fix": f"Raise {r['channel']} spend by up to {int(max_shift*100)}% ({sp*max_shift:,.0f}) and watch marginal ROAS.",
            })
    # Reallocation: pool the cuts, hand to channels above blended ROAS in proportion to ROAS excess
    rec = {c["channel"]: float(c["spend"]) for c in chans}
    donors = [c for c in chans if c["roas"] is not None and c["roas"] < blended * LOW_REL]
    takers = [c for c in chans if c["roas"] is not None and c["roas"] > blended * HIGH_REL]
    pool = 0.0
    for c in donors:
        cut = c["spend"] * max_shift
        rec[c["channel"]] -= cut
        pool += cut
    if takers and pool > 0:
        weights = {c["channel"]: c["roas"] - blended for c in takers}
        wsum = sum(weights.values())
        for c in takers:
            room = c["spend"] * max_shift
            rec[c["channel"]] += min(room, pool * weights[c["channel"]] / wsum)
    # scale to requested budget
    cur_total = sum(rec.values())
    scale = budget / cur_total if cur_total else 1
    recs = []
    proj_rev = 0.0
    for c in chans:
        new = rec[c["channel"]] * scale
        change = new - c["spend"]
        if c["spend"] > 0:
            p_rev = c["revenue"] * (new / c["spend"]) ** elasticity
        else:
            p_rev = c["revenue"]
        proj_rev += p_rev
        recs.append({
            "channel": c["channel"], "current_budget": round(c["spend"], 2),
            "recommended_budget": round(new, 2), "change": round(change, 2),
            "change_pct": round(change / c["spend"] * 100, 1) if c["spend"] else None,
            "action": "increase" if change > 0.5 else ("decrease" if change < -0.5 else "hold"),
        })
    recs.sort(key=lambda x: x["change"], reverse=True)
    moved = sum(r["change"] for r in recs if r["change"] > 0)
    return {
        "summary": {
            "channels_read": len(chans), "total_spend": round(total_spend, 2),
            "total_revenue": round(total_rev, 2), "blended_roas": round(blended, 2),
            "budget_allocated": round(budget, 2), "budget_moved": round(moved, 2),
            "projected_revenue": round(proj_rev, 2),
            "projected_revenue_change_pct": round((proj_rev - total_rev) / total_rev * 100, 1) if total_rev else None,
            "projection_basis": f"ESTIMATE: revenue scales with spend^{elasticity} (assumed elasticity, not measured); max shift {max_shift:.0%} per channel",
        },
        "channels": chans, "findings": findings, "recommendations": recs,
    }


def render(a, notes, demo):
    s = a["summary"]
    out = []
    if demo:
        out.append("DEMO DATA (not your numbers)")
    verdict = "PASS: no channel is an outlier on ROAS" if not a["findings"] else f"FIX {len(a['findings'])} issue(s)"
    out.append(verdict)
    out.append(f"Read {s['channels_read']} channels | spend {s['total_spend']:,.0f} | revenue {s['total_revenue']:,.0f} | blended ROAS {s['blended_roas']}x")
    out.append("")
    out.append(f"{'Channel':<20}{'Spend':>11}{'Revenue':>11}{'ROAS':>8}{'CPL':>9}{'CAC':>9}")
    for c in sorted(a["channels"], key=lambda c: -(c["roas"] or 0)):
        f = lambda v: f"{v:,.0f}" if v is not None else "n/a"
        out.append(f"{c['channel']:<20}{c['spend']:>11,.0f}{c['revenue']:>11,.0f}{(str(c['roas'])+'x') if c['roas'] is not None else 'n/a':>8}{f(c['cpl']):>9}{f(c['cac']):>9}")
    if a["findings"]:
        out.append("\nFindings")
        for i, f in enumerate(a["findings"], 1):
            out.append(f"{i}. [{f['rule']}] {f['evidence']}\n   Rule: {f['threshold']}\n   Fix: {f['fix']}")
    if s["budget_moved"] > 0:
        out.append("\nProposed budget (same total)")
        out.append(f"{'Channel':<20}{'Current':>11}{'Proposed':>11}{'Change':>9}")
        for r in a["recommendations"]:
            ch = f"{r['change_pct']:+.0f}%" if r["change_pct"] is not None else "n/a"
            out.append(f"{r['channel']:<20}{r['current_budget']:>11,.0f}{r['recommended_budget']:>11,.0f}{ch:>9}")
        out.append(f"{s['projection_basis']}")
        out.append(f"Projected revenue {s['projected_revenue']:,.0f} ({s['projected_revenue_change_pct']:+.1f}%) - treat as an estimate; run the shift as a test.")
    for n in notes:
        out.append(f"Note: {n}")
    out.append("\n" + verdict)
    return "\n".join(out)


def demo_data():
    return [
        {"name": "Paid Search", "spend": 45000, "leads": 520, "revenue": 180000, "customers": 52, "impressions": 250000, "clicks": 12500},
        {"name": "LinkedIn Ads", "spend": 30000, "leads": 310, "revenue": 145000, "customers": 35, "impressions": 180000, "clicks": 5400},
        {"name": "Email", "spend": 5000, "leads": 380, "revenue": 120000, "customers": 40},
        {"name": "Display", "spend": 15000, "leads": 90, "revenue": 12000, "customers": 8, "impressions": 500000, "clicks": 3500},
    ]


def main():
    p = argparse.ArgumentParser(description="Judge channel efficiency and propose a capped budget reallocation")
    p.add_argument("input", nargs="?", help="JSON file: list of channels or {\"channels\": [...]}")
    p.add_argument("--input", dest="input_opt", help="same as the positional file")
    p.add_argument("--budget", type=float, help="total budget to allocate (default: current total spend)")
    p.add_argument("--max-shift", type=float, default=DEFAULT_MAX_SHIFT, help="max fraction of a channel's spend to move (default 0.20)")
    p.add_argument("--elasticity", type=float, default=DEFAULT_ELASTICITY, help="assumed revenue elasticity to spend, 0-1 (default 0.7, heuristic)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", dest="json_alias", help="alias for --format json")
    p.add_argument("--demo", action="store_true", help="run on labelled demo data")
    a = p.parse_args()
    fmt = "json" if a.json_alias else a.format
    path = a.input_opt or a.input
    try:
        if a.demo:
            data = demo_data()
        elif path:
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
            except (IsADirectoryError, PermissionError):
                raise InputError(f"cannot read {path}: not a readable file")
            except FileNotFoundError:
                raise InputError(f"file not found: {path}")
            except (json.JSONDecodeError, UnicodeDecodeError) as e:
                raise InputError(f"{path} is not valid JSON ({e})")
        else:
            p.print_usage(sys.stderr)
            raise InputError("no input: pass a JSON file or --demo")
        if not 0 <= a.max_shift <= 1 or not 0 < a.elasticity <= 1 or (a.budget is not None and a.budget <= 0):
            raise InputError("--max-shift must be 0-1, --elasticity 0-1 (>0), --budget > 0")
        rows, notes = load_channels(data)
        res = analyze(rows, a.budget, a.max_shift, a.elasticity)
    except InputError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(2)
    res["notes"] = notes
    res["demo"] = a.demo
    res["verdict"] = "PASS" if not res["findings"] else f"FIX {len(res['findings'])} issues"
    print(json.dumps(res, indent=2) if fmt == "json" else render(res, notes, a.demo))
    sys.exit(1 if res["findings"] else 0)


if __name__ == "__main__":
    main()
