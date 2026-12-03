#!/usr/bin/env python3
"""
ropa_completeness_checker.py - Check a ROPA (Records of Processing Activities) YAML
against GDPR Article 30 fields.

Reads `activities:` (a list). Each entry is checked for the Article 30 fields, for
inconsistent answers (special-category data without an Art. 9 condition, transfers
without a mechanism, vague retention, invalid lawful basis) and for staleness.
The completeness figure is a plain count of fields present, not a legal opinion.

Exit codes: 0 every activity complete with no warnings, 1 findings,
            2 unusable input (missing/unreadable/empty file, no activities list).

Stdlib only.

Usage:
    python3 ropa_completeness_checker.py ropa.yaml
    python3 ropa_completeness_checker.py --ropa ropa.yaml --format json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


def parse_yaml(text: str) -> dict[str, Any]:
    lines: list[tuple[int, str]] = []
    for raw in text.splitlines():
        line = re.sub(r"(^|\s)#.*$", "", raw).rstrip()
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        lines.append((indent, line[indent:]))
    result, _ = _parse_block(lines, 0, 0)
    return result if isinstance(result, dict) else {}


def _parse_block(lines, idx, indent):
    if idx >= len(lines):
        return None, idx
    first_indent = lines[idx][0]
    if first_indent < indent:
        return None, idx
    first_line = lines[idx][1]
    if first_line.startswith("- "):
        return _parse_seq(lines, idx, first_indent)
    return _parse_map(lines, idx, first_indent)


def _parse_map(lines, idx, indent):
    out: dict[str, Any] = {}
    while idx < len(lines):
        cur_indent, content = lines[idx]
        if cur_indent < indent:
            break
        if cur_indent > indent:
            idx += 1
            continue
        if ":" not in content:
            idx += 1
            continue
        key, _, rest = content.partition(":")
        key = key.strip().strip('"').strip("'")
        rest = rest.strip()
        if rest:
            out[key] = _scalar(rest)
            idx += 1
        else:
            idx += 1
            if idx < len(lines) and lines[idx][0] > indent:
                value, idx = _parse_block(lines, idx, lines[idx][0])
                out[key] = value if value is not None else {}
            else:
                out[key] = {}
    return out, idx


def _parse_seq(lines, idx, indent):
    out: list[Any] = []
    while idx < len(lines):
        cur_indent, content = lines[idx]
        if cur_indent < indent:
            break
        if not content.startswith("- "):
            break
        rest = content[2:].strip()
        if not rest:
            idx += 1
            if idx < len(lines) and lines[idx][0] > indent:
                value, idx = _parse_block(lines, idx, lines[idx][0])
                out.append(value if value is not None else {})
            else:
                out.append(None)
        elif ":" in rest:
            synth = [(indent + 2, rest)]
            j = idx + 1
            while j < len(lines) and lines[j][0] > indent:
                synth.append(lines[j])
                j += 1
            value, _ = _parse_map(synth, 0, indent + 2)
            out.append(value)
            idx = j
        else:
            out.append(_scalar(rest))
            idx += 1
    return out, idx


def _scalar(s: str):
    s = s.strip()
    if s.startswith('"') and s.endswith('"'):
        return s[1:-1]
    if s.startswith("'") and s.endswith("'"):
        return s[1:-1]
    if s.lower() in ("true", "yes"):
        return True
    if s.lower() in ("false", "no"):
        return False
    if s.lower() in ("null", "~", ""):
        return None
    try:
        return int(s)
    except ValueError:
        pass
    try:
        return float(s)
    except ValueError:
        pass
    return s




# field -> (Article 30 reference, fix)
REQUIRED = {
    "purpose": ("Art. 30(1)(b)", "State the purpose in one sentence, e.g. purpose: Payroll processing."),
    "data_subjects": ("Art. 30(1)(c)", "List the categories of data subjects, e.g. data_subjects: employees."),
    "data_categories": ("Art. 30(1)(c)", "List the categories of personal data, e.g. data_categories: name, IBAN, salary."),
    "recipients": ("Art. 30(1)(d)", "List recipients or write 'none' if there are none."),
    "international_transfers": ("Art. 30(1)(e)", "Write the third countries and set transfer_mechanism, or write 'none'."),
    "retention_period": ("Art. 30(1)(f)", "Give a concrete period, e.g. retention_period: 6 years after contract end."),
    "security_measures": ("Art. 30(1)(g)", "Summarise Art. 32 measures, e.g. security_measures: AES-256 at rest, role-based access."),
    "lawful_basis": ("Art. 6(1)", "Use one of: consent, contract, legal_obligation, vital_interests, public_task, legitimate_interests."),
}
RECOMMENDED = {
    "dpia_reference": "Add the DPIA id or write 'not required' with the reason.",
    "special_category_data_flag": "Set special_category_data_flag: true or false.",
    "controller_contact": "Add the controller contact (Art. 30(1)(a)).",
    "dpo_contact": "Add the DPO contact, or 'none appointed'.",
    "last_updated": "Add last_updated: YYYY-MM-DD.",
}
VALID_BASES = ["consent", "contract", "legal_obligation", "vital_interests", "public_task", "legitimate_interests"]
VAGUE_RETENTION = ("as long as necessary", "as needed", "ongoing", "indefinite", "indefinitely", "forever",
                   "n/a", "tbd", "unknown")
NO_TRANSFER = ("none", "no", "false", "n/a", "no transfers", "no international transfers")
STALE_DAYS = 365  # internal heuristic: annual review


def present(v: Any) -> bool:
    """A declared answer. False/0 count as answers (e.g. special_category_data_flag: false)."""
    if v is None:
        return False
    if isinstance(v, str):
        return bool(v.strip())
    if isinstance(v, (list, dict)):
        return bool(v)
    return True


def no_transfer(v: Any) -> bool:
    return v is False or (isinstance(v, str) and v.strip().lower() in NO_TRANSFER)


def parse_date(v: Any) -> datetime:
    if isinstance(v, (datetime, date)):
        d = datetime(v.year, v.month, v.day)
    else:
        d = datetime.fromisoformat(str(v).strip().replace("Z", "+00:00"))
    return d.astimezone(timezone.utc) if d.tzinfo else d.replace(tzinfo=timezone.utc)


def check_activity(index: int, activity: Any, today: datetime) -> dict[str, Any]:
    if not isinstance(activity, dict):
        return {"activity": f"#{index}", "completeness_percent": 0, "findings": [{
            "field": "(entry)", "quote": repr(activity)[:80], "rule": "each activity must be a mapping of fields",
            "fix": "Write the entry as 'name:' plus the Article 30 fields."}]}
    name = str(activity.get("name") or "").strip()
    label = name or f"#{index}"
    findings: list[dict[str, str]] = []

    def add(field: str, quote: str, rule: str, fix: str) -> None:
        findings.append({"field": field, "quote": quote, "rule": rule, "fix": fix})

    if not name:
        add("name", "name: <absent>", "entries need a name to be traceable", "Add name: <activity name>.")
    for f, (ref, fix) in REQUIRED.items():
        if not present(activity.get(f)):
            add(f, f"{f}: {activity.get(f)!r}" if f in activity else f"{f}: <absent>", f"required by {ref}", fix)
    for f, fix in RECOMMENDED.items():
        if not present(activity.get(f)):
            add(f, f"{f}: <absent>", "recommended field (internal)", fix)

    basis_raw = activity.get("lawful_basis")
    if present(basis_raw):
        basis = re.sub(r"[\s-]+", "_", str(basis_raw).strip().lower())
        basis = {"legitimate_interest": "legitimate_interests",
                 "legal_obligations": "legal_obligation",
                 "contracts": "contract"}.get(basis, basis)
        if basis not in VALID_BASES:
            add("lawful_basis", f"lawful_basis: {basis_raw}", "Art. 6(1) lists six bases",
                f"Replace with one of: {', '.join(VALID_BASES)}.")
    if activity.get("special_category_data_flag") is True and not present(activity.get("article_9_lawful_basis")):
        add("article_9_lawful_basis", "special_category_data_flag: true; article_9_lawful_basis: <absent>",
            "Art. 9(2) needs a condition for special-category data",
            "Add article_9_lawful_basis: explicit_consent (or the applicable Art. 9(2) condition).")
    tr = activity.get("international_transfers")
    if present(tr) and not no_transfer(tr) and not present(activity.get("transfer_mechanism")):
        add("transfer_mechanism", f"international_transfers: {tr}; transfer_mechanism: <absent>",
            "Art. 30(1)(e) and Chapter V: a transfer needs a safeguard",
            "Add transfer_mechanism: adequacy | SCCs-2021 | BCRs, per recipient country.")
    ret = activity.get("retention_period")
    if present(ret) and str(ret).strip().lower() in VAGUE_RETENTION:
        add("retention_period", f"retention_period: {ret}", "Art. 30(1)(f) envisaged time limits; vague wording is not a period",
            "Replace with a period or deletion trigger, e.g. '6 years after contract end'.")
    lu = activity.get("last_updated")
    if present(lu):
        try:
            age = (today - parse_date(lu)).days
            if age > STALE_DAYS:
                add("last_updated", f"last_updated: {lu}", f"{age} days old; over {STALE_DAYS} (internal annual-review heuristic)",
                    f"Review the entry and set last_updated: {today.date().isoformat()}.")
            elif age < 0:
                add("last_updated", f"last_updated: {lu}", "date is in the future", "Correct the date.")
        except ValueError:
            add("last_updated", f"last_updated: {lu}", "not an ISO date", "Use YYYY-MM-DD.")

    findings.sort(key=lambda f: f["rule"].startswith("recommended"))  # required and consistency first
    total = len(REQUIRED) + len(RECOMMENDED)
    have = sum(1 for f in list(REQUIRED) + list(RECOMMENDED) if present(activity.get(f)))
    return {"activity": label, "completeness_percent": round(100 * have / total), "findings": findings}


def verdict(results: list[dict[str, Any]], skipped: int) -> str:
    n = sum(len(r["findings"]) for r in results)
    bad = sum(1 for r in results if r["findings"])
    if n == 0:
        return f"PASS: {len(results)} activities complete, no warnings"
    return f"FIX {n} issue{'s' if n != 1 else ''} across {bad} of {len(results)} activities"


def render_text(results: list[dict[str, Any]], source: str, skipped: int) -> str:
    out = ["# ROPA Completeness", "", f"_Read: {source}; {len(results)} activities_", "",
           f"**Verdict**: {verdict(results, skipped)}", "",
           "Completeness = share of the 13 Article 30 + recommended fields present (a field count, not a legal opinion).", "",
           "| Activity | Fields present | Findings |", "|---|---|---|"]
    for r in results:
        out.append(f"| {r['activity']} | {r['completeness_percent']}% | {len(r['findings'])} |")
    flat = [(r["activity"], f) for r in results for f in r["findings"]]
    if flat:
        out += ["", "## Findings", ""]
        for act, f in flat:
            out += [f"- **{act} / {f['field']}**: `{f['quote']}`", f"  - Rule: {f['rule']}", f"  - Fix: {f['fix']}"]
        pick = ([(a, f) for a, f in flat if not f["rule"].startswith("recommended")] or flat)[:3]
        out += ["", "## Next actions", ""] + [f"{i}. {a}: {f['fix']}" for i, (a, f) in enumerate(pick, 1)]
    out += ["", verdict(results, skipped)]
    return "\n".join(out)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Check a ROPA YAML against GDPR Article 30",
                                epilog="Exit codes: 0 clean, 1 findings, 2 unusable input.")
    p.add_argument("input", nargs="?", help="ROPA YAML")
    p.add_argument("--ropa", dest="ropa", help="ROPA YAML (same as the positional argument)")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the report to this file")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    path = args.ropa or args.input
    if not path:
        print("error: give a ROPA YAML file (positional or --ropa)", file=sys.stderr)
        return 2
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read {path}: {e}", file=sys.stderr)
        return 2
    if not text.strip():
        print(f"error: {path} is empty", file=sys.stderr)
        return 2
    activities = parse_yaml(text).get("activities")
    if not isinstance(activities, list) or not activities:
        print(f"error: {path}: no 'activities:' list found", file=sys.stderr)
        return 2
    today = datetime.now(timezone.utc)
    results = [check_activity(i, a, today) for i, a in enumerate(activities, 1)]
    if args.json or args.format == "json":
        out = json.dumps({"source": path, "verdict": verdict(results, 0), "activities": results}, indent=2)
    else:
        out = render_text(results, path, 0)
    if args.output:
        Path(args.output).write_text(out, encoding="utf-8")
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    return 1 if any(r["findings"] for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
