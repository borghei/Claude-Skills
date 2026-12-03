#!/usr/bin/env python3
"""
deal_velocity_analyzer.py - deal-desk velocity from a CRM CSV export.

Required columns: deal_id, submitted_at. Optional: decision_at, approval_status, approver,
discount_pct, acv, sla_target_business_days. Reports what was read and what could not be parsed,
then findings against the thresholds in SKILL.md (internal heuristics, not external benchmarks).

Business days are counted Monday to Friday with fractional days; public holidays are not excluded.

Exit codes: 0 no findings, 1 findings, 2 unusable input (missing file, empty, missing columns,
no parseable submitted_at).

Usage:
    python3 deal_velocity_analyzer.py deals.csv
    python3 deal_velocity_analyzer.py --deals deals.csv --as-of 2026-05-27 --format json
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Heuristic thresholds (from SKILL.md "Key metrics"; internal rules of thumb)
MEDIAN_WARN_BD, P90_WARN_BD = 3.0, 7.0
APPROVAL_HIGH_PCT, APPROVAL_LOW_PCT = 95.0, 40.0
STUCK_BD, STUCK_COUNT_WARN = 7.0, 5
MIN_N_BOTTLENECK, MIN_N_OUTLIER = 3, 5
STATUSES = {"approved", "declined", "countered", "pending"}


def parse_dt(s: str | None) -> datetime | None:
    if not s or not s.strip():
        return None
    try:
        d = datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def business_days(start: datetime, end: datetime) -> float:
    """Weekday time (Mon-Fri) between two instants, in days."""
    if end <= start:
        return 0.0
    total, cur = 0.0, start
    while cur < end:
        nxt = min(end, (cur + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0))
        if cur.weekday() < 5:
            total += (nxt - cur).total_seconds() / 86400
        cur = nxt
    return round(total, 2)


def pct(values: list[float], p: float) -> float:
    s = sorted(values)
    k = (len(s) - 1) * p / 100.0
    f = int(k)
    c = min(f + 1, len(s) - 1)
    return s[f] + (s[c] - s[f]) * (k - f)


def num(v: str | None):
    try:
        return float(str(v).replace(",", "").replace("$", "").replace("%", "").strip())
    except ValueError:
        return None


def load(path: Path):
    text = path.read_text(encoding="utf-8-sig")
    if not text.strip():
        raise ValueError("file is empty")
    reader = csv.DictReader(text.splitlines())
    cols = [c.strip() for c in (reader.fieldnames or [])]
    need = {"deal_id", "submitted_at"} - set(cols)
    if need:
        raise ValueError("missing required column(s): " + ", ".join(sorted(need)) + f" (found: {', '.join(cols) or 'none'})")
    rows = [{(k or "").strip(): (v or "").strip() for k, v in r.items()} for r in reader]
    if not rows:
        raise ValueError("header only, no deal rows")
    return rows


def analyze(rows: list[dict], as_of: datetime, default_sla: float) -> dict:
    issues: list[dict] = []
    deals = []
    for i, r in enumerate(rows, start=2):  # line number in the file
        sub, dec = parse_dt(r.get("submitted_at")), parse_dt(r.get("decision_at"))
        ref = f"line {i} (deal {r.get('deal_id') or '?'})"
        if r.get("submitted_at") and not sub:
            issues.append({"rule": "unparseable submitted_at", "quote": f"{ref}: submitted_at={r['submitted_at']}",
                           "fix": "use ISO 8601, e.g. 2026-05-04T09:30:00Z"})
        if r.get("decision_at") and not dec:
            issues.append({"rule": "unparseable decision_at", "quote": f"{ref}: decision_at={r['decision_at']}",
                           "fix": "use ISO 8601, e.g. 2026-05-05T14:00:00Z"})
        if sub and dec and dec < sub:
            issues.append({"rule": "decision before submission", "quote": f"{ref}: {r['submitted_at']} -> {r['decision_at']}",
                           "fix": "swap or correct the timestamps; the row is excluded from timing"})
        status = (r.get("approval_status") or ("pending" if not dec else "")).lower()
        if status and status not in STATUSES:
            issues.append({"rule": "unknown approval_status", "quote": f"{ref}: approval_status={r['approval_status']}",
                           "fix": "use one of approved, declined, countered, pending"})
        deals.append({"id": r.get("deal_id", ""), "sub": sub, "dec": dec, "status": status,
                      "approver": r.get("approver", ""), "disc": num(r.get("discount_pct")),
                      "acv": num(r.get("acv")), "sla": num(r.get("sla_target_business_days")),
                      "bad_order": bool(sub and dec and dec < sub)})
    usable = [d for d in deals if d["sub"]]
    if not usable:
        raise ValueError("no row has a parseable submitted_at")
    decided = [d for d in usable if d["dec"] and not d["bad_order"]]
    pending = [d for d in usable if not d["dec"]]
    ttd = [business_days(d["sub"], d["dec"]) for d in decided]
    out: dict = {
        "rows_read": len(rows), "rows_usable": len(usable), "decided": len(decided), "pending": len(pending),
        "approved": sum(d["status"] == "approved" for d in decided),
        "declined": sum(d["status"] == "declined" for d in decided),
        "countered": sum(d["status"] == "countered" for d in decided),
        "median_bd": round(statistics.median(ttd), 2) if ttd else None,
        "p90_bd": round(pct(ttd, 90), 2) if ttd else None,
        "approval_rate_pct": None, "sla_breaches": None,
    }
    if decided:
        out["approval_rate_pct"] = round(100 * out["approved"] / len(decided), 1)
    with_sla = [(d, t) for d, t in zip(decided, ttd) if d["sla"]]
    out["sla_breaches"] = {"checked": len(with_sla), "breached": sum(t > d["sla"] for d, t in with_sla)}
    if len(with_sla) < len(decided):
        issues.append({"rule": "sla_target_business_days missing", "quote": f"{len(decided) - len(with_sla)} of {len(decided)} decided deals",
                       "fix": "add sla_target_business_days per deal to measure breaches; those deals are not counted"})

    by_ap = defaultdict(list)
    for d, t in zip(decided, ttd):
        if d["approver"]:
            by_ap[d["approver"]].append(t)
    out["approvers"] = {}
    for ap, ts in by_ap.items():
        med = round(statistics.median(ts), 2)
        out["approvers"][ap] = {"count": len(ts), "median_bd": med, "p90_bd": round(pct(ts, 90), 2),
                                "bottleneck": bool(out["median_bd"] and len(ts) >= MIN_N_BOTTLENECK and med > 1.5 * out["median_bd"])}

    aging = []
    for d in pending:
        age = business_days(d["sub"], as_of)
        sla = d["sla"] or default_sla
        if age > sla:
            aging.append({"deal_id": d["id"], "approver": d["approver"], "acv": d["acv"], "age_bd": age,
                          "sla_bd": sla, "sla_from_file": bool(d["sla"])})
    aging.sort(key=lambda x: -x["age_bd"])
    out["aging"] = aging
    discs = [d["disc"] for d in decided if d["disc"]]
    out["discounts"] = {"count": len(discs)}
    outliers = []
    if discs:
        out["discounts"].update(median=round(statistics.median(discs), 1), mean=round(statistics.mean(discs), 1),
                                p90=round(pct(discs, 90), 1))
    if len(discs) >= MIN_N_OUTLIER:
        sd = statistics.stdev(discs)
        thr = statistics.mean(discs) + 2 * sd
        out["discounts"]["stdev"] = round(sd, 1)
        out["discounts"]["outlier_threshold"] = round(thr, 1)
        outliers = [{"deal_id": d["id"], "discount_pct": d["disc"], "approver": d["approver"], "acv": d["acv"]}
                    for d in decided if d["disc"] and d["disc"] > thr]
    out["discount_outliers"] = outliers

    F = issues
    if out["median_bd"] is not None and out["median_bd"] > MEDIAN_WARN_BD:
        F.append({"rule": f"median time-to-decision > {MEDIAN_WARN_BD:g} bd (heuristic)", "quote": f"median {out['median_bd']} bd",
                  "fix": "cut approver hops: raise thresholds or delegate so fewer deals reach the slowest approver"})
    if out["p90_bd"] is not None and out["p90_bd"] > P90_WARN_BD:
        F.append({"rule": f"p90 time-to-decision > {P90_WARN_BD:g} bd (heuristic)", "quote": f"p90 {out['p90_bd']} bd",
                  "fix": "review the slowest decisions for missing packet info and add a backup approver"})
    ar = out["approval_rate_pct"]
    if ar is not None and len(decided) >= MIN_N_OUTLIER and (ar > APPROVAL_HIGH_PCT or ar < APPROVAL_LOW_PCT):
        F.append({"rule": f"approval rate outside {APPROVAL_LOW_PCT:g}-{APPROVAL_HIGH_PCT:g}% (heuristic)", "quote": f"{ar}% of {len(decided)} decided",
                  "fix": "above: thresholds are too low, tighten them; below: policy is too strict or reps do not understand it, sample declined deals"})
    for ap, i in out["approvers"].items():
        if i["bottleneck"]:
            F.append({"rule": "approver median > 1.5x desk median", "quote": f"{ap}: median {i['median_bd']} bd over {i['count']} deals vs desk {out['median_bd']} bd",
                      "fix": f"add a delegate or raise the threshold that routes deals to {ap}"})
    if len([a for a in aging if a["age_bd"] > STUCK_BD]) > STUCK_COUNT_WARN:
        F.append({"rule": f"more than {STUCK_COUNT_WARN} deals stuck > {STUCK_BD:g} bd (heuristic)", "quote": f"{len([a for a in aging if a['age_bd'] > STUCK_BD])} deals",
                  "fix": "escalate the oldest pending deals today: " + ", ".join(a["deal_id"] for a in aging[:3])})
    if out["sla_breaches"]["breached"]:
        b = out["sla_breaches"]
        F.append({"rule": "decisions over their SLA", "quote": f"{b['breached']} of {b['checked']} deals with an SLA",
                  "fix": "publish SLA aging to leadership and escalate deals at 80% of SLA"})
    for a in aging[:5]:
        F.append({"rule": "pending past SLA", "quote": f"{a['deal_id']}: {a['age_bd']} bd old, SLA {a['sla_bd']:g} bd"
                  + ("" if a["sla_from_file"] else " (default SLA, none in file)"),
                  "fix": f"decide or escalate {a['deal_id']}" + (f" with {a['approver']}" if a["approver"] else "")})
    for o in outliers[:5]:
        F.append({"rule": "discount outlier (> mean + 2 stdev)", "quote": f"{o['deal_id']}: {o['discount_pct']:g}% vs threshold {out['discounts']['outlier_threshold']}%",
                  "fix": f"review {o['deal_id']} for a missing quid pro quo and whether the approval matched the matrix"})
    out["findings"] = F
    prio = ["pending past SLA", "decisions over their SLA"]
    out["next_actions"] = list(dict.fromkeys(f["fix"] for f in sorted(F, key=lambda f: (f["rule"] not in prio, 0))))[:3]
    out["verdict"] = f"FIX {len(F)} issue(s)" if F else "PASS: velocity within the heuristic thresholds"
    return out


def render(a: dict) -> str:
    o = [f"# Deal Desk Velocity", "",
         f"Read {a['rows_read']} rows: {a['rows_usable']} usable, {a['decided']} decided, {a['pending']} pending.", ""]
    if a["decided"]:
        o.append(f"- Time to decision (business days, Mon-Fri, no holidays): median {a['median_bd']}, p90 {a['p90_bd']}")
        o.append(f"- Approved {a['approved']}, declined {a['declined']}, countered {a['countered']} (approval rate {a['approval_rate_pct']}%)")
        b = a["sla_breaches"]
        o.append(f"- SLA breaches: {b['breached']} of {b['checked']} deals that carry an SLA")
    else:
        o.append("- No decided deals: timing and approval metrics are not available.")
    if a["approvers"]:
        o += ["", "| Approver | Decisions | Median bd | p90 bd | Bottleneck |", "|---|---|---|---|---|"]
        o += [f"| {k} | {v['count']} | {v['median_bd']} | {v['p90_bd']} | {'yes' if v['bottleneck'] else 'no'} |"
              for k, v in sorted(a["approvers"].items(), key=lambda x: -x[1]["count"])]
    d = a["discounts"]
    if d["count"]:
        o += ["", f"Discounts on {d['count']} decided deals: median {d['median']}%, mean {d['mean']}%, p90 {d['p90']}%"
              + ("" if "stdev" in d else f" (outlier test needs {MIN_N_OUTLIER}+ deals)")]
    if a["findings"]:
        o += ["", "## Findings", ""]
        o += [f"- [{f['rule']}] {f['quote']} -> fix: {f['fix']}" for f in a["findings"]]
    if a["next_actions"]:
        o += ["", "## Next actions", ""] + [f"{i}. {x}" for i, x in enumerate(a["next_actions"], 1)]
    o += ["", a["verdict"]]
    return "\n".join(o)


def main() -> int:
    ap = argparse.ArgumentParser(description="Analyze deal-desk velocity from a CRM CSV export",
                                 epilog="Exit: 0 clean, 1 findings, 2 unusable input.")
    ap.add_argument("deals_file", nargs="?", help="CSV file (or use --deals)")
    ap.add_argument("--deals", help="CSV file of deals")
    ap.add_argument("--as-of", help="reference 'now' for aging, ISO 8601 date or datetime (default: current time)")
    ap.add_argument("--default-sla", type=float, default=2.0,
                    help="business days used for pending deals with no sla_target_business_days (default 2, heuristic)")
    ap.add_argument("--format", "--fmt", dest="format", choices=["text", "markdown", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--output", help="write output to this file")
    args = ap.parse_args()
    path = args.deals or args.deals_file
    if not path:
        print("error: give a deals CSV file", file=sys.stderr)
        return 2
    as_of = datetime.now(timezone.utc)
    if args.as_of:
        as_of = parse_dt(args.as_of)
        if not as_of:
            print(f"error: invalid --as-of: {args.as_of}", file=sys.stderr)
            return 2
    try:
        res = analyze(load(Path(path)), as_of, args.default_sla)
    except (OSError, UnicodeDecodeError, ValueError, csv.Error) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out = json.dumps(res, indent=2, default=str) if (args.json or args.format == "json") else render(res)
    if args.output:
        Path(args.output).write_text(out, encoding="utf-8")
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    return 1 if res["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
