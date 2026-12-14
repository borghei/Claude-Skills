#!/usr/bin/env python3
"""Reconcile two systems' values for the same metric by walking a bridge of known differences.

Input JSON names a metric, a left and a right system (each with value, unit and
period), and a list of bridge items (label, signed amount, evidence). The tool
prints the arithmetic step by step, subtracts the bridged items from the gap,
and reports the unexplained residual. A bridge item without evidence is a
finding: it is an assumption, not an explanation.

Usage:
    python3 reconcile_bridge.py bridge.json
    python3 reconcile_bridge.py bridge.json --tolerance 0.5 --format json

Exit codes: 0 the two sides agree (directly or through the bridge), 1 findings,
2 unusable input (a BLOCKED line on stderr).
"""

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


class Unusable(Exception):
    """Unusable input: print one BLOCKED line on stderr and exit 2."""


def num(value: Any) -> Optional[float]:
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


def load_bridge(path: str) -> Dict[str, Any]:
    """Load and shape-check the bridge document, raising Unusable on bad input."""
    p = Path(path)
    if not p.is_file():
        raise Unusable("bridge file not found: {}".format(path))
    try:
        doc = json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise Unusable("cannot parse {}: {}".format(path, type(exc).__name__))
    if not isinstance(doc, dict):
        raise Unusable("bridge must be a JSON object")
    for side in ("left", "right"):
        if not isinstance(doc.get(side), dict) or num(doc[side].get("value")) is None:
            raise Unusable("'{}' needs an object with a numeric 'value'".format(side))
    if not isinstance(doc.get("items", []), list):
        raise Unusable("'items' must be a list")
    return doc


def period_of(side: Dict[str, Any]) -> Tuple[str, str]:
    """Return (period_start, period_end) strings for one side."""
    return (str(side.get("period_start", "")), str(side.get("period_end", "")))


def reconcile(doc: Dict[str, Any], tolerance_pct: float) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Compute the arithmetic and return (summary, findings)."""
    findings: List[Dict[str, Any]] = []

    def add(rule: str, severity: str, message: str, fix: str) -> None:
        findings.append({"rule": rule, "severity": severity, "message": message, "fix": fix})

    left, right = doc["left"], doc["right"]
    lv, rv = num(left["value"]), num(right["value"])
    assert lv is not None and rv is not None
    diff = lv - rv
    scale = max(abs(lv), abs(rv), 1e-9)
    tol_abs = tolerance_pct / 100.0 * scale

    lp, rp = period_of(left), period_of(right)
    if lp != rp:
        add("PERIOD_MISMATCH", "high",
            "left period {}..{} differs from right period {}..{}".format(lp[0], lp[1], rp[0], rp[1]),
            "Re-pull both sides over the same start and end dates; a bridge across different periods explains nothing.")

    items_in = doc.get("items", [])
    items: List[Dict[str, Any]] = []
    for i, item in enumerate(items_in, 1):
        if not isinstance(item, dict):
            raise Unusable("bridge item {} is not an object".format(i))
        amount = num(item.get("amount"))
        if amount is None:
            raise Unusable("bridge item {} has no numeric 'amount'".format(i))
        label = str(item.get("label", "")).strip()
        evidence = str(item.get("evidence", "")).strip()
        if not label:
            add("BRIDGE_ITEM_UNLABELLED", "medium",
                "item {} has amount {:+,.2f} and no label".format(i, amount),
                "Name what the difference is (refunds, timing, tax, test accounts) so a reader can check it.")
        if not evidence:
            add("BRIDGE_ITEM_NO_EVIDENCE", "high",
                "item {!r} ({:+,.2f}) cites no evidence".format(label or i, amount),
                "Attach the report or query that proves this amount, or drop the item and leave the gap visible.")
        items.append({"label": label or "item {}".format(i), "amount": amount, "evidence": evidence})

    bridged = sum(it["amount"] for it in items)
    residual = diff - bridged

    if abs(diff) <= tol_abs and not items:
        result = "AGREE"
    elif abs(residual) <= tol_abs:
        result = "BRIDGED"
    else:
        result = "RESIDUAL"
        add("RESIDUAL_UNEXPLAINED", "high",
            "residual {:+,.2f} is {:.2f}% of the larger side (tolerance {:g}% = {:,.2f})".format(
                residual, abs(residual) / scale * 100.0, tolerance_pct, tol_abs),
            "Add the next bridge item with evidence (common: refunds, tax, timing cut-off, test accounts, currency), then re-run; if nothing fits, the metric definitions differ and the gap is real.")

    summary = {
        "metric": doc.get("metric"), "unit": doc.get("unit"),
        "left": {"system": left.get("system"), "kind": left.get("kind"), "value": lv, "period": "{}..{}".format(*lp)},
        "right": {"system": right.get("system"), "kind": right.get("kind"), "value": rv, "period": "{}..{}".format(*rp)},
        "difference": diff, "items": items, "bridged": bridged, "residual": residual,
        "tolerance_pct": tolerance_pct, "tolerance_abs": tol_abs, "result": result,
    }
    return [summary], findings


def emit(summary: Dict[str, Any], findings: List[Dict[str, Any]], source: str, fmt: str) -> int:
    """Print the reconciliation report in text or JSON form and return the exit code."""
    s = summary
    left, right = s["left"], s["right"]
    if fmt == "json":
        print(json.dumps({
            "verdict": "PASS" if not findings else "FIX",
            "source": source, "summary": s, "findings": findings,
            "next_actions": [f["fix"] for f in findings][:3],
        }, indent=2))
        return 0 if not findings else 1

    verdict = "PASS" if not findings else "FIX {} issue(s)".format(len(findings))
    print("{} — {} reconciliation, {} ({} vs {})".format(
        verdict, s["metric"], left["period"], left["system"], right["system"]))
    print("Read from {}: left {:,.2f} {} ({}), right {:,.2f} {} ({})".format(
        source, left["value"], s["unit"] or "", left["system"], right["value"], s["unit"] or "", right["system"]))
    print("Difference: left - right = {:,.2f}".format(s["difference"]))
    if s["items"]:
        print("Bridge items ({}):".format(len(s["items"])))
        for it in s["items"]:
            print("  {:+,.2f}  {} — evidence: {}".format(
                it["amount"], it["label"], it["evidence"] or "MISSING"))
        print("Bridged: {:,.2f} of {:,.2f}; residual {:+,.2f} (tolerance {:g}% = {:,.2f})".format(
            s["bridged"], s["difference"], s["residual"], s["tolerance_pct"], s["tolerance_abs"]))
    else:
        print("No bridge items; residual {:+,.2f} (tolerance {:g}% = {:,.2f})".format(
            s["residual"], s["tolerance_pct"], s["tolerance_abs"]))
    print("Result: {}".format({"AGREE": "the two values agree within tolerance",
                               "BRIDGED": "the gap is fully explained by the bridge",
                               "RESIDUAL": "the gap is NOT explained"}[s["result"]]))
    if findings:
        print("")
        for i, f in enumerate(findings, 1):
            print("{}. [{}] {} — {}".format(i, f["severity"], f["rule"], f["message"]))
            print("   Fix: {}".format(f["fix"]))
        print("")
        print("Next actions:")
        for i, f in enumerate(findings[:3], 1):
            print("  {}. {}".format(i, f["fix"]))
    return 0 if not findings else 1


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Reconcile two systems' values for one metric through a bridge of evidenced differences.")
    parser.add_argument("bridge", help="Path to the bridge JSON (left, right, items)")
    parser.add_argument("--tolerance", type=float, default=0.5,
                        help="Percent of the larger side allowed unexplained (default: 0.5)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default: text)")
    args = parser.parse_args()
    try:
        doc = load_bridge(args.bridge)
        summary, findings = reconcile(doc, args.tolerance)
    except Unusable as exc:
        print("BLOCKED: {}".format(exc), file=sys.stderr)
        sys.exit(2)
    sys.exit(emit(summary[0], findings, args.bridge, args.format))


if __name__ == "__main__":
    main()
