#!/usr/bin/env python3
"""Audit a set of reported business-metric claims for provenance and agreement.

Each claim in the input JSON says what number was reported, for which period, from
which system, how it was retrieved, and what query produced it. The tool checks
that every required citation field is present, that the source is the system of
record for that metric family (not a copied sheet or dashboard), that the
retrieval is current, and that two claims for the same metric and period agree
(or are flagged as a conflict to bridge instead of averaged).

Usage:
    python3 citation_audit.py claims.json
    python3 citation_audit.py claims.json --as-of 2026-12-14 --max-age-days 30
    python3 citation_audit.py claims.json --tolerance 0.5 --format json

Exit codes: 0 every claim is cited and consistent, 1 findings to act on,
2 unusable input (a BLOCKED line on stderr).
"""

import argparse
import json
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REQUIRED = (
    "metric", "value", "unit", "period_start", "period_end",
    "source_system", "source_kind", "retrieved_at", "query",
)

# Heuristic owner family for common metric names (first keyword match wins).
FAMILY_KEYWORDS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("billing", ("mrr", "arr", "subscription", "invoice", "dunning", "renewal")),
    ("accounting", ("revenue", "expense", "profit", "cogs", "margin", "payable",
                    "receivable", "cash", "burn")),
    ("crm", ("pipeline", "deal", "opportunit", "bookings", "win rate", "quota")),
    ("ads", ("ad spend", "roas", "cpc", "cpm", "impression", "campaign cost")),
    ("analytics", ("session", "traffic", "visit", "pageview", "bounce", "ctr",
                   "conversion rate", "active user", "dau", "mau")),
    ("helpdesk", ("ticket", "first response", "csat", "sla")),
    ("app_database", ("signup", "registration", "account created", "churn",
                      "retention", "trial")),
)
NON_SYSTEM_KINDS = {"spreadsheet", "dashboard", "warehouse", "other", "manual"}


class Unusable(Exception):
    """Unusable input: print one BLOCKED line on stderr and exit 2."""


def parse_date(value: Any, field: str, claim_no: int) -> Optional[date]:
    """Parse an ISO date or datetime to a date, or None when it is not parseable."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        if "T" in text or " " in text:
            return datetime.fromisoformat(text).date()
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def parse_timestamp(value: Any) -> Optional[datetime]:
    """Parse an ISO datetime (or date) to an aware UTC datetime, or None."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        if "T" in text or " " in text:
            dt = datetime.fromisoformat(text)
        else:
            dt = datetime.fromisoformat(text[:10] + "T00:00:00+00:00")
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def parse_number(value: Any) -> Optional[float]:
    """Return a float for a numeric value, or None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip().replace(",", ""))
        except ValueError:
            return None
    return None


def norm_metric(name: Any) -> str:
    """Normalize a metric name for grouping: lowercase, collapsed separators."""
    return re.sub(r"[^a-z0-9]+", " ", str(name).lower()).strip()


def owner_family(metric: str) -> Optional[str]:
    """Return the heuristic system-of-record family for a metric name."""
    text = norm_metric(metric)
    for family, keywords in FAMILY_KEYWORDS:
        if any(kw in text for kw in keywords):
            return family
    return None


def load_claims(path: str) -> Dict[str, Any]:
    """Load and shape-check the claims document, raising Unusable on bad input."""
    p = Path(path)
    if not p.is_file():
        raise Unusable("claims file not found: {}".format(path))
    try:
        doc = json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise Unusable("cannot parse {}: {}".format(path, type(exc).__name__))
    if not isinstance(doc, dict) or not isinstance(doc.get("claims"), list) or not doc["claims"]:
        raise Unusable("{} needs a non-empty 'claims' list".format(path))
    for i, claim in enumerate(doc["claims"], 1):
        if not isinstance(claim, dict):
            raise Unusable("claim {} is not an object".format(i))
    return doc


def audit(doc: Dict[str, Any], as_of: date, max_age_days: int, tolerance_pct: float) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Return (claims, findings) for all claims in the document."""
    findings: List[Dict[str, Any]] = []
    checked: List[Dict[str, Any]] = []

    def add(rule: str, severity: str, claim: Dict[str, Any], message: str, fix: str) -> None:
        findings.append({
            "rule": rule, "severity": severity, "metric": claim.get("metric"),
            "message": message, "fix": fix,
        })

    for claim in doc["claims"]:
        missing = [f for f in REQUIRED if claim.get(f) in (None, "")]
        if missing:
            add("MISSING_CITATION_FIELD", "high", claim,
                "missing cited field(s): {}".format(", ".join(missing)),
                "Add {} from the source system's own export or query, not from memory.".format(
                    ", ".join(missing)))
        value = parse_number(claim.get("value"))
        if value is None and claim.get("value") is not None:
            add("VALUE_NOT_NUMBER", "high", claim,
                "value {!r} is not numeric".format(claim.get("value")),
                "Replace with the number the source system returned.")
        start = parse_date(claim.get("period_start"), "period_start", 0)
        end = parse_date(claim.get("period_end"), "period_end", 0)
        if claim.get("period_end") and end is None:
            add("BAD_DATE", "high", claim,
                "period_end {!r} is not an ISO date".format(claim.get("period_end")),
                "Write period_end as YYYY-MM-DD.")
        if start and end and end < start:
            add("PERIOD_INVERTED", "high", claim,
                "period_end {} is before period_start {}".format(end, start),
                "Swap the dates or fix the period the query actually covered.")
        if end and end > as_of:
            add("PERIOD_OPEN", "medium", claim,
                "period_end {} is after as_of {}".format(end, as_of),
                "Report the period as to-date, or wait for it to close before quoting a full-period number.")
        ts = parse_timestamp(claim.get("retrieved_at"))
        if claim.get("retrieved_at") and ts is None:
            add("BAD_RETRIEVED_AT", "high", claim,
                "retrieved_at {!r} is not an ISO timestamp".format(claim.get("retrieved_at")),
                "Write retrieved_at as YYYY-MM-DDTHH:MM:SSZ.")
        if ts is not None:
            age = (as_of - ts.date()).days
            if age < 0:
                add("FUTURE_RETRIEVAL", "high", claim,
                    "retrieved_at {} is after as_of {}".format(ts.date(), as_of),
                    "Fix the clock or the date you recorded; a value cannot be pulled from the future.")
            elif age > max_age_days:
                add("STALE_RETRIEVAL", "medium", claim,
                    "retrieved {} day(s) before as_of (max {} days)".format(age, max_age_days),
                    "Re-run the query against {} and update the value and retrieved_at.".format(
                        claim.get("source_system", "the source system")))
        kind = str(claim.get("source_kind", "")).strip().lower()
        family = owner_family(str(claim.get("metric", "")))
        if family and kind in NON_SYSTEM_KINDS:
            add("PRIMARY_SOURCE_REQUIRED", "high", claim,
                "{} is quoted from a {} ({}), but the {} systems own this metric family".format(
                    claim.get("metric"), claim.get("source_kind"),
                    claim.get("source_system"), family),
                "Quote the {} system directly (or name the system it copies from), and keep the sheet as context only.".format(family))
        if claim.get("derived") is True:
            basis = claim.get("basis")
            if not basis:
                add("DERIVED_WITHOUT_BASIS", "high", claim,
                    "claim is marked derived but lists no basis metrics",
                    "List the source metric names under 'basis' so every component has a citation.")
            elif isinstance(basis, list):
                known = {"metric:" + norm_metric(c.get("metric")) for c in doc["claims"]}
                unknown = [b for b in basis if "metric:" + norm_metric(b) not in known]
                if unknown:
                    add("UNGROUNDED_BASIS", "medium", claim,
                        "basis metric(s) not in this file: {}".format(", ".join(map(str, unknown))),
                        "Add the basis claims with their own citations, or remove the derived claim.")
        checked.append({
            "metric": claim.get("metric"), "value": value, "unit": claim.get("unit"),
            "period": "{}..{}".format(claim.get("period_start"), claim.get("period_end")),
            "source_system": claim.get("source_system"), "source_kind": claim.get("source_kind"),
            "retrieved_at": claim.get("retrieved_at"), "query": claim.get("query"),
        })

    findings.extend(conflict_findings(checked, tolerance_pct))
    return checked, findings


def conflict_findings(claims: List[Dict[str, Any]], tolerance_pct: float) -> List[Dict[str, Any]]:
    """Flag same-metric claims that differ in period or value."""
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for c in claims:
        groups.setdefault(norm_metric(c["metric"]), []).append(c)
    out: List[Dict[str, Any]] = []
    for key, rows in groups.items():
        if len(rows) < 2:
            continue
        periods = {(str(r["period"])) for r in rows}
        if len(periods) > 1:
            out.append({
                "rule": "PERIOD_MISMATCH", "severity": "high", "metric": rows[0]["metric"],
                "message": "{} has {} different periods: {}".format(
                    rows[0]["metric"], len(periods), "; ".join(sorted(periods))),
                "fix": "Rebuild every claim over one period (same start and end) before comparing them.",
            })
            continue
        for i in range(len(rows)):
            for j in range(i + 1, len(rows)):
                a, b = rows[i], rows[j]
                va, vb = a["value"], b["value"]
                if va is None or vb is None:
                    continue
                scale = max(abs(va), abs(vb), 1e-9)
                gap = abs(va - vb) / scale * 100.0
                if gap > tolerance_pct:
                    out.append({
                        "rule": "CONFLICTING_VALUES", "severity": "high", "metric": a["metric"],
                        "message": "{} {:,.2f} ({}) vs {:,.2f} ({}) — {:.2f}% apart (tolerance {:g}%)".format(
                            a["metric"], va, a["source_system"], vb, b["source_system"],
                            gap, tolerance_pct),
                        "fix": "Do not average and do not pick silently. Run reconcile_bridge.py to explain the gap, then quote the owner system with the bridge attached.",
                    })
    return out


def emit(doc: Dict[str, Any], claims: List[Dict[str, Any]], findings: List[Dict[str, Any]],
         source: str, as_of: date, max_age: int, tol: float, fmt: str) -> int:
    """Print the report in text or JSON form and return the exit code."""
    high = sum(1 for f in findings if f["severity"] == "high")
    med = len(findings) - high
    actions: List[str] = []
    for rule in ("CONFLICTING_VALUES", "PRIMARY_SOURCE_REQUIRED", "MISSING_CITATION_FIELD", "DERIVED_WITHOUT_BASIS"):
        hit = [f for f in findings if f["rule"] == rule]
        if hit:
            actions.append(hit[0]["fix"])
    actions = actions[:3]

    if fmt == "json":
        print(json.dumps({
            "verdict": "PASS" if not findings else "FIX",
            "source": source, "as_of": as_of.isoformat(), "read": len(claims),
            "tolerance_pct": tol, "max_age_days": max_age,
            "claims": claims, "findings": findings, "next_actions": actions,
        }, indent=2))
        return 0 if not findings else 1

    if findings:
        print("FIX {} issue(s) ({} high, {} medium) in {} claim(s) from {}".format(
            len(findings), high, med, len(claims), source))
    else:
        print("PASS {} claim(s) cited and consistent in {}".format(len(claims), source))
    print("Read {} claim(s) from {}; as_of {}; tolerance {:g}%; max age {} day(s)".format(
        len(claims), source, as_of, tol, max_age))
    print("")
    print("Citations:")
    for i, c in enumerate(claims, 1):
        val = "n/a" if c["value"] is None else "{:,.2f}".format(c["value"])
        print("  {}. {} = {} {} | {} | {} ({}) | retrieved {} | query: {}".format(
            i, c["metric"], val, c["unit"], c["period"], c["source_system"],
            c["source_kind"], c["retrieved_at"], c["query"]))
    if findings:
        print("")
        for i, f in enumerate(findings, 1):
            print("{}. [{}] {} — {}".format(i, f["severity"], f["rule"], f["message"]))
            print("   Fix: {}".format(f["fix"]))
    if actions:
        print("")
        print("Next actions:")
        for i, a in enumerate(actions, 1):
            print("  {}. {}".format(i, a))
    return 0 if not findings else 1


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Audit reported business-metric claims for citation fields, source ownership, freshness and agreement.")
    parser.add_argument("claims", help="Path to the claims JSON (a dict with a non-empty 'claims' list)")
    parser.add_argument("--as-of", default=None, help="Reference date YYYY-MM-DD (default: today, UTC)")
    parser.add_argument("--max-age-days", type=int, default=30, help="Maximum retrieval age in days (default: 30)")
    parser.add_argument("--tolerance", type=float, default=0.5, help="Percent gap allowed between two sources for the same metric (default: 0.5)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default: text)")
    args = parser.parse_args()
    try:
        as_of = date.fromisoformat(args.as_of) if args.as_of else datetime.now(timezone.utc).date()
        doc = load_claims(args.claims)
        claims, findings = audit(doc, as_of, args.max_age_days, args.tolerance)
    except Unusable as exc:
        print("BLOCKED: {}".format(exc), file=sys.stderr)
        sys.exit(2)
    sys.exit(emit(doc, claims, findings, args.claims, as_of, args.max_age_days, args.tolerance, args.format))


if __name__ == "__main__":
    main()
