#!/usr/bin/env python3
"""Shared scoring engine for vendor_risk_scorer.py and vendor_comparison.py.

Library module, not a command. Rules are internal heuristics (no external
benchmark): scores run 1 (low risk) to 5 (critical risk). A field that is
absent from the input is reported as missing and never scored; a dimension
answering fewer than MIN_COVERAGE of its fields is "not assessed" and is left
out of the composite.
"""
import json
from typing import Any, Dict, List, Optional, Tuple

DIMENSIONS = ["financial", "operational", "compliance", "security", "reputational", "strategic"]
STANDARD_WEIGHTS = {"financial": 1.0, "operational": 1.0, "compliance": 1.0,
                    "security": 1.0, "reputational": 0.8, "strategic": 0.8}
CRITICAL_WEIGHTS = dict(STANDARD_WEIGHTS, compliance=2.0, security=2.0)
RISK_LEVELS: List[Tuple[float, str, str]] = [
    (1.5, "Low Risk", "Approve"),
    (2.5, "Moderate Risk", "Approve with Conditions"),
    (3.5, "High Risk", "Enhanced Due Diligence Required"),
    (5.0, "Critical Risk", "Reject or Require Remediation"),
]
MIN_COVERAGE = 0.6  # heuristic: share of a dimension's fields that must be answered
TIE_DELTA = 0.25    # heuristic: composites closer than this are not a meaningful difference

ENUMS = {
    "profitability": ["profitable", "break_even", "loss_making"],
    "audit_frequency": ["none", "annual", "semi_annual", "quarterly"],
    "pen_test_frequency": ["none", "annual", "semi_annual", "quarterly"],
    "market_position": ["leader", "established", "growing", "niche", "declining", "unknown"],
    "product_roadmap_alignment": ["high", "moderate", "low"],
    "lock_in_risk": ["low", "moderate", "high", "critical"],
}
FIELDS: Dict[str, Dict[str, str]] = {
    "financial": {"annual_revenue": "num", "years_in_business": "num", "profitability": "enum",
                  "audited_financials": "bool", "insurance_coverage": "bool"},
    "operational": {"employee_count": "num", "disaster_recovery_plan": "bool",
                    "business_continuity_tested": "bool", "geographic_redundancy": "bool",
                    "key_person_dependency": "bool", "dedicated_support": "bool"},
    "compliance": {"certifications": "list", "compliance_team_exists": "bool",
                   "audit_frequency": "enum", "breach_history": "bool"},
    "security": {"encryption_at_rest": "bool", "encryption_in_transit": "bool", "mfa_enforced": "bool",
                 "pen_test_frequency": "enum", "incident_response_plan": "bool",
                 "soc2_type2": "bool", "zero_trust_architecture": "bool"},
    "reputational": {"public_breaches": "num", "litigation_history": "bool", "negative_press": "bool",
                     "glassdoor_rating": "num", "client_references_available": "bool"},
    "strategic": {"market_position": "enum", "product_roadmap_alignment": "enum",
                  "lock_in_risk": "enum", "exit_strategy_feasible": "bool"},
}


class InputError(Exception):
    """Unusable input: caller prints one line and exits 2."""


def load_json(path: str) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        raise InputError(f"cannot read {path}: {e.strerror or e}")
    except UnicodeDecodeError:
        raise InputError(f"{path} is not UTF-8 text")
    if not text.strip():
        raise InputError(f"{path} is empty")
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise InputError(f"{path} is not valid JSON ({e.msg} at line {e.lineno})")


def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def validate(name: str, dim: str, data: Dict[str, Any]) -> None:
    for key, kind in FIELDS[dim].items():
        if key not in data or data[key] is None:
            continue
        v = data[key]
        ok = ((kind == "bool" and isinstance(v, bool)) or (kind == "num" and _is_num(v) and v >= 0)
              or (kind == "list" and isinstance(v, list) and all(isinstance(x, str) for x in v))
              or (kind == "enum" and v in ENUMS[key]))
        if not ok:
            want = {"bool": "true/false", "num": "a non-negative number", "list": "a list of strings",
                    "enum": "one of " + "/".join(ENUMS.get(key, []))}[kind]
            raise InputError(f"{name}: {dim}.{key} = {json.dumps(v)} must be {want}")
    if "glassdoor_rating" in data and _is_num(data["glassdoor_rating"]) and data["glassdoor_rating"] > 5:
        raise InputError(f"{name}: reputational.glassdoor_rating = {data['glassdoor_rating']} must be 0-5")


class Dim:
    """Accumulates one dimension's score, positives, gaps and missing fields."""

    def __init__(self, name: str, data: Dict[str, Any], base: int):
        self.name, self.data, self.score = name, data, base
        self.good: List[str] = []
        self.gaps: List[Dict[str, str]] = []
        self.answered = [k for k in FIELDS[name] if data.get(k) is not None]
        self.missing = [k for k in FIELDS[name] if data.get(k) is None]

    def has(self, key: str) -> bool:
        return self.data.get(key) is not None

    def val(self, key: str) -> Any:
        return self.data.get(key)

    def good_(self, delta: int, msg: str) -> None:
        self.score += delta
        self.good.append(msg)

    def gap(self, delta: int, key: str, severity: str, msg: str, fix: str) -> None:
        self.score += delta
        self.gaps.append({"dimension": self.name, "severity": severity, "field": f"{self.name}.{key}",
                          "value": json.dumps(self.data.get(key)), "finding": msg, "fix": fix})

    def flag(self, key: str, good_if: bool, good_d: int, bad_d: int, good_msg: str, bad_msg: str,
             severity: str, fix: str) -> None:
        if not self.has(key):
            return
        if bool(self.val(key)) == good_if:
            if good_d or good_msg:
                self.good_(good_d, good_msg)
        elif bad_msg:
            self.gap(bad_d, key, severity, bad_msg, fix)

    def result(self) -> Dict[str, Any]:
        cov = len(self.answered) / len(FIELDS[self.name])
        out: Dict[str, Any] = {"answered": len(self.answered), "total": len(FIELDS[self.name]),
                               "missing": self.missing}
        if cov < MIN_COVERAGE:
            out.update(score=None, findings=[], gaps=[],
                       note=f"not assessed: {len(self.answered)}/{len(FIELDS[self.name])} fields answered "
                            f"(need {int(MIN_COVERAGE * 100)}%)")
            return out
        out.update(score=max(1, min(5, self.score)), findings=self.good, gaps=self.gaps)
        return out


def _freq(d: Dim, key: str, label: str, fix: str) -> None:
    if not d.has(key):
        return
    v = d.val(key)
    if v in ("quarterly", "semi_annual"):
        d.good_(-1, f"{label}: {v}")
    elif v == "annual":
        d.good_(0, f"{label}: annual")
    else:
        d.gap(1, key, "major", f"No regular {label.lower()}", fix)


def score_financial(data: Dict[str, Any]) -> Dict[str, Any]:
    d = Dim("financial", data, 3)
    if d.has("annual_revenue"):
        r = d.val("annual_revenue")
        if r > 100_000_000:
            d.good_(-1, f"Revenue {r:,.0f} -- large revenue base")
        elif r < 5_000_000:
            d.gap(1, "annual_revenue", "minor", f"Revenue {r:,.0f} is under 5,000,000 -- thin financial buffer",
                  "Ask for 12-month cash runway and a parent/escrow guarantee")
    if d.has("years_in_business"):
        y = d.val("years_in_business")
        if y >= 10:
            d.good_(-1, f"{y:g} years in business -- established track record")
        elif y < 3:
            d.gap(1, "years_in_business", "minor", f"{y:g} years in business -- limited operating history",
                  "Require customer references older than 12 months and a source-code/data escrow clause")
    if d.has("profitability"):
        p = d.val("profitability")
        if p == "profitable":
            d.good_(-1, "Company is profitable")
        elif p == "loss_making":
            d.gap(1, "profitability", "minor", "Company is loss-making",
                  "Request latest funding/runway statement; add a financial-distress termination right")
    d.flag("audited_financials", True, 0, 1, "Audited financials available", "No audited financials",
           "minor", "Request the last two years of audited accounts or a bank/credit report")
    d.flag("insurance_coverage", True, 0, 0, "Insurance coverage in place", "No insurance coverage reported",
           "minor", "Require a certificate of cyber/professional-indemnity insurance")
    return d.result()


def score_operational(data: Dict[str, Any]) -> Dict[str, Any]:
    d = Dim("operational", data, 3)
    if d.has("employee_count"):
        n = d.val("employee_count")
        if n > 500:
            d.good_(-1, f"{n:g} employees -- robust operational capacity")
        elif n < 20:
            d.gap(1, "employee_count", "minor", f"{n:g} employees -- limited operational capacity",
                  "Confirm named support staff and a backup contact in the SLA")
    d.flag("disaster_recovery_plan", True, -1, 1, "Disaster recovery plan in place",
           "No disaster recovery plan", "blocker", "Require a documented DR plan with RTO/RPO before signature")
    d.flag("business_continuity_tested", True, -1, 1, "Business continuity plan tested",
           "Business continuity plan not tested", "major",
           "Request the latest BCP test report; contract for an annual test")
    d.flag("geographic_redundancy", True, -1, 0, "Geographic redundancy in place",
           "No geographic redundancy", "minor", "Ask for multi-region hosting or accept and document the risk")
    d.flag("key_person_dependency", False, 0, 1, "", "Key person dependency identified", "minor",
           "Require a documented succession/knowledge-transfer plan")
    d.flag("dedicated_support", True, 0, 0, "Dedicated support available", "No dedicated support",
           "minor", "Negotiate a named support contact and response-time SLA")
    return d.result()


def score_compliance(data: Dict[str, Any]) -> Dict[str, Any]:
    d = Dim("compliance", data, 3)
    if d.has("certifications"):
        c = d.val("certifications")
        if len(c) >= 3:
            d.good_(-2, "Certification portfolio: " + ", ".join(c))
        elif c:
            d.good_(-1, "Certifications held: " + ", ".join(c))
        else:
            d.gap(1, "certifications", "major", "No recognized certifications",
                  "Require ISO 27001 or SOC 2 Type II within a set period, or an independent audit now")
    d.flag("compliance_team_exists", True, -1, 0, "Dedicated compliance team exists",
           "No dedicated compliance team", "minor", "Ask who owns compliance and request their escalation path")
    _freq(d, "audit_frequency", "Audit cycle", "Contract for at least an annual independent audit and share the report")
    d.flag("breach_history", False, 0, 2, "", "Prior compliance breach on record", "blocker",
           "Obtain the incident report, root cause and remediation evidence before proceeding")
    return d.result()


def score_security(data: Dict[str, Any]) -> Dict[str, Any]:
    d = Dim("security", data, 3)
    er, et = d.val("encryption_at_rest"), d.val("encryption_in_transit")
    if d.has("encryption_at_rest") and d.has("encryption_in_transit"):
        if er and et:
            d.good_(-1, "Full encryption (at rest and in transit)")
        elif not er and not et:
            d.gap(2, "encryption_at_rest", "blocker", "No encryption at rest or in transit",
                  "Require AES-256 at rest and TLS 1.2+ in transit as a contract condition")
        else:
            miss = "at rest" if not er else "in transit"
            d.gap(0, "encryption_at_rest" if not er else "encryption_in_transit", "major",
                  f"Partial encryption: missing {miss}", f"Require encryption {miss} before go-live")
    elif d.has("encryption_at_rest") or d.has("encryption_in_transit"):
        k = "encryption_at_rest" if d.has("encryption_at_rest") else "encryption_in_transit"
        if not d.val(k):
            d.gap(1, k, "major", f"{k.replace('_', ' ')} is false", "Require it before go-live")
    d.flag("mfa_enforced", True, -1, 1, "MFA enforced", "MFA not enforced", "major",
           "Require MFA for all admin and customer-data access")
    _freq(d, "pen_test_frequency", "Penetration testing", "Require an annual third-party pen test and share the summary")
    d.flag("incident_response_plan", True, 0, 1, "Incident response plan in place",
           "No incident response plan", "major", "Require a written IR plan with a breach-notification SLA")
    d.flag("soc2_type2", True, -1, 0, "SOC 2 Type II report held", "No SOC 2 Type II report", "minor",
           "Request the current SOC 2 Type II report or an ISO 27001 certificate")
    d.flag("zero_trust_architecture", True, -1, 0, "Zero trust architecture implemented", "", "minor", "")
    return d.result()


def score_reputational(data: Dict[str, Any]) -> Dict[str, Any]:
    d = Dim("reputational", data, 2)
    if d.has("public_breaches"):
        b = d.val("public_breaches")
        if b > 2:
            d.gap(2, "public_breaches", "major", f"{b:g} public breaches", "Review each incident disclosure and the fixes made")
        elif b > 0:
            d.gap(1, "public_breaches", "minor", f"{b:g} public breach(es) on record", "Review the incident disclosure and fixes")
        else:
            d.good_(0, "No public breaches on record")
    d.flag("litigation_history", False, 0, 1, "", "Litigation history present", "minor",
           "Search court records; ask counsel to review open matters")
    d.flag("negative_press", False, 0, 1, "", "Negative press coverage identified", "minor",
           "Read the coverage and ask the vendor to respond in writing")
    if d.has("glassdoor_rating"):
        g = d.val("glassdoor_rating")
        if g >= 4.0:
            d.good_(-1, f"Employee rating {g:g}/5 -- strong")
        elif 0 < g < 3.0:
            d.gap(1, "glassdoor_rating", "minor", f"Employee rating {g:g}/5 is under 3.0",
                  "Probe attrition and support-team turnover in reference calls")
    d.flag("client_references_available", True, 0, 1, "Client references available",
           "No client references available", "minor", "Require two references of similar size before signing")
    return d.result()


def score_strategic(data: Dict[str, Any]) -> Dict[str, Any]:
    d = Dim("strategic", data, 3)
    if d.has("market_position"):
        p = d.val("market_position")
        delta = {"leader": -2, "established": -1, "declining": 2}.get(p, 0)
        (d.gap(delta, "market_position", "major", "Market position: declining",
               "Plan a dual-source or exit path now") if p == "declining"
         else d.good_(delta, f"Market position: {p}"))
    if d.has("product_roadmap_alignment"):
        a = d.val("product_roadmap_alignment")
        if a == "low":
            d.gap(1, "product_roadmap_alignment", "minor", "Product roadmap alignment: low",
                  "Get roadmap commitments for needed features into the contract")
        else:
            d.good_(-1 if a == "high" else 0, f"Product roadmap alignment: {a}")
    if d.has("lock_in_risk"):
        l = d.val("lock_in_risk")
        if l in ("high", "critical"):
            d.gap(1 if l == "high" else 2, "lock_in_risk", "blocker" if l == "critical" else "major",
                  f"Lock-in risk: {l}", "Negotiate data export in open formats and a transition-assistance clause")
        else:
            d.good_(-1 if l == "low" else 0, f"Lock-in risk: {l}")
    d.flag("exit_strategy_feasible", True, 0, 1, "Exit strategy assessed as feasible",
           "Exit strategy not feasible", "major", "Document an exit plan with data-return timeline before signing")
    return d.result()


SCORERS = {"financial": score_financial, "operational": score_operational, "compliance": score_compliance,
           "security": score_security, "reputational": score_reputational, "strategic": score_strategic}


def assess(data: Any, name: str) -> Dict[str, Any]:
    """Score one vendor from raw questionnaire JSON or a prior scorer result."""
    if not isinstance(data, dict):
        raise InputError(f"{name}: top level must be a JSON object")
    present = [d for d in DIMENSIONS if isinstance(data.get(d), dict) and data[d]]
    for d in DIMENSIONS:
        if d in data and not isinstance(data[d], dict):
            raise InputError(f"{name}: '{d}' must be an object")
    if not present:
        raise InputError(f"{name}: none of the dimensions ({', '.join(DIMENSIONS)}) has any answers")
    dims: Dict[str, Dict[str, Any]] = {}
    for d in DIMENSIONS:
        raw = data.get(d) or {}
        if "score" in raw and isinstance(raw["score"], (int, float)) and not isinstance(raw["score"], bool):
            s = raw["score"]
            if not 1 <= s <= 5:
                raise InputError(f"{name}: {d}.score = {s} must be 1-5")
            dims[d] = {"score": int(round(s)), "findings": raw.get("findings", []), "gaps": [],
                       "answered": None, "total": None, "missing": [], "prescored": True}
            continue
        validate(name, d, raw)
        dims[d] = SCORERS[d](raw)
    for d, r in dims.items():
        if r["score"] is None and not r.get("note"):
            r["note"] = "not assessed"
    gaps = [g for d in DIMENSIONS for g in dims[d]["gaps"]]
    return {"vendor_name": str(data.get("vendor_name") or name),
            "service_description": data.get("service_description"), "dimensions": dims, "gaps": gaps}


def composite(dims: Dict[str, Dict[str, Any]], critical: bool,
              only: Optional[List[str]] = None) -> Tuple[Optional[float], List[str]]:
    w = CRITICAL_WEIGHTS if critical else STANDARD_WEIGHTS
    used = [d for d in DIMENSIONS if dims[d]["score"] is not None and (only is None or d in only)]
    if not used:
        return None, []
    return round(sum(dims[d]["score"] * w[d] for d in used) / sum(w[d] for d in used), 2), used


def level(comp: float) -> Tuple[str, str]:
    for t, lv, rec in RISK_LEVELS:
        if comp <= t:
            return lv, rec
    return RISK_LEVELS[-1][1], RISK_LEVELS[-1][2]


SEV_ORDER = {"blocker": 0, "major": 1, "minor": 2}


def ranked_gaps(gaps: List[Dict[str, str]]) -> List[Dict[str, str]]:
    return sorted(gaps, key=lambda g: SEV_ORDER.get(g["severity"], 3))
