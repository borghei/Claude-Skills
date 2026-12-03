#!/usr/bin/env python3
"""
pSEO Data Pipeline Validator

Validates data quality for programmatic SEO page generation. Checks
completeness, uniqueness, minimum content richness, and staleness
against configurable rules.

Usage:
    python3 scripts/data_validator.py data.csv
    python3 scripts/data_validator.py data.csv --rules rules.json --format json
    python3 scripts/data_validator.py --file data.csv --min-fields 5 --min-words 300 --as-of 2026-12-01

rules.json (all keys optional): {"required_fields": [...], "key_fields": [...],
    "text_fields": [...], "date_fields": [...], "min_fields": 5}

Thresholds are this skill's internal heuristics: 300 words per record, 90 days of age, and the
severity bands below. Each finding names the rows and quotes their values.

Exit codes: 0 no findings, 1 findings, 2 unusable input (missing or unreadable file, no header,
no data rows, invalid rules file).
"""

import argparse
import csv
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from collections import Counter


class InputError(Exception):
    """Unusable input: exit 2."""


def load_csv(filepath):
    """Load CSV data. Raises InputError when the file cannot be used."""
    try:
        with open(filepath, 'r', encoding='utf-8-sig', newline='') as f:
            text = f.read()
    except FileNotFoundError:
        raise InputError(f"file not found: {filepath}")
    except UnicodeDecodeError:
        raise InputError(f"{filepath} is not UTF-8 text (save the export as UTF-8 CSV)")
    except OSError as exc:
        raise InputError(f"cannot read {filepath}: {exc.strerror}")
    if not text.strip():
        raise InputError(f"{filepath} is empty")
    reader = csv.DictReader(text.splitlines())
    fields = [f for f in (reader.fieldnames or []) if f and f.strip()]
    if len(fields) < 2:
        raise InputError(f"{filepath} has no usable header row (found: {', '.join(fields) or 'nothing'}); "
                         f"expected comma-separated column names")
    rows = []
    for row in reader:
        rows.append({k: (v if isinstance(v, str) else ('' if v is None else ','.join(v)))
                     for k, v in row.items() if k is not None})
    if not rows:
        raise InputError(f"{filepath} has a header but no data rows")
    return rows


def load_rules(filepath):
    """Load validation rules from JSON. Raises InputError when unusable."""
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            rules = json.load(f)
    except FileNotFoundError:
        raise InputError(f"rules file not found: {filepath}")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read rules file {filepath}: {exc}")
    except json.JSONDecodeError as exc:
        raise InputError(f"rules file {filepath} is not valid JSON (line {exc.lineno}: {exc.msg})")
    if not isinstance(rules, dict):
        raise InputError(f"rules file {filepath} must be a JSON object")
    for key in ("required_fields", "key_fields", "text_fields", "date_fields"):
        if key in rules and not (isinstance(rules[key], list) and all(isinstance(x, str) for x in rules[key])):
            raise InputError(f"rules file {filepath}: '{key}' must be a list of column names")
    if "min_fields" in rules and not (isinstance(rules["min_fields"], int) and rules["min_fields"] > 0):
        raise InputError(f"rules file {filepath}: 'min_fields' must be a positive whole number")
    return rules


def check_completeness(rows, required_fields=None):
    """Check data completeness."""
    if not rows:
        return {"pass": False, "detail": "No data rows found"}

    all_fields = list(rows[0].keys())
    if required_fields is None:
        required_fields = all_fields

    issues = []
    field_fill_rates = {}

    for field in required_fields:
        if field not in all_fields:
            issues.append({
                "type": "missing_column", "field": field, "severity": "Critical", "fill_rate": 0.0, "rows": [],
                "detail": f"Required column '{field}' is not in the file (columns: {', '.join(all_fields)})",
            })
            field_fill_rates[field] = None
            continue
        empty_rows = [i for i, row in enumerate(rows, start=2) if not (row.get(field) or '').strip()]
        filled = len(rows) - len(empty_rows)
        rate = round(filled / len(rows) * 100, 1)
        field_fill_rates[field] = rate

        if rate < 100:
            severity = "Critical" if rate < 50 else "High" if rate < 80 else "Medium"
            issues.append({
                "type": "incomplete_field",
                "field": field,
                "severity": severity,
                "fill_rate": rate,
                "rows": empty_rows,
                "detail": f"Field '{field}' is {rate}% complete ({filled}/{len(rows)} rows)",
            })

    return {
        "total_rows": len(rows),
        "total_fields": len(all_fields),
        "field_fill_rates": field_fill_rates,
        "issues": issues,
    }


def check_uniqueness(rows, key_fields=None):
    """Check for duplicate records."""
    if not rows or not key_fields:
        # Default: use all fields for duplicate detection
        key_fields = list(rows[0].keys()) if rows else []

    issues = []
    seen = Counter()

    where = {}
    for i, row in enumerate(rows, start=2):
        key = tuple((row.get(f) or '').strip().lower() for f in key_fields)
        seen[key] += 1
        where.setdefault(key, []).append(i)

    duplicates = {k: v for k, v in seen.items() if v > 1}
    dup_count = sum(v - 1 for v in duplicates.values())

    if dup_count > 0:
        issues.append({
            "type": "duplicate_records",
            "severity": "High",
            "count": dup_count,
            "key_fields": key_fields,
            "groups": [{"key": " | ".join(k), "rows": where[k]} for k in duplicates],
            "detail": f"{dup_count} duplicate records found across {len(duplicates)} unique keys",
        })

    return {
        "unique_records": len(seen),
        "duplicate_count": dup_count,
        "duplicate_groups": len(duplicates),
        "issues": issues,
    }


def check_content_richness(rows, min_words=300, text_fields=None):
    """Check content richness per record."""
    if not rows:
        return {"issues": []}

    if text_fields is None:
        # Auto-detect text-heavy fields
        text_fields = []
        for field in rows[0].keys():
            avg_len = sum(len(str(row.get(field, ''))) for row in rows[:10]) / min(len(rows), 10)
            if avg_len > 50:
                text_fields.append(field)

    issues = []
    thin_records = 0
    word_counts = []

    thin_rows = []
    for i, row in enumerate(rows, start=2):
        total_words = 0
        for field in (text_fields or rows[0].keys()):
            value = str(row.get(field) or '')
            total_words += len(value.split())

        word_counts.append(total_words)
        if total_words < min_words:
            thin_records += 1
            thin_rows.append({"row": i, "words": total_words})

    avg_words = round(sum(word_counts) / max(len(word_counts), 1))
    thin_pct = round(thin_records / len(rows) * 100, 1)

    if thin_records > 0:
        severity = "Critical" if thin_pct > 30 else "High" if thin_pct > 10 else "Medium"
        issues.append({
            "type": "thin_content",
            "severity": severity,
            "count": thin_records,
            "percentage": thin_pct,
            "rows": thin_rows,
            "min_words": min_words,
            "detail": f"{thin_records} records ({thin_pct}%) have fewer than {min_words} total words",
        })

    return {
        "average_word_count": avg_words,
        "min_word_count": min(word_counts) if word_counts else 0,
        "max_word_count": max(word_counts) if word_counts else 0,
        "thin_records": thin_records,
        "thin_percentage": thin_pct,
        "text_fields_detected": text_fields,
        "issues": issues,
    }


def check_min_fields(rows, min_fields):
    """Rows with fewer than min_fields populated columns."""
    if not min_fields:
        return {"min_fields": None, "issues": []}
    sparse = []
    for i, row in enumerate(rows, start=2):
        filled = [k for k, v in row.items() if (v or '').strip()]
        if len(filled) < min_fields:
            empty = [k for k, v in row.items() if not (v or '').strip()]
            sparse.append({"row": i, "populated": len(filled), "empty_fields": empty})
    issues = []
    if sparse:
        pct = round(len(sparse) / len(rows) * 100, 1)
        issues.append({
            "type": "sparse_records",
            "severity": "Critical" if pct > 30 else "High" if pct > 10 else "Medium",
            "count": len(sparse),
            "percentage": pct,
            "rows": sparse,
            "detail": f"{len(sparse)} records ({pct}%) have fewer than {min_fields} populated fields",
        })
    return {"min_fields": min_fields, "sparse_records": len(sparse), "issues": issues}


def check_staleness(rows, date_fields=None, max_age_days=90, as_of=None):
    """Check data freshness against as_of (default: now)."""
    if not rows:
        return {"issues": []}

    if date_fields is None:
        # Auto-detect date fields
        date_fields = []
        for field in rows[0].keys():
            if any(d in field.lower() for d in ['date', 'updated', 'modified', 'created', 'time']):
                date_fields.append(field)

    if not date_fields:
        return {
            "date_fields_found": [],
            "issues": [{
                "type": "no_date_fields",
                "severity": "Medium",
                "detail": "No date fields detected — cannot assess data freshness",
            }],
        }

    issues = []
    now = as_of or datetime.now()
    threshold = now - timedelta(days=max_age_days)
    stale_count = 0
    stale_rows, unparsed = [], []
    date_formats = ["%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%m/%d/%Y", "%d/%m/%Y", "%Y/%m/%d"]

    for i, row in enumerate(rows, start=2):
        for field in date_fields:
            val = str(row.get(field) or '').strip()
            if not val:
                continue

            parsed = None
            for fmt in date_formats:
                try:
                    parsed = datetime.strptime(val[:19], fmt)
                    break
                except ValueError:
                    continue

            if parsed is None:
                unparsed.append({"row": i, "field": field, "value": val})
            elif parsed < threshold:
                stale_count += 1
                stale_rows.append({"row": i, "field": field, "value": val, "age_days": (now - parsed).days})
                break

    if unparsed:
        issues.append({
            "type": "unparsed_dates",
            "severity": "Medium",
            "count": len(unparsed),
            "rows": unparsed,
            "detail": f"{len(unparsed)} date values could not be read as a date, so their freshness is unknown",
        })

    if stale_count > 0:
        stale_pct = round(stale_count / len(rows) * 100, 1)
        issues.append({
            "type": "stale_data",
            "severity": "High" if stale_pct > 20 else "Medium",
            "count": stale_count,
            "percentage": stale_pct,
            "rows": stale_rows,
            "detail": f"{stale_count} records ({stale_pct}%) have dates older than {max_age_days} days "
                      f"(as of {now:%Y-%m-%d})",
        })

    return {
        "date_fields_found": date_fields,
        "stale_records": stale_count,
        "max_age_days": max_age_days,
        "as_of": f"{now:%Y-%m-%d}",
        "issues": issues,
    }


def calculate_overall(completeness, uniqueness, richness, staleness):
    """Calculate overall data quality score."""
    all_issues = (
        completeness.get("issues", []) +
        uniqueness.get("issues", []) +
        richness.get("issues", []) +
        staleness.get("issues", [])
    )

    score = 100
    for issue in all_issues:
        if issue["severity"] == "Critical":
            score -= 20
        elif issue["severity"] == "High":
            score -= 10
        elif issue["severity"] == "Medium":
            score -= 5

    return max(0, score)




def _rows_text(rows, label, items, limit=4):
    shown = [label(x) for x in items[:limit]]
    more = f" and {len(items) - limit} more" if len(items) > limit else ""
    return "; ".join(shown) + more


def build_findings(rows, checks):
    """One finding per issue: rule, severity, the rows and values involved, and a concrete fix."""
    first_col = list(rows[0].keys())[0]

    def ident(n):
        val = (rows[n - 2].get(first_col) or '').strip()
        return f"row {n} ({first_col}='{val[:40]}')"

    findings = []
    for check in checks:
        for issue in check.get("issues", []):
            t = issue["type"]
            f = {"rule": t, "severity": issue["severity"], "message": issue["detail"]}
            if t == "missing_column":
                f["quote"] = issue["field"]
                f["fix"] = (f"Add a '{issue['field']}' column to the export, or remove it from required_fields "
                            f"in the rules file if pages do not use it.")
            elif t == "incomplete_field":
                f["quote"] = _rows_text(rows, ident, issue["rows"])
                f["fix"] = (f"Fill '{issue['field']}' in row{'s' if len(issue['rows']) > 1 else ''} "
                            f"{', '.join(map(str, issue['rows'][:8]))}{' and more' if len(issue['rows']) > 8 else ''}, "
                            f"or drop those rows from the page set so no page renders an empty '{issue['field']}'.")
            elif t == "duplicate_records":
                g = issue["groups"][0]
                f["quote"] = "; ".join(f"rows {', '.join(map(str, x['rows']))} share '{x['key'][:60]}'"
                                       for x in issue["groups"][:3])
                f["fix"] = (f"Keep one of rows {', '.join(map(str, g['rows']))} and delete the rest (same for each group); "
                            f"duplicates render as two URLs with the same content.")
            elif t == "thin_content":
                worst = sorted(issue["rows"], key=lambda x: x["words"])
                f["quote"] = _rows_text(rows, lambda x: f"{ident(x['row'])}: {x['words']} words", worst)
                f["fix"] = (f"Add {issue['min_words'] - worst[0]['words']} words of record-specific data to "
                            f"{ident(worst[0]['row'])} (and bring the other {len(worst) - 1} up to {issue['min_words']}), "
                            f"or set those rows to noindex until they reach {issue['min_words']} words.")
            elif t == "sparse_records":
                worst = sorted(issue["rows"], key=lambda x: x["populated"])
                f["quote"] = _rows_text(rows, lambda x: f"{ident(x['row'])}: {x['populated']} fields, empty: "
                                                     f"{', '.join(x['empty_fields'][:4])}", worst, 3)
                f["fix"] = (f"Fill {', '.join(worst[0]['empty_fields'][:4])} for {ident(worst[0]['row'])}, "
                            f"or exclude rows with fewer than the minimum fields from generation.")
            elif t == "stale_data":
                oldest = sorted(issue["rows"], key=lambda x: -x["age_days"])
                f["quote"] = _rows_text(rows, lambda x: f"{ident(x['row'])}: {x['field']}={x['value']} "
                                                     f"({x['age_days']} days)", oldest)
                f["fix"] = (f"Re-pull the source for row{'s' if len(oldest) > 1 else ''} {', '.join(str(x['row']) for x in oldest[:8])} "
                            f"and update '{oldest[0]['field']}', or hide the date on those pages until refreshed.")
            elif t == "unparsed_dates":
                f["quote"] = _rows_text(rows, lambda x: f"row {x['row']}: {x['field']}='{x['value']}'", issue["rows"])
                f["fix"] = (f"Write dates as YYYY-MM-DD, e.g. change '{issue['rows'][0]['value']}' in row "
                            f"{issue['rows'][0]['row']} to a value like 2026-11-30.")
            elif t == "no_date_fields":
                f["quote"] = ", ".join(rows[0].keys())
                f["fix"] = ("Add an 'updated' column (YYYY-MM-DD) with the date each record was last checked at the "
                            "source, or list the date column under date_fields in the rules file.")
            else:
                f["fix"] = issue["detail"]
            findings.append(f)
    order = {"Critical": 0, "High": 1, "Medium": 2}
    findings.sort(key=lambda x: order.get(x["severity"], 3))
    return findings


def main():
    parser = argparse.ArgumentParser(
        description="Validate data quality for pSEO page generation",
        epilog="Exit codes: 0 no findings, 1 findings, 2 unusable input."
    )
    parser.add_argument("input", nargs="?", help="CSV data file to validate (or use --file)")
    parser.add_argument("--file", help="CSV data file to validate (same as the positional input)")
    parser.add_argument("--rules", help="JSON rules file for custom validation")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    parser.add_argument("--min-fields", type=int,
                        help="minimum populated fields per record; rows below it are flagged (overrides rules min_fields)")
    parser.add_argument("--min-words", type=int, default=300, help="Minimum words per record (default: 300, internal heuristic)")
    parser.add_argument("--max-age", type=int, default=90, help="Max data age in days (default: 90, internal heuristic)")
    parser.add_argument("--as-of", help="reference date for the age check, YYYY-MM-DD (default: today)")
    args = parser.parse_args()
    fmt = "json" if args.json else args.format

    try:
        path = args.input or args.file
        if not path:
            raise InputError("give a CSV file (positional or --file)")
        if args.input and args.file and args.input != args.file:
            raise InputError("give the CSV once, either positional or --file")
        if args.min_fields is not None and args.min_fields < 1:
            raise InputError("--min-fields must be 1 or more")
        if args.min_words < 0 or args.max_age < 0:
            raise InputError("--min-words and --max-age must be non-negative")
        as_of = None
        if args.as_of:
            try:
                as_of = datetime.strptime(args.as_of, "%Y-%m-%d")
            except ValueError:
                raise InputError(f"--as-of must be YYYY-MM-DD, got '{args.as_of}'")
        rows = load_csv(path)
        rules = load_rules(args.rules) if args.rules else {}
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2

    fp = Path(path)
    min_fields = args.min_fields if args.min_fields is not None else rules.get("min_fields")
    completeness = check_completeness(rows, rules.get("required_fields"))
    uniqueness = check_uniqueness(rows, rules.get("key_fields"))
    richness = check_content_richness(rows, args.min_words, rules.get("text_fields"))
    sparse = check_min_fields(rows, min_fields)
    staleness = check_staleness(rows, rules.get("date_fields"), max_age_days=args.max_age, as_of=as_of)
    overall_score = calculate_overall(completeness, uniqueness, richness, staleness)
    overall_score = max(0, overall_score - sum({"Critical": 20, "High": 10, "Medium": 5}[i["severity"]]
                                               for i in sparse["issues"]))
    findings = build_findings(rows, [completeness, uniqueness, sparse, richness, staleness])
    n = len(findings)

    result = {
        "verdict": "PASS" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}",
        "file": str(fp),
        "parsed": {"rows": len(rows), "columns": list(rows[0].keys()),
                   "rules": args.rules or None, "min_fields": min_fields},
        "total_records": len(rows),
        "overall_score": overall_score,
        "score_note": "internal heuristic: 100 minus 20 per Critical, 10 per High, 5 per Medium issue",
        "completeness": completeness,
        "uniqueness": uniqueness,
        "content_richness": richness,
        "field_population": sparse,
        "staleness": staleness,
        "findings": findings,
        "next_actions": [f["fix"] for f in findings[:3]],
    }

    if fmt == "json":
        print(json.dumps(result, indent=2))
    else:
        print("pSEO DATA VALIDATION")
        print(f"Read: {fp}: {len(rows)} rows, {len(rows[0])} columns ({', '.join(rows[0].keys())})"
              + (f"; rules: {args.rules}" if args.rules else ""))
        print(f"  Data quality score: {overall_score}/100 (internal heuristic: -20 Critical, -10 High, -5 Medium)")
        print(f"  Completeness: {len(completeness.get('issues', []))} column issue(s)")
        print(f"  Uniqueness: {uniqueness.get('duplicate_count', 0)} duplicate(s) on "
              f"{', '.join(rules.get('key_fields') or ['all columns'])}")
        print(f"  Content: avg {richness.get('average_word_count', 0)} words in "
              f"{', '.join(richness.get('text_fields_detected') or ['all columns'])}; "
              f"{richness.get('thin_records', 0)} record(s) under {args.min_words}")
        print(f"  Populated fields: " + (f"{sparse['sparse_records']} record(s) under {min_fields}" if min_fields
                                         else "not checked (pass --min-fields or set min_fields in rules)"))
        print(f"  Freshness: {staleness.get('stale_records', 0)} record(s) older than {args.max_age} days"
              + (f" as of {staleness['as_of']}" if staleness.get('as_of') else "")
              + (f" in {', '.join(staleness['date_fields_found'])}" if staleness.get('date_fields_found') else ""))
        if findings:
            print("\nFindings")
            for k, f in enumerate(findings, 1):
                print(f"  {k}. [{f['severity']}] {f['rule']}: {f['message']}")
                if f.get("quote"):
                    print(f"     Rows: {f['quote']}")
                print(f"     Fix: {f['fix']}")
            print("\nNext actions")
            for k, a in enumerate(result["next_actions"], 1):
                print(f"  {k}. {a}")
        print(f"\n{result['verdict']}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
