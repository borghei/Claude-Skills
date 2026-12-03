#!/usr/bin/env python3
"""
CAC (Customer Acquisition Cost) Calculator

Calculate per-channel and blended CAC from your own spend and conversion data.

Input (pick one):
  1. Two CSVs:  calculate_cac.py spend.csv conversions.csv
       spend.csv        columns: channel, spend            (extra columns ignored; rows per
                                                            channel are summed, e.g. one per month)
       conversions.csv  columns: channel, customers        (aggregate counts per channel)
                    or  columns: channel [, customer_id...] (one row per new customer; rows are counted)
  2. One CSV:   calculate_cac.py channels.csv
       columns: channel, spend, customers
  3. Totals:    calculate_cac.py --spend 40000 --customers 50
  4. Demo:      calculate_cac.py --demo   (labelled DEMO DATA)

Findings (exit 1):
  - a channel's or the blended CAC is above --max-cac
  - a channel has spend but zero customers (CAC cannot be computed)
  - a channel has customers but no spend row (attribution or tracking mismatch)
  - rows that could not be parsed (the totals would be wrong)

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import csv
import json
import sys
from typing import Dict, List, Optional, Tuple

SPEND_COLS = ("spend", "cost", "amount", "budget_spent")
COUNT_COLS = ("customers", "conversions", "new_customers", "customers_acquired", "count")

DEMO_DATA = [
    {"channel": "LinkedIn Ads", "spend": 15000.0, "customers": 10},
    {"channel": "Google Search", "spend": 12000.0, "customers": 20},
    {"channel": "SEO/Organic", "spend": 5000.0, "customers": 15},
    {"channel": "Partnerships", "spend": 3000.0, "customers": 5},
]


class InputError(Exception):
    """Unusable input: exit 2."""


def calculate_cac(total_spend: float, customers_acquired: int) -> Optional[float]:
    """CAC = spend / customers. None when there are no customers (undefined, not zero)."""
    if customers_acquired <= 0:
        return None
    return round(total_spend / customers_acquired, 2)


def calculate_channel_cac(channel_data: List[Dict]) -> Dict:
    """
    Calculate CAC per channel.

    Args:
        channel_data: list of dicts with 'channel', 'spend' (float or None when no spend row)
                      and 'customers' (int or None when no conversion row)
    Returns:
        {name: {spend, customers, cac}, ..., 'blended': {total_spend, total_customers, blended_cac}}
    """
    channels = {}
    total_spend = 0.0
    total_customers = 0
    for row in channel_data:
        spend = row.get("spend")
        customers = row.get("customers")
        cac = calculate_cac(spend, customers) if spend is not None and customers is not None else None
        channels[row["channel"]] = {"spend": spend, "customers": customers, "cac": cac}
        total_spend += spend or 0.0
        total_customers += customers or 0
    channels["blended"] = {
        "total_spend": round(total_spend, 2),
        "total_customers": total_customers,
        "blended_cac": calculate_cac(total_spend, total_customers),
    }
    return channels


# --------------------------------------------------------------------------- parsing

def _read_csv(path: str) -> Tuple[List[str], List[Dict[str, str]]]:
    try:
        with open(path, newline="", encoding="utf-8-sig") as fh:
            sample = fh.read()
    except FileNotFoundError:
        raise InputError(f"file not found: {path}")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {path}: {exc}")
    if not sample.strip():
        raise InputError(f"{path} is empty")
    reader = csv.DictReader(sample.splitlines())
    headers = [h.strip().lower() for h in (reader.fieldnames or []) if h is not None]
    rows = []
    for raw in reader:
        rows.append({(k or "").strip().lower(): (v or "").strip() if isinstance(v, str) else "" for k, v in raw.items()})
    return headers, rows


def _pick(headers: List[str], options: Tuple[str, ...]) -> Optional[str]:
    return next((h for h in options if h in headers), None)


def _number(text: str) -> Optional[float]:
    cleaned = text.replace("$", "").replace(",", "").replace("€", "").replace("£", "").strip()
    if not cleaned:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def parse_spend(path: str, problems: List[Dict], parsed: Dict) -> Dict[str, float]:
    headers, rows = _read_csv(path)
    if "channel" not in headers:
        raise InputError(f"{path}: no 'channel' column (found: {', '.join(headers) or 'none'})")
    col = _pick(headers, SPEND_COLS)
    if not col:
        raise InputError(f"{path}: no spend column (expected one of: {', '.join(SPEND_COLS)})")
    spend: Dict[str, float] = {}
    for i, row in enumerate(rows, start=2):
        name, value = row.get("channel", ""), _number(row.get(col, ""))
        if not name or value is None or value < 0:
            problems.append({"file": path, "line": i, "value": row.get(col, ""), "channel": name,
                             "reason": "missing channel" if not name else "spend is not a non-negative number"})
            continue
        spend[name] = spend.get(name, 0.0) + value
        parsed["spend_rows"] += 1
    return spend


def parse_conversions(path: str, problems: List[Dict], parsed: Dict) -> Dict[str, int]:
    headers, rows = _read_csv(path)
    if "channel" not in headers:
        raise InputError(f"{path}: no 'channel' column (found: {', '.join(headers) or 'none'})")
    col = _pick(headers, COUNT_COLS)
    counts: Dict[str, int] = {}
    for i, row in enumerate(rows, start=2):
        name = row.get("channel", "")
        if not name:
            problems.append({"file": path, "line": i, "value": "", "channel": "", "reason": "missing channel"})
            continue
        if col:
            value = _number(row.get(col, ""))
            if value is None or value < 0 or value != int(value):
                problems.append({"file": path, "line": i, "value": row.get(col, ""), "channel": name,
                                 "reason": f"{col} is not a whole non-negative number"})
                continue
            counts[name] = counts.get(name, 0) + int(value)
        else:
            counts[name] = counts.get(name, 0) + 1  # one row per acquired customer
        parsed["conversion_rows"] += 1
    parsed["conversion_mode"] = f"summed '{col}' column" if col else "counted one row per customer"
    return counts


def parse_combined(path: str, problems: List[Dict], parsed: Dict) -> Tuple[Dict[str, float], Dict[str, int]]:
    headers, rows = _read_csv(path)
    scol, ccol = _pick(headers, SPEND_COLS), _pick(headers, COUNT_COLS)
    if "channel" not in headers or not scol or not ccol:
        raise InputError(f"{path}: a single CSV needs channel, spend and customers columns "
                         f"(found: {', '.join(headers) or 'none'}); or pass spend.csv conversions.csv")
    spend: Dict[str, float] = {}
    counts: Dict[str, int] = {}
    for i, row in enumerate(rows, start=2):
        name, s, c = row.get("channel", ""), _number(row.get(scol, "")), _number(row.get(ccol, ""))
        bad = None
        if not name:
            bad = ("", "missing channel")
        elif s is None or s < 0:
            bad = (row.get(scol, ""), "spend is not a non-negative number")
        elif c is None or c < 0 or c != int(c):
            bad = (row.get(ccol, ""), f"{ccol} is not a whole non-negative number")
        if bad:
            problems.append({"file": path, "line": i, "value": bad[0], "channel": name, "reason": bad[1]})
            continue
        spend[name] = spend.get(name, 0.0) + s
        counts[name] = counts.get(name, 0) + int(c)
        parsed["spend_rows"] += 1
        parsed["conversion_rows"] += 1
    parsed["conversion_mode"] = f"summed '{ccol}' column"
    return spend, counts


# --------------------------------------------------------------------------- analysis

def money(v: Optional[float]) -> str:
    return "n/a" if v is None else f"${v:,.2f}"


def analyse(spend: Dict[str, float], counts: Dict[str, int], max_cac: Optional[float]) -> Dict:
    names = list(dict.fromkeys(list(spend) + list(counts)))
    data = [{"channel": n, "spend": spend.get(n), "customers": counts.get(n)} for n in names]
    flat = calculate_channel_cac(data)
    results = {"blended": flat.pop("blended"), "channels": flat}
    findings = []
    for name, d in results["channels"].items():
        s, c, cac = d["spend"], d["customers"], d["cac"]
        if s is None:
            findings.append({
                "rule": "conversions-without-spend", "channel": name, "value": f"{c} customers, no spend row",
                "impact": 0.0,
                "message": f"{name}: {c} customers but no spend row, so its CAC is unknown and the blended CAC is understated.",
                "fix": f"Add a spend row for '{name}' (use 0 only if it truly cost nothing), or fix the channel name "
                       f"so it matches the spelling in the spend file.",
            })
        elif not c:
            findings.append({
                "rule": "spend-without-customers", "channel": name,
                "value": f"{money(s)} spend, {0 if c == 0 else 'no'} customers",
                "impact": s,
                "message": f"{name}: {money(s)} spent and no customers attributed, so CAC cannot be computed.",
                "fix": f"Check that conversions for '{name}' are tagged with that channel name; if the tagging is "
                       f"right, pause it or cap its budget until it produces a customer.",
            })
        elif max_cac is not None and cac > max_cac:
            need = -(-s // max_cac)  # ceil
            findings.append({
                "rule": "cac-above-max", "channel": name, "value": money(cac), "threshold": money(max_cac),
                "impact": round(s - c * max_cac, 2),
                "message": f"{name}: CAC {money(cac)} ({money(s)} / {c}) is above --max-cac {money(max_cac)}.",
                "fix": f"Either cut {name} spend to {money(c * max_cac)} at the current {c} customers "
                       f"(-{money(s - c * max_cac)}), or reach {int(need)} customers at the current spend.",
            })
    b = results["blended"]
    if max_cac is not None and b["blended_cac"] is not None and b["blended_cac"] > max_cac:
        findings.append({
            "rule": "blended-cac-above-max", "channel": "blended", "value": money(b["blended_cac"]),
            "threshold": money(max_cac), "impact": round(b["total_spend"] - b["total_customers"] * max_cac, 2),
            "message": f"Blended CAC {money(b['blended_cac'])} is above --max-cac {money(max_cac)}.",
            "fix": f"Total spend must fall to {money(b['total_customers'] * max_cac)} at {b['total_customers']} "
                   f"customers; start with the channels flagged above.",
        })
    ranked = sorted(results["channels"].items(), key=lambda kv: (kv[1]["cac"] is None, -(kv[1]["cac"] or 0)))
    return {"results": results, "findings": findings, "ranked": ranked}


def next_actions(findings: List[Dict], parse_problems: List[Dict]) -> List[str]:
    acts = []
    if parse_problems:
        acts.append((float("inf"), f"Fix the {len(parse_problems)} unparsed row(s) listed above and re-run; "
                                   f"the totals exclude them."))
    per_channel = any(f["rule"] == "cac-above-max" for f in findings)
    for f in findings:
        if f["rule"] == "blended-cac-above-max" and per_channel:
            continue  # the per-channel fixes are the concrete way to move the blended number
        acts.append((f.get("impact") or 0.0, f["fix"]))
    acts.sort(key=lambda a: -a[0])
    return [a[1] for a in acts[:3]]


def build_report(spend, counts, problems, parsed, max_cac, demo) -> Dict:
    a = analyse(spend, counts, max_cac)
    for p in problems:
        a["findings"].insert(0, {
            "rule": "unparsed-row", "channel": p["channel"], "value": p["value"],
            "message": f"{p['file']} line {p['line']}: {p['reason']} (value: '{p['value']}'); row skipped.",
            "fix": f"Correct line {p['line']} of {p['file']} so the value is a plain number (e.g. 1200 or 1200.50).",
        })
    n = len(a["findings"])
    verdict = "PASS" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}"
    return {
        "verdict": verdict,
        "demo": demo,
        "parsed": {**parsed, "channels": len(a["results"]["channels"]), "unparsed_rows": len(problems)},
        "max_cac": max_cac,
        "channels": [{"channel": k, **v} for k, v in a["ranked"]],
        "blended": a["results"]["blended"],
        "findings": [{k: v for k, v in f.items() if k != "impact"} for f in a["findings"]],
        "next_actions": next_actions(a["findings"], problems),
    }


def print_text(r: Dict) -> None:
    if r["demo"]:
        print("DEMO DATA - illustrative numbers, not yours. Pass your CSVs to calculate your CAC.\n")
    p = r["parsed"]
    print("CAC REPORT")
    print(f"Read: {p['source']}")
    print(f"  {p['spend_rows']} spend row(s), {p['conversion_rows']} conversion row(s)"
          + (f" ({p['conversion_mode']})" if p.get("conversion_mode") else "")
          + f", {p['channels']} channel(s), {p['unparsed_rows']} row(s) could not be parsed")
    if r["max_cac"] is not None:
        print(f"  Threshold: --max-cac {money(r['max_cac'])} (your target)")
    print()
    print("| Channel | Spend | Customers | CAC |")
    print("|---|---:|---:|---:|")
    for c in r["channels"]:
        cust = "none" if c["customers"] is None else c["customers"]
        print(f"| {c['channel']} | {money(c['spend']) if c['spend'] is not None else 'no spend row'} | {cust} | {money(c['cac'])} |")
    b = r["blended"]
    print(f"| **Blended** | {money(b['total_spend'])} | {b['total_customers']} | {money(b['blended_cac'])} |")
    if r["findings"]:
        print("\nFindings")
        for i, f in enumerate(r["findings"], 1):
            print(f"  {i}. [{f['rule']}] {f['message']}")
            print(f"     Fix: {f['fix']}")
    if r["next_actions"]:
        print("\nNext actions")
        for i, a in enumerate(r["next_actions"], 1):
            print(f"  {i}. {a}")
    print(f"\n{r['verdict']}")


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Per-channel and blended CAC from your spend and conversion data.",
        epilog="Exit codes: 0 no findings, 1 findings (CAC above --max-cac or a data problem), 2 unusable input.")
    ap.add_argument("files", nargs="*", metavar="CSV",
                    help="spend.csv conversions.csv, or one CSV with channel,spend,customers")
    ap.add_argument("--spend", type=float, help="total spend (with --customers, for a single blended CAC)")
    ap.add_argument("--customers", type=int, help="customers acquired (with --spend)")
    ap.add_argument("--max-cac", type=float, help="flag any channel or blended CAC above this value")
    ap.add_argument("--demo", action="store_true", help="run on built-in illustrative numbers (labelled DEMO DATA)")
    ap.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    args = ap.parse_args()
    fmt = "json" if args.json else args.format

    problems: List[Dict] = []
    parsed = {"source": "", "spend_rows": 0, "conversion_rows": 0}
    try:
        if args.max_cac is not None and args.max_cac <= 0:
            raise InputError("--max-cac must be greater than 0")
        if args.demo:
            spend = {d["channel"]: d["spend"] for d in DEMO_DATA}
            counts = {d["channel"]: d["customers"] for d in DEMO_DATA}
            parsed.update(source="built-in demo data", spend_rows=len(DEMO_DATA), conversion_rows=len(DEMO_DATA))
        elif args.spend is not None or args.customers is not None:
            if args.files:
                raise InputError("use either CSV files or --spend/--customers, not both")
            if args.spend is None or args.customers is None:
                raise InputError("--spend and --customers must be given together")
            if args.spend < 0 or args.customers < 0:
                raise InputError("--spend and --customers must be non-negative")
            spend, counts = {"all channels": args.spend}, {"all channels": args.customers}
            parsed.update(source=f"--spend {args.spend:g} --customers {args.customers}", spend_rows=1, conversion_rows=1)
        elif len(args.files) == 2:
            spend = parse_spend(args.files[0], problems, parsed)
            counts = parse_conversions(args.files[1], problems, parsed)
            parsed["source"] = f"{args.files[0]} (spend), {args.files[1]} (conversions)"
        elif len(args.files) == 1:
            spend, counts = parse_combined(args.files[0], problems, parsed)
            parsed["source"] = args.files[0]
        else:
            raise InputError("give spend.csv conversions.csv, one combined CSV, --spend/--customers, or --demo")
        if not spend and not counts:
            raise InputError("no data rows" if not problems else "no usable rows: every row failed to parse")
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2

    report = build_report(spend, counts, problems, parsed, args.max_cac, args.demo)
    if fmt == "json":
        print(json.dumps(report, indent=2))
    else:
        print_text(report)
    return 1 if report["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
