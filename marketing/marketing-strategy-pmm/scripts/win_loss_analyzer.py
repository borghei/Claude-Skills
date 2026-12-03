#!/usr/bin/env python3
"""Win/Loss Analyzer - find where deals are lost, from your own deal export.

Reads a JSON list of deals (or {"deals": [...]}). Each deal needs "outcome": "won" or "lost".
Optional fields: competitor, segment, deal_size, win_reason, loss_reason, sales_cycle_days.
Deals with a missing or unknown outcome are skipped and counted, never scored as losses.

Usage:
    python win_loss_analyzer.py deals.json
    python win_loss_analyzer.py deals.json --format json
    python win_loss_analyzer.py --demo            (labelled DEMO DATA)

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import json
import sys
from collections import Counter, defaultdict

# Internal heuristics (not external benchmarks)
LOW_WIN_RATE = 30.0      # percent
MIN_DEALS_FOR_RATE = 3   # deals before a per-group rate is flagged
CONCENTRATION = 40.0     # percent of losses sharing one reason
MIN_LOSSES_FOR_REASON = 3


class InputError(Exception):
    pass


def load_deals(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = f.read()
    except OSError as e:
        raise InputError(f"cannot read {path}: {e.strerror}")
    if not raw.strip():
        raise InputError(f"{path} is empty")
    try:
        data = json.loads(raw)
    except ValueError as e:
        raise InputError(f"{path} is not valid JSON ({e})")
    deals = data.get("deals") if isinstance(data, dict) else data
    if not isinstance(deals, list) or not deals:
        raise InputError("expected a non-empty JSON list of deals (or an object with a 'deals' list)")
    return deals


def rate(w, n):
    return round(100.0 * w / n, 1) if n else None


def group(deals, key):
    g = defaultdict(lambda: {"won": 0, "lost": 0})
    for d in deals:
        v = d.get(key)
        if isinstance(v, str) and v.strip():
            g[v.strip()][d["outcome"]] += 1
    rows = [{key: k, "won": v["won"], "lost": v["lost"], "total": v["won"] + v["lost"],
             "win_rate": rate(v["won"], v["won"] + v["lost"])} for k, v in g.items()]
    return sorted(rows, key=lambda r: (-r["win_rate"], -r["total"], r[key]))


def mean(xs):
    return round(sum(xs) / len(xs), 1) if xs else None


def analyze(raw):
    deals, skipped = [], []
    for i, d in enumerate(raw):
        if isinstance(d, dict) and d.get("outcome") in ("won", "lost"):
            deals.append(d)
        else:
            skipped.append({"row": i + 1, "value": json.dumps(d)[:80]})
    if not deals:
        raise InputError(f"no usable deals: {len(raw)} rows, none with outcome 'won' or 'lost'")

    wins = [d for d in deals if d["outcome"] == "won"]
    losses = [d for d in deals if d["outcome"] == "lost"]
    sizes = lambda ds: [d["deal_size"] for d in ds if isinstance(d.get("deal_size"), (int, float)) and not isinstance(d["deal_size"], bool)]
    cycles = lambda ds: [d["sales_cycle_days"] for d in ds if isinstance(d.get("sales_cycle_days"), (int, float)) and not isinstance(d["sales_cycle_days"], bool)]
    by_comp, by_seg = group(deals, "competitor"), group(deals, "segment")
    loss_reasons = Counter(str(d["loss_reason"]).strip() for d in losses if str(d.get("loss_reason") or "").strip())
    win_reasons = Counter(str(d["win_reason"]).strip() for d in wins if str(d.get("win_reason") or "").strip())

    missing = {"competitor": sum(1 for d in deals if not str(d.get("competitor") or "").strip()),
               "segment": sum(1 for d in deals if not str(d.get("segment") or "").strip()),
               "deal_size": len(deals) - len(sizes(deals)),
               "loss_reason (on lost deals)": sum(1 for d in losses if not str(d.get("loss_reason") or "").strip())}

    findings = []

    def add(rule, quote, fix):
        findings.append({"rule": rule, "input": quote, "fix": fix})

    for r in by_comp:
        if r["total"] >= MIN_DEALS_FOR_RATE and r["win_rate"] < LOW_WIN_RATE:
            reasons = Counter(str(d.get("loss_reason") or "").strip() for d in losses
                              if str(d.get("competitor") or "").strip() == r["competitor"] and str(d.get("loss_reason") or "").strip())
            top = reasons.most_common(1)
            why = f"; their most common loss reason is '{top[0][0]}' ({top[0][1]}x)" if top else ""
            add("low win rate vs competitor", f"{r['competitor']}: {r['won']}W/{r['lost']}L = {r['win_rate']:.0f}% (threshold {LOW_WIN_RATE:.0f}%, heuristic)",
                f"Review the {r['lost']} lost {r['competitor']} deals{why}; rewrite that battlecard (battlecard_generator.py) and rerun after the next quarter.")
    for r in by_seg:
        if r["total"] >= MIN_DEALS_FOR_RATE and r["win_rate"] < LOW_WIN_RATE:
            add("low win rate in segment", f"{r['segment']}: {r['won']}W/{r['lost']}L = {r['win_rate']:.0f}% (threshold {LOW_WIN_RATE:.0f}%, heuristic)",
                f"Decide whether to stop pursuing {r['segment']} or fix the fit; check the loss reasons for these deals first.")
    if len(losses) >= MIN_LOSSES_FOR_REASON and loss_reasons:
        reason, n = loss_reasons.most_common(1)[0]
        share = 100.0 * n / len(losses)
        if share >= CONCENTRATION:
            add("one loss reason dominates", f"'{reason}': {n} of {len(losses)} losses = {share:.0f}% (threshold {CONCENTRATION:.0f}%, heuristic)",
                f"Assign an owner to '{reason}' (product, pricing or sales) and set a target for the next quarter's loss share.")
    miss_lr = missing["loss_reason (on lost deals)"]
    if losses and miss_lr:
        add("lost deals without a reason", f"{miss_lr} of {len(losses)} lost deals have no loss_reason",
            'Fill "loss_reason" for every lost deal in the CRM export; reasons cannot be ranked with gaps.')

    notes = []
    if len(deals) < 20:
        notes.append(f"Only {len(deals)} usable deals: treat per-competitor and per-segment rates as directional (internal heuristic: 20+ deals).")

    res = {
        "summary": {"usable_deals": len(deals), "wins": len(wins), "losses": len(losses),
                    "win_rate": rate(len(wins), len(deals)),
                    "avg_won_deal_size": mean(sizes(wins)), "avg_lost_deal_size": mean(sizes(losses)),
                    "avg_won_cycle_days": mean(cycles(wins)), "avg_lost_cycle_days": mean(cycles(losses))},
        "read": {"rows": len(raw), "usable": len(deals), "skipped_no_outcome": skipped, "missing_fields": missing},
        "by_competitor": by_comp, "by_segment": by_seg,
        "win_reasons": dict(win_reasons.most_common(10)), "loss_reasons": dict(loss_reasons.most_common(10)),
        "notes": notes, "findings": findings,
    }
    res["verdict"] = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    res["next_actions"] = [f["fix"] for f in findings[:3]]
    res["artifact_markdown"] = to_markdown(res)
    return res


def fmt(v, prefix=""):
    return "n/a" if v is None else f"{prefix}{v:,.0f}"


def to_markdown(a):
    s = a["summary"]
    L = ["# Win/loss analysis", "",
         f"- Deals: {s['usable_deals']} ({s['wins']}W / {s['losses']}L), win rate {s['win_rate']:.0f}%",
         f"- Avg won size: {fmt(s['avg_won_deal_size'])}; avg lost size: {fmt(s['avg_lost_deal_size'])} (deals with deal_size only)",
         f"- Avg cycle days: won {fmt(s['avg_won_cycle_days'])}, lost {fmt(s['avg_lost_cycle_days'])}", "",
         "## By competitor", "", "| Competitor | Win rate | Won | Lost | Total |", "|---|---|---|---|---|"]
    L += [f"| {r['competitor']} | {r['win_rate']:.0f}% | {r['won']} | {r['lost']} | {r['total']} |" for r in a["by_competitor"]] or ["| (no competitor field) | | | | |"]
    L += ["", "## By segment", "", "| Segment | Win rate | Total |", "|---|---|---|"]
    L += [f"| {r['segment']} | {r['win_rate']:.0f}% | {r['total']} |" for r in a["by_segment"]] or ["| (no segment field) | | |"]
    L += ["", "## Loss reasons"] + ([f"- {k}: {v}" for k, v in a["loss_reasons"].items()] or ["- (none recorded)"])
    L += ["", "## Win reasons"] + ([f"- {k}: {v}" for k, v in a["win_reasons"].items()] or ["- (none recorded)"])
    return "\n".join(L)


def render_text(a, demo):
    out = (["DEMO DATA - not your deals", ""] if demo else []) + [a["artifact_markdown"], ""]
    r = a["read"]
    out.append(f"Read: {r['rows']} rows, {r['usable']} usable, {len(r['skipped_no_outcome'])} skipped (no won/lost outcome).")
    miss = {k: v for k, v in r["missing_fields"].items() if v}
    if miss:
        out.append("Missing: " + ", ".join(f"{k} on {v} deals" for k, v in miss.items()))
    for s in r["skipped_no_outcome"][:5]:
        out.append(f"  skipped row {s['row']}: {s['value']}")
    out += [f"Note: {n}" for n in a["notes"]]
    if a["findings"]:
        out += ["", "## Findings"]
        for i, f in enumerate(a["findings"], 1):
            out.append(f"{i}. {f['rule']}: {f['input']}\n   Fix: {f['fix']}")
        out += ["", "## Next actions"] + [f"{i}. {x}" for i, x in enumerate(a["next_actions"], 1)]
    out += ["", a["verdict"]]
    return "\n".join(out)


def demo_deals():
    rows = [("won", "CompA", 24000, "mid_market", "product_fit", None, 45), ("lost", "CompA", 36000, "enterprise", None, "missing_feature", 90),
            ("won", "CompB", 12000, "smb", "ease_of_use", None, 21), ("won", "CompB", 18000, "mid_market", "ease_of_use", None, 30),
            ("lost", "CompA", 48000, "enterprise", None, "price", 120), ("won", "status_quo", 8000, "smb", "time_savings", None, 14),
            ("lost", "CompC", 30000, "mid_market", None, "relationship", 60), ("won", "CompC", 24000, "mid_market", "product_fit", None, 35),
            ("lost", "status_quo", 6000, "smb", None, "no_budget", 45), ("won", "CompA", 42000, "enterprise", "product_fit", None, 75)]
    return [{"outcome": o, "competitor": c, "deal_size": s, "segment": g, "win_reason": w, "loss_reason": l, "sales_cycle_days": d}
            for o, c, s, g, w, l, d in rows]


def main():
    ap = argparse.ArgumentParser(description="Analyze win/loss data from your deal export (exit 0 clean, 1 findings, 2 bad input)")
    ap.add_argument("input", nargs="?", help="JSON file with deals")
    ap.add_argument("--input", dest="input_opt", help="same as positional")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", dest="json_alias", help="alias for --format json")
    ap.add_argument("--demo", action="store_true", help="use built-in DEMO DATA")
    a = ap.parse_args()
    f = "json" if a.json_alias else a.format
    path = a.input_opt or a.input
    try:
        if a.demo:
            raw = demo_deals()
        elif path:
            raw = load_deals(path)
        else:
            raise InputError("no input: pass a JSON deals file (see assets/sample_deals.json) or --demo")
        res = analyze(raw)
    except InputError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    if a.demo:
        res["demo"] = True
    print(json.dumps(res, indent=2) if f == "json" else render_text(res, a.demo))
    return 1 if res["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
