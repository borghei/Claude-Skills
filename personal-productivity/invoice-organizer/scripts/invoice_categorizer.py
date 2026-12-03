#!/usr/bin/env python3
"""
Invoice Categorizer — categorize a CSV of invoices/receipts, detect duplicates,
produce monthly totals per category and per vendor.

Usage:
    python invoice_categorizer.py receipts.csv
    python invoice_categorizer.py receipts.csv --rules my-rules.json
    python invoice_categorizer.py receipts.csv --format json

Exit codes: 0 clean, 1 findings, 2 unusable input.
"""

import argparse
import csv
import json
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path


DEFAULT_RULES_PATH = Path(__file__).resolve().parent.parent / "assets" / "category_rules.json"


class InputError(Exception):
    """Unusable input: reported as one line, exit 2."""


def load_rules(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise InputError(f"rules file not found: {path}")
    except (json.JSONDecodeError, UnicodeDecodeError, OSError) as e:
        raise InputError(f"rules file unreadable ({path}): {e}")
    rules = data.get("rules") if isinstance(data, dict) else None
    if not isinstance(rules, list) or not rules:
        raise InputError(f"rules file has no non-empty 'rules' list: {path}")
    for i, r in enumerate(rules):
        if not isinstance(r, dict) or not isinstance(r.get("match"), list) or not r.get("category"):
            raise InputError(f"rules[{i}] needs a 'category' and a 'match' list")
    return data


DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%d/%m/%Y", "%m-%d-%Y", "%d-%m-%Y")


def parse_date(s):
    s = (s or "").strip()
    if not s:
        return None
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def is_ambiguous_date(s):
    """True when day/month order changes the date (e.g. 03/04/2026)."""
    s = (s or "").strip()
    m = re.match(r"^(\d{1,2})[/-](\d{1,2})[/-]\d{4}$", s)
    return bool(m) and int(m.group(1)) <= 12 and int(m.group(2)) <= 12 and m.group(1) != m.group(2)


def parse_amount(s):
    """Return a float, or None when the cell is blank or not a number."""
    if s is None:
        return None
    t = str(s).strip()
    if not t:
        return None
    neg = t.startswith("(") and t.endswith(")") or t.startswith("-") or t.endswith("-")
    t = re.sub(r"[^\d.,]", "", t)
    if not re.search(r"\d", t):
        return None
    if "," in t and "." in t:
        if t.rfind(",") > t.rfind("."):
            t = t.replace(".", "").replace(",", ".")
        else:
            t = t.replace(",", "")
    elif "," in t:
        head, _, tail = t.rpartition(",")
        t = head.replace(",", "") + "." + tail if len(tail) in (1, 2) else t.replace(",", "")
    try:
        v = float(t)
    except ValueError:
        return None
    return -v if neg else v


def categorize(vendor, description, rules):
    haystack = f"{vendor or ''} {description or ''}".lower()
    for rule in rules.get("rules", []):
        for keyword in rule.get("match", []):
            if keyword.lower() in haystack:
                return {
                    "category": rule.get("category", "uncategorized"),
                    "tax_bucket": rule.get("tax_bucket", ""),
                }
    return {"category": "uncategorized", "tax_bucket": ""}


def detect_duplicates(rows, day_window=3):
    """Pairs of rows with same vendor + same amount within `day_window` days."""
    suspect = []
    by_key = defaultdict(list)
    for row in rows:
        if row["amount"] is None or not row["vendor"].strip():
            continue
        by_key[(row["vendor"].strip().lower(), round(row["amount"], 2))].append(row)
    for (vendor, amt), items in by_key.items():
        if len(items) < 2 or amt == 0:
            continue
        dated = sorted([i for i in items if i["date_obj"]], key=lambda r: r["date_obj"])
        for a, b in zip(dated, dated[1:]):
            delta = (b["date_obj"] - a["date_obj"]).days
            if delta <= day_window:
                suspect.append({
                    "vendor": vendor, "amount": amt,
                    "first": str(a["date_obj"]), "second": str(b["date_obj"]),
                    "delta_days": delta,
                    "lines": [a["line"], b["line"]],
                    "fix": f"Rows {a['line']} and {b['line']} look like one charge; delete one row if it was entered twice.",
                })
    return suspect


REQUIRED = ("date", "vendor", "amount")


def read_rows(csv_path):
    try:
        text = Path(csv_path).read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise InputError(f"file not found: {csv_path}")
    except (UnicodeDecodeError, OSError) as e:
        raise InputError(f"cannot read {csv_path} as UTF-8 text: {e}")
    if not text.strip():
        raise InputError(f"{csv_path} is empty")
    reader = csv.DictReader(text.splitlines())
    headers = [(h or "").lower().strip() for h in (reader.fieldnames or [])]
    missing = [c for c in REQUIRED if c not in headers]
    if missing:
        raise InputError(f"{csv_path} is missing column(s): {', '.join(missing)} (header was: {', '.join(headers)[:80]})")
    out = []
    for n, raw in enumerate(reader, start=2):
        out.append((n, {(k or "").lower().strip(): (v or "") for k, v in raw.items() if k is not None}))
    if not out:
        raise InputError(f"{csv_path} has a header but no data rows")
    return out


def suggest_rule(vendor):
    word = vendor.strip().lower()
    if not word:
        return "Fill in the vendor cell, then add a rule."
    return f'Add to your rules file: {{"category": "<category>", "tax_bucket": "<bucket>", "match": ["{word}"]}}'


def process(csv_path, rules):
    rows = []
    bad_amount, bad_date, ambiguous = [], [], 0
    for line, row in read_rows(csv_path):
        row["line"] = line
        raw_amount, raw_date = row.get("amount", ""), row.get("date", "")
        row["amount"] = parse_amount(raw_amount)
        row["date_obj"] = parse_date(raw_date)
        vendor = row.get("vendor", "").strip()
        if row["amount"] is None:
            bad_amount.append({"line": line, "value": raw_amount, "vendor": vendor,
                               "fix": f"Row {line}: put a number in the amount cell (was {raw_amount!r})."})
        if row["date_obj"] is None:
            bad_date.append({"line": line, "value": raw_date, "vendor": vendor,
                             "fix": f"Row {line}: use YYYY-MM-DD in the date cell (was {raw_date!r})."})
        elif is_ambiguous_date(raw_date):
            ambiguous += 1
        cat = categorize(vendor, row.get("description"), rules)
        row["category"], row["tax_bucket"] = cat["category"], cat["tax_bucket"]
        rows.append(row)

    by_category, by_vendor = defaultdict(float), defaultdict(float)
    by_month = defaultdict(lambda: defaultdict(float))
    uncategorized = []
    for row in rows:
        amt = row["amount"]
        if amt is None:
            continue
        by_category[row["category"]] += amt
        by_vendor[row.get("vendor", "").strip()] += amt
        if row["date_obj"]:
            by_month[row["date_obj"].strftime("%Y-%m")][row["category"]] += amt
        if row["category"] == "uncategorized":
            uncategorized.append({
                "line": row["line"],
                "date": str(row["date_obj"]) if row["date_obj"] else "",
                "vendor": row.get("vendor", ""),
                "description": row.get("description", ""),
                "amount": amt,
                "fix": suggest_rule(row.get("vendor", "")),
            })
    duplicates = detect_duplicates(rows)
    parsed = sum(1 for r in rows if r["amount"] is not None and r["date_obj"])
    issues = len(uncategorized) + len(duplicates) + len(bad_amount) + len(bad_date)
    return {
        "verdict": "PASS" if issues == 0 else f"FIX {issues} issue{'s' if issues != 1 else ''}",
        "rows_read": len(rows),
        "rows_fully_parsed": parsed,
        "unparseable_amounts": bad_amount,
        "unparseable_dates": bad_date,
        "ambiguous_dates": ambiguous,
        "totals_by_category": [{"category": c, "total": round(t, 2)}
                               for c, t in sorted(by_category.items(), key=lambda kv: -kv[1])],
        "totals_by_vendor": [{"vendor": v, "total": round(t, 2)}
                             for v, t in sorted(by_vendor.items(), key=lambda kv: -kv[1])[:25]],
        "totals_by_month": {m: [{"category": c, "total": round(t, 2)}
                                for c, t in sorted(cats.items(), key=lambda kv: -kv[1])]
                            for m, cats in sorted(by_month.items())},
        "uncategorized": uncategorized,
        "duplicates_suspected": duplicates,
        "next_actions": next_actions(bad_amount, bad_date, duplicates, uncategorized),
    }


def next_actions(bad_amount, bad_date, duplicates, uncategorized):
    acts = []
    if bad_amount or bad_date:
        acts.append("Fix the unreadable amount/date cells first; those rows are left out of totals or months.")
    if duplicates:
        acts.append("Check each suspected duplicate and delete the extra row from the CSV.")
    if uncategorized:
        acts.append("Add rules for the uncategorized vendors, then re-run.")
    return acts[:3]


def render_human(r):
    L = [f"Read {r['rows_read']} rows; {r['rows_fully_parsed']} had a valid date and amount.", ""]
    L.append("Totals by category:")
    for e in r["totals_by_category"]:
        L.append(f"  {e['category']:<24} {e['total']:>10.2f}")
    L += ["", "Top vendors:"]
    for e in r["totals_by_vendor"][:10]:
        L.append(f"  {(e['vendor'] or '(blank)')[:30]:<32}{e['total']:>10.2f}")
    if r["totals_by_month"]:
        L += ["", "By month:"]
        for m, cats in r["totals_by_month"].items():
            L.append(f"  {m}: {sum(c['total'] for c in cats):>10.2f}")
    for key, title in (("unparseable_amounts", "Unreadable amounts"), ("unparseable_dates", "Unreadable dates (still in category and vendor totals, left out of By month)")):
        if r[key]:
            L += ["", f"{title} ({len(r[key])}):"]
            L += [f"  {x['fix']}" for x in r[key][:10]]
    if r["ambiguous_dates"]:
        L += ["", f"Note: {r['ambiguous_dates']} slash date(s) could be day-first or month-first and are read as MM/DD/YYYY; use YYYY-MM-DD to be sure."]
    if r["uncategorized"]:
        L += ["", f"Uncategorized ({len(r['uncategorized'])}):"]
        for x in r["uncategorized"][:10]:
            L.append(f"  row {x['line']}: {x['vendor'][:24]!r} {x['amount']:.2f}  -> {x['fix']}")
        if len(r["uncategorized"]) > 10:
            L.append(f"  ... and {len(r['uncategorized']) - 10} more")
    if r["duplicates_suspected"]:
        L += ["", f"Suspected duplicates ({len(r['duplicates_suspected'])}, same vendor and amount within 3 days; heuristic):"]
        for d in r["duplicates_suspected"]:
            L.append(f"  {d['vendor'][:24]} {d['amount']:.2f}  {d['first']} / {d['second']} -> {d['fix']}")
    if r["next_actions"]:
        L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", r["verdict"]]
    return "\n".join(L)


def main():
    parser = argparse.ArgumentParser(
        description="Categorize a CSV of invoices/receipts (columns date,vendor,amount; description optional). "
                    "Exit 0 clean, 1 findings, 2 unusable input.")
    parser.add_argument("csv_path", help="Path to receipts CSV")
    parser.add_argument("--rules", default=str(DEFAULT_RULES_PATH), help="Path to category_rules.json")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    args = parser.parse_args()
    try:
        result = process(args.csv_path, load_rules(args.rules))
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    if args.json or args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print(render_human(result))
    return 0 if result["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
