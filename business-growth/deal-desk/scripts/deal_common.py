#!/usr/bin/env python3
"""deal_common.py - shared helpers for the deal-desk scripts (library, not a command).

Holds the minimal YAML reader, deal normalisation and the approval routing rules so that
`discount_authority_router.py` and `deal_review_packet.py` can never disagree.
Standard library only.
"""

from __future__ import annotations

import re
from typing import Any


class InputError(Exception):
    """Unusable input: reported as a one-line message and exit code 2."""


# ---------------------------------------------------------------- minimal YAML
def parse_yaml(text: str) -> dict[str, Any]:
    lines: list[tuple[int, str]] = []
    for raw in text.splitlines():
        line = raw.split(" #", 1)[0] if " #" in raw else raw
        if line.lstrip().startswith("#"):
            continue
        line = line.rstrip()
        if not line.strip():
            continue
        if "\t" in line[: len(line) - len(line.lstrip())]:
            raise InputError("tabs are not allowed for YAML indentation")
        indent = len(line) - len(line.lstrip(" "))
        lines.append((indent, line[indent:]))
    if not lines:
        raise InputError("input is empty")
    result, _ = _parse_block(lines, 0, lines[0][0])
    if not isinstance(result, dict):
        raise InputError("expected a YAML mapping of 'key: value' lines")
    return result


def _parse_block(lines, idx, indent):
    if idx >= len(lines):
        return None, idx
    if lines[idx][0] < indent:
        return None, idx
    if lines[idx][1].startswith("- "):
        return _parse_seq(lines, idx, lines[idx][0])
    return _parse_map(lines, idx, lines[idx][0])


def _parse_map(lines, idx, indent):
    out: dict[str, Any] = {}
    while idx < len(lines):
        cur_indent, content = lines[idx]
        if cur_indent < indent:
            break
        if cur_indent > indent or ":" not in content:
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
                out[key] = None
    return out, idx


def _parse_seq(lines, idx, indent):
    out: list[Any] = []
    while idx < len(lines):
        cur_indent, content = lines[idx]
        if cur_indent < indent or not content.startswith("- "):
            break
        rest = content[2:].strip()
        if not rest:
            idx += 1
            if idx < len(lines) and lines[idx][0] > indent:
                value, idx = _parse_block(lines, idx, lines[idx][0])
                out.append(value if value is not None else {})
            else:
                out.append(None)
        elif ":" in rest and not rest.startswith(('"', "'")):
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
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        return s[1:-1]
    low = s.lower()
    if low in ("true", "yes"):
        return True
    if low in ("false", "no"):
        return False
    if low in ("null", "~", ""):
        return None
    for conv in (int, float):
        try:
            return conv(s)
        except ValueError:
            pass
    return s


# ------------------------------------------------------------------ deal input
DEAL_KEYS = {
    "deal_id", "customer", "standard_acv", "requested_acv", "discount_pct",
    "contract_length_months", "payment_terms", "custom_legal_terms", "custom_sla",
    "mfn_requested", "liability_cap_multiplier", "custom_security_commitments",
    "custom_integration_required", "gross_margin_pct", "expected_renewal_years",
    "close_by_date", "justification", "strategic", "risk",
}
NUMERIC = ("standard_acv", "requested_acv", "discount_pct", "contract_length_months",
           "liability_cap_multiplier", "gross_margin_pct", "expected_renewal_years")


def to_num(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).replace(",", "").replace("$", "").replace("%", "").strip())
    except ValueError:
        return None


def load_deal(text: str) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Parse deal YAML. Returns (deal, data_findings). Raises InputError when unusable."""
    deal = parse_yaml(text)
    if not (set(deal) & DEAL_KEYS):
        raise InputError("no deal fields found (expected keys such as standard_acv, "
                         "requested_acv, discount_pct, contract_length_months)")
    findings: list[dict[str, str]] = []
    for key in NUMERIC:
        if key in deal and deal[key] is not None and to_num(deal[key]) is None:
            findings.append({
                "rule": "numeric field", "quote": f"{key}: {deal[key]}",
                "fix": f"write {key} as a plain number (e.g. {key}: 12)"})
            deal[key] = None
        elif key in deal:
            deal[key] = to_num(deal[key])
    unknown = sorted(set(deal) - DEAL_KEYS)
    if unknown:
        findings.append({
            "rule": "unrecognised key (ignored)", "quote": ", ".join(unknown),
            "fix": "rename to a supported key or remove: " + ", ".join(sorted(DEAL_KEYS))})
    return deal, findings


def effective_discount(deal: dict[str, Any]) -> tuple[float | None, list[dict[str, str]]]:
    """Discount % from the ACVs when both are given, else the stated discount_pct."""
    findings: list[dict[str, str]] = []
    std, req, stated = deal.get("standard_acv"), deal.get("requested_acv"), deal.get("discount_pct")
    derived = None
    if std and std > 0 and req is not None and req >= 0:
        derived = round((std - req) / std * 100, 1)
    if derived is not None and stated is not None and abs(derived - stated) > 0.5:
        findings.append({
            "rule": "discount conflicts with ACVs",
            "quote": f"discount_pct: {stated:g} but standard_acv {std:,.0f} -> requested_acv {req:,.0f} = {derived}%",
            "fix": f"routing uses the ACV-derived {derived}%; correct discount_pct or the ACVs"})
    if derived is not None:
        return derived, findings
    return stated, findings


# --------------------------------------------------------------------- routing
RANKING = ["Sales Manager", "Director", "VP Sales", "CRO", "CFO", "CEO"]

# Heuristic defaults (internal template, not an external benchmark). Tier = "above" this value.
DEFAULT_MATRIX: dict[str, Any] = {
    "discount_tiers": [(50, "CEO"), (40, "CRO"), (30, "VP Sales"), (20, "Director"), (10, "Sales Manager")],
    "acv_tiers": [(5_000_000, "CEO"), (1_000_000, "VP Sales"), (250_000, "Sales Manager")],
    "contract_length_tiers": [(36, "VP Sales"), (24, "Director"), (12, "Sales Manager")],
    "payment_terms_days": [(30, None), (45, "Sales Manager"), (60, "Director")],  # beyond last -> CFO
    "ranking": RANKING,
}


def matrix_from_yaml(data: dict[str, Any]) -> dict[str, Any]:
    """Build a matrix from parsed YAML. Tier lists are maps: {above: 40, approver: CRO}."""
    m = dict(DEFAULT_MATRIX)
    known = {"discount_tiers", "acv_tiers", "contract_length_tiers", "ranking", "payment_terms_days"}
    if not (set(data) & known):
        raise InputError("matrix has none of: " + ", ".join(sorted(known)))
    for key in ("discount_tiers", "acv_tiers", "contract_length_tiers"):
        if key in data:
            tiers = data[key]
            if not isinstance(tiers, list) or not all(
                    isinstance(t, dict) and to_num(t.get("above")) is not None and t.get("approver")
                    for t in tiers):
                raise InputError(f"matrix {key} must be a list of '- above: <number>' + 'approver: <role>' maps")
            m[key] = sorted(((to_num(t["above"]), str(t["approver"])) for t in tiers), reverse=True)
    if "ranking" in data:
        if not isinstance(data["ranking"], list) or not data["ranking"]:
            raise InputError("matrix ranking must be a list of roles, lowest to highest")
        m["ranking"] = [str(x) for x in data["ranking"]]
    if "payment_terms_days" in data:
        tiers = data["payment_terms_days"]
        if not isinstance(tiers, list) or not all(
                isinstance(t, dict) and to_num(t.get("above")) is not None for t in tiers):
            raise InputError("matrix payment_terms_days must be a list of 'above: <days>' + optional 'approver'")
        m["payment_terms_days"] = sorted(
            ((to_num(t["above"]), t.get("approver")) for t in tiers), key=lambda x: x[0])
    return m


def payment_days(terms: Any) -> int | None:
    m = re.search(r"(\d+)", str(terms or ""))
    return int(m.group(1)) if m else None


def _tier(value: float, tiers: list[tuple[float, str]]) -> tuple[float, str] | None:
    for threshold, approver in sorted(tiers, reverse=True):
        if value > threshold:
            return threshold, approver
    return None


def route(deal: dict[str, Any], matrix: dict[str, Any] | None = None) -> dict[str, Any]:
    """Required approvers from the deal's own fields. Missing fields are listed, never defaulted."""
    matrix = matrix or DEFAULT_MATRIX
    financial: list[str] = []
    legal: list[str] = []
    operational: list[str] = []
    rationale: list[str] = []
    missing: list[str] = []

    discount, _ = effective_discount(deal)
    acv = deal.get("requested_acv")
    months = deal.get("contract_length_months")
    terms = deal.get("payment_terms")

    def add(lst: list[str], who: str, why: str):
        if who not in lst:
            lst.append(who)
        rationale.append(why)

    if discount is None:
        missing.append("discount (give standard_acv + requested_acv, or discount_pct)")
    else:
        hit = _tier(discount, matrix["discount_tiers"])
        if hit:
            add(financial, hit[1], f"discount {discount:g}% is above {hit[0]:g}% -> {hit[1]}")
    if acv is None:
        missing.append("requested_acv")
    else:
        hit = _tier(acv, matrix["acv_tiers"])
        if hit:
            add(financial, hit[1], f"requested_acv ${acv:,.0f} is above ${hit[0]:,.0f} -> {hit[1]}")
    if months is None:
        missing.append("contract_length_months")
    else:
        hit = _tier(months, matrix["contract_length_tiers"])
        if hit:
            add(financial, hit[1], f"contract_length_months {months:g} is above {hit[0]:g} -> {hit[1]}")
    if terms is None:
        missing.append("payment_terms")
    else:
        days = payment_days(terms)
        approver = "CFO"
        if days is not None:
            approver = "CFO"
            for limit, who in matrix["payment_terms_days"]:
                if days <= limit:
                    approver = who
                    break
        if approver:
            add(financial, approver, f"payment_terms \"{terms}\" is non-standard -> {approver}")

    if deal.get("custom_legal_terms"):
        add(legal, "General Counsel", f"custom_legal_terms \"{deal['custom_legal_terms']}\" -> General Counsel")
    if deal.get("mfn_requested"):
        add(legal, "General Counsel", "mfn_requested -> CFO + General Counsel")
        add(financial, "CFO", "mfn_requested -> CFO")
    cap = deal.get("liability_cap_multiplier")
    if cap and cap > 1:
        add(legal, "General Counsel", f"liability_cap_multiplier {cap:g}x -> CFO + General Counsel")
        add(financial, "CFO", f"liability_cap_multiplier {cap:g}x -> CFO")
    if deal.get("custom_sla"):
        add(operational, "VP Customer Success", f"custom_sla \"{deal['custom_sla']}\" -> CS + Engineering")
        add(operational, "VP Engineering", "custom_sla -> Engineering concurrence")
    if deal.get("custom_security_commitments"):
        add(operational, "CISO", "custom_security_commitments -> CISO")
    if deal.get("custom_integration_required"):
        add(operational, "VP Engineering", "custom_integration_required -> VP Engineering")

    ranking = matrix["ranking"]
    rank = lambda a: ranking.index(a) if a in ranking else len(ranking)
    financial.sort(key=rank)

    if "CEO" in financial:
        sla = 5.0
    elif "CFO" in financial or "CRO" in financial:
        sla = 2.0
    elif financial:
        sla = 1.0
    else:
        sla = 0.5
    if not (financial or legal or operational) and not missing:
        rationale.append("no approver triggered: within rep authority on every supplied field")

    return {
        "approvers_financial": financial, "approvers_legal": legal,
        "approvers_operational": operational,
        "routing_mode": "hybrid" if (legal or operational) else "serial",
        "sla_business_days": sla, "rationale": rationale, "missing_fields": missing,
        "discount_pct_used": discount,
    }
