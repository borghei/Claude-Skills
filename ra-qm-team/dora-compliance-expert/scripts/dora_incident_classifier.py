#!/usr/bin/env python3
"""
DORA Incident Classifier

Classifies an ICT-related incident against the major-incident criteria of DORA
(Regulation (EU) 2022/2554, Art. 18) as specified in Commission Delegated
Regulation (EU) 2024/1772 (classification RTS), and lays out the Art. 19
reporting stages. Nothing is assumed: criteria you do not supply are reported
as "not provided", and the verdict says UNDETERMINED when they could change it.

Simplified reading of the RTS (verify against the legal text, Art. 1-8):
  - clients: > 10% of clients using the service, or > 50,000 clients
  - duration > 24 h; service downtime > 2 h (critical services)
  - geographical spread: significant impact in 2 or more Member States
  - data losses: any impact on availability/authenticity/integrity/confidentiality
  - economic impact: gross direct+indirect costs > EUR 100,000
  - critical services affected: a critical or important function is hit
  Major = critical services affected AND (data losses OR two other criteria met).

Exit codes: 0 not major, 1 major or undetermined, 2 unusable input.

Usage:
    dora_incident_classifier.py incident.json
    dora_incident_classifier.py --clients-affected 60000 --duration-hours 30 --services-critical critical
    dora_incident_classifier.py incident.json --format json
    dora_incident_classifier.py --template > incident.json
"""

import argparse
import json
import sys
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

SOURCE = "Delegated Regulation (EU) 2024/1772 (RTS on incident classification), 2024"
GEO = ["local", "national", "eu_multiple", "global"]
DATA = ["none", "availability", "authenticity", "integrity", "confidentiality", "multiple"]
CRIT = ["non_critical", "important", "critical", "multiple_critical"]
SPREAD_MET = {"eu_multiple", "global"}
CRIT_MET = {"important", "critical", "multiple_critical"}

CLIENT_PCT, CLIENT_ABS = 10.0, 50000
DURATION_H, DOWNTIME_H, ECON_EUR = 24.0, 2.0, 100000


class InputError(Exception):
    pass


def _num(cfg: Dict[str, Any], key: str, alias: Optional[str] = None) -> Optional[float]:
    v = cfg.get(key, cfg.get(alias) if alias else None)
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise InputError(f"{key} must be a number, got {v!r}")
    if v < 0:
        raise InputError(f"{key} must not be negative, got {v}")
    return float(v)


def _enum(cfg: Dict[str, Any], key: str, allowed: List[str]) -> Optional[str]:
    v = cfg.get(key)
    if v is None:
        return None
    if v not in allowed:
        raise InputError(f"{key}={v!r} is not one of {', '.join(allowed)}")
    return v


def _time(cfg: Dict[str, Any], key: str) -> Optional[datetime]:
    v = cfg.get(key)
    if v is None:
        return None
    try:
        return datetime.fromisoformat(str(v))
    except ValueError:
        raise InputError(f"{key}={v!r} is not ISO 8601 (YYYY-MM-DDTHH:MM:SS)")


def normalise(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Validate raw input; unknown values stay None (never defaulted)."""
    if not isinstance(cfg, dict):
        raise InputError("incident input must be a JSON object")
    inp = {
        "clients_affected": _num(cfg, "clients_affected"),
        "clients_affected_pct": _num(cfg, "clients_affected_pct"),
        "duration_hours": _num(cfg, "duration_hours"),
        "service_downtime_hours": _num(cfg, "service_downtime_hours"),
        "geographic_spread": _enum(cfg, "geographic_spread", GEO),
        "data_loss": _enum(cfg, "data_loss", DATA),
        "services_critical": _enum(cfg, "services_critical", CRIT),
        "economic_impact_eur": _num(cfg, "economic_impact_eur", "economic_impact"),
        "detection_time": cfg.get("detection_time"),
        "classification_time": cfg.get("classification_time"),
        "incident_description": cfg.get("incident_description", cfg.get("description", "")) or "",
        "suspected_malicious": cfg.get("suspected_malicious"),
    }
    d = _time(cfg, "detection_time")
    c = _time(cfg, "classification_time")
    if d and c and c < d:
        raise InputError(f"classification_time {cfg['classification_time']} is earlier than detection_time {cfg['detection_time']}")
    if not any(inp[k] is not None for k in (
            "clients_affected", "clients_affected_pct", "duration_hours", "service_downtime_hours",
            "geographic_spread", "data_loss", "services_critical", "economic_impact_eur")):
        raise InputError("no incident facts supplied (give at least one criterion; see --template)")
    return inp


def _tri(cond: List[Optional[bool]]) -> Optional[bool]:
    if any(c is True for c in cond):
        return True
    if all(c is False for c in cond):
        return False
    return None


def evaluate(inp: Dict[str, Any]) -> Dict[str, Any]:
    """Return per-criterion met flags (True/False/None=not provided) and the verdict."""
    crit = {}

    def row(name, met, value, rule, fix_missing):
        crit[name] = {"met": met, "value": value, "rule": rule, "source": SOURCE,
                      "missing": fix_missing if met is None else None}

    c_pct = None if inp["clients_affected_pct"] is None else inp["clients_affected_pct"] > CLIENT_PCT
    c_abs = None if inp["clients_affected"] is None else inp["clients_affected"] > CLIENT_ABS
    row("clients", _tri([c_pct, c_abs]),
        {"clients_affected": inp["clients_affected"], "clients_affected_pct": inp["clients_affected_pct"]},
        f"> {CLIENT_PCT:.0f}% of clients using the service or > {CLIENT_ABS:,} clients",
        "add clients_affected and clients_affected_pct")
    d = None if inp["duration_hours"] is None else inp["duration_hours"] > DURATION_H
    dt = None if inp["service_downtime_hours"] is None else inp["service_downtime_hours"] > DOWNTIME_H
    row("duration_downtime", _tri([d, dt]),
        {"duration_hours": inp["duration_hours"], "service_downtime_hours": inp["service_downtime_hours"]},
        f"incident duration > {DURATION_H:.0f} h or service downtime > {DOWNTIME_H:.0f} h",
        "add duration_hours and service_downtime_hours")
    g = inp["geographic_spread"]
    row("geographic_spread", None if g is None else g in SPREAD_MET, g,
        "significant impact in 2 or more Member States (eu_multiple, global)", "add geographic_spread")
    dl = inp["data_loss"]
    row("data_losses", None if dl is None else dl != "none", dl,
        "any impact on availability, authenticity, integrity or confidentiality of data", "add data_loss")
    e = inp["economic_impact_eur"]
    row("economic_impact", None if e is None else e > ECON_EUR, e,
        f"gross direct+indirect costs > EUR {ECON_EUR:,}", "add economic_impact_eur")
    s = inp["services_critical"]
    row("critical_services", None if s is None else s in CRIT_MET, s,
        "a critical or important function / service is affected", "add services_critical")

    cs = crit["critical_services"]["met"]
    dloss = crit["data_losses"]["met"]
    others = [crit[k]["met"] for k in ("clients", "duration_downtime", "geographic_spread", "economic_impact")]
    n_true = sum(1 for o in others if o is True)
    n_unk = sum(1 for o in others if o is None)
    best_other = (dloss is True) or n_true >= 2
    possible_other = (dloss is not False) or (n_true + n_unk >= 2)
    if cs is False or not possible_other:
        status = "not_major"
    elif cs is True and best_other:
        status = "major"
    else:
        status = "undetermined"
    missing = sorted({v["missing"] for v in crit.values() if v["missing"]}) if status == "undetermined" else []
    return {"criteria": crit, "status": status, "missing": missing,
            "criteria_met": n_true + (1 if dloss is True else 0) + (1 if cs is True else 0)}


def reporting_plan(inp: Dict[str, Any], status: str) -> Dict[str, Any]:
    if status == "not_major":
        return {"mandatory": False,
                "note": "Not a major incident on the supplied facts; handle internally. "
                        "Voluntary notification of significant cyber threats is possible (Art. 19(2))."}
    det = _time(inp, "detection_time")
    cls = _time(inp, "classification_time")
    plan = {"mandatory": status == "major",
            "conditional": status == "undetermined",
            "stages": {
                "initial_notification": {"rule": "within 4 hours of classifying the incident as major and no later than 24 hours after becoming aware of it",
                                         "article": "Art. 19(4)(a), RTS/ITS on reporting (2025)"},
                "intermediate_report": {"rule": "within 72 hours of the initial notification (and on each material update)",
                                        "article": "Art. 19(4)(b)"},
                "final_report": {"rule": "within one month of the latest intermediate report (or incident resolution)",
                                 "article": "Art. 19(4)(c)"}}}
    init = None
    if cls:
        init = cls + timedelta(hours=4)
    if det:
        cap = det + timedelta(hours=24)
        init = min(init, cap) if init else cap
        plan["stages"]["initial_notification"]["outer_limit_from_awareness"] = cap.isoformat()
    if init:
        inter = init + timedelta(hours=72)
        plan["stages"]["initial_notification"]["latest"] = init.isoformat()
        plan["stages"]["intermediate_report"]["latest"] = inter.isoformat()
        plan["stages"]["final_report"]["latest"] = (inter + timedelta(days=30)).isoformat()
        plan["note"] = "Dates assume each report is filed at its latest time; file earlier if you can (final stage approximated as 30 days)."
    else:
        plan["note"] = "Add detection_time and/or classification_time to get calendar deadlines."
    plan["client_notification"] = "Inform affected clients without undue delay where their financial interests are impacted (Art. 19(3))."
    return plan


def classify(inp: Dict[str, Any]) -> Dict[str, Any]:
    ev = evaluate(inp)
    status = ev["status"]
    fixes = []
    if status == "undetermined":
        fixes.append("Supply the missing facts: " + "; ".join(ev["missing"]) + ".")
    if status == "major":
        fixes.append("File the initial notification inside 4h of classification (24h from awareness at the latest).")
        fixes.append("Brief the management body and the incident owner; start the intermediate report (72h).")
    return {"verdict": status, "is_major_incident": status == "major", "input": inp,
            "classification": ev["criteria"], "criteria_met": ev["criteria_met"],
            "missing": ev["missing"], "reporting": reporting_plan(inp, status),
            "next_actions": fixes[:3], "basis": SOURCE}


def generate_notification_template(result: Dict[str, Any]) -> Dict[str, Any]:
    """Generate incident notification templates for all reporting stages."""
    inp = result["input"]
    severity = result.get("severity", {})
    reporting = result.get("reporting", {})

    template = {
        "initial_notification": {
            "_instructions": "Submit within 4 hours of classifying as major incident",
            "reporting_entity": {
                "entity_name": "[ENTITY NAME]",
                "entity_lei": None,
                "_note": "entity_lei and contact_* are null: the reporting entity must supply its own values",
                "entity_type": "[e.g., credit_institution]",
                "contact_person": None,
                "contact_email": None,
                "contact_phone": None,
            },
            "incident_details": {
                "incident_id": "[INTERNAL REFERENCE]",
                "detection_date_time": inp.get("detection_time", "[YYYY-MM-DDTHH:MM:SS]"),
                "classification_date_time": inp.get("classification_time") or "[YYYY-MM-DDTHH:MM:SS]",
                "incident_description": inp.get("incident_description", "[BRIEF DESCRIPTION]"),
                "suspected_malicious": inp.get("suspected_malicious"),
                "services_affected": "[LIST AFFECTED SERVICES]",
                "initial_impact_assessment": severity.get("description", ""),
                "severity_level": severity.get("level", ""),
            },
            "initial_classification": {
                "clients_affected_estimate": inp.get("clients_affected", 0),
                "estimated_duration": inp.get("duration_hours", 0),
                "geographic_scope": inp.get("geographic_spread", ""),
                "data_impact": inp.get("data_loss", ""),
                "critical_functions_affected": inp.get("services_critical", ""),
                "estimated_economic_impact_eur": inp.get("economic_impact_eur", 0),
            },
            "immediate_actions_taken": "[DESCRIBE CONTAINMENT AND INITIAL RESPONSE MEASURES]",
        },
        "intermediate_report": {
            "_instructions": "Submit within 72 hours of initial notification",
            "reference": {
                "initial_notification_id": "[REFERENCE TO INITIAL NOTIFICATION]",
                "initial_notification_date": "[DATE]",
            },
            "updated_assessment": {
                "updated_severity": "[UPDATED SEVERITY LEVEL]",
                "updated_clients_affected": "[UPDATED COUNT]",
                "updated_duration": "[ACTUAL OR ESTIMATED TOTAL DURATION]",
                "updated_economic_impact": "[UPDATED ESTIMATE]",
            },
            "root_cause_assessment": {
                "suspected_root_cause": "[INITIAL ROOT CAUSE ASSESSMENT]",
                "attack_vector": "[IF APPLICABLE — e.g., phishing, vulnerability exploitation, supply chain]",
                "threat_actor_assessment": "[IF KNOWN — nation-state, criminal, hacktivist, insider]",
            },
            "indicators_of_compromise": {
                "ip_addresses": [],
                "domains": [],
                "file_hashes": [],
                "signatures": [],
                "other_iocs": [],
            },
            "recovery_status": {
                "containment_status": "[CONTAINED / PARTIALLY CONTAINED / NOT CONTAINED]",
                "recovery_progress": "[PERCENTAGE OR STATUS DESCRIPTION]",
                "estimated_full_recovery": "[ESTIMATED DATE/TIME]",
                "services_restored": "[LIST SERVICES RESTORED]",
                "services_still_affected": "[LIST SERVICES STILL AFFECTED]",
            },
            "additional_measures_taken": "[DESCRIBE ADDITIONAL RESPONSE ACTIONS]",
        },
        "final_report": {
            "_instructions": "Submit within 1 month of intermediate report",
            "reference": {
                "initial_notification_id": "[REFERENCE]",
                "intermediate_report_id": "[REFERENCE]",
            },
            "complete_timeline": {
                "incident_start": "[DATE/TIME]",
                "detection": "[DATE/TIME]",
                "classification_as_major": "[DATE/TIME]",
                "containment_achieved": "[DATE/TIME]",
                "full_recovery": "[DATE/TIME]",
                "key_events": "[CHRONOLOGICAL LIST OF KEY EVENTS]",
            },
            "root_cause_analysis": {
                "root_cause": "[DETAILED ROOT CAUSE]",
                "contributing_factors": "[LIST CONTRIBUTING FACTORS]",
                "methodology_used": "[e.g., 5-Why, Fishbone, FTA]",
            },
            "complete_impact_assessment": {
                "total_clients_affected": "[FINAL COUNT]",
                "total_duration": "[TOTAL HOURS/DAYS]",
                "geographic_impact": "[MEMBER STATES / REGIONS AFFECTED]",
                "data_impact_detail": "[DETAILED DATA IMPACT DESCRIPTION]",
                "financial_impact_eur": "[TOTAL DIRECT AND INDIRECT COSTS]",
                "regulatory_impact": "[ANY REGULATORY CONSEQUENCES]",
                "reputational_impact": "[ASSESSMENT]",
            },
            "mitigation_measures": {
                "immediate_measures": "[MEASURES TAKEN DURING INCIDENT]",
                "short_term_measures": "[MEASURES IMPLEMENTED POST-INCIDENT]",
                "long_term_measures": "[PLANNED IMPROVEMENTS TO PREVENT RECURRENCE]",
                "timeline_for_implementation": "[DATES FOR EACH MEASURE]",
            },
            "lessons_learned": {
                "what_worked_well": "[LIST]",
                "areas_for_improvement": "[LIST]",
                "process_changes": "[PLANNED CHANGES TO PROCEDURES]",
                "technology_changes": "[PLANNED TECHNOLOGY INVESTMENTS]",
                "training_needs": "[IDENTIFIED TRAINING GAPS]",
            },
        },
    }

    if reporting.get("deadlines"):
        template["reporting_deadlines"] = reporting["deadlines"]

    return template


def verdict_line(r: Dict[str, Any]) -> str:
    v = r["verdict"]
    if v == "major":
        return "MAJOR INCIDENT: report to the competent authority (initial notification within 4h of classification)"
    if v == "undetermined":
        return "UNDETERMINED: cannot rule major in or out; missing " + "; ".join(r["missing"])
    return "NOT MAJOR on the supplied facts: no mandatory DORA notification"


def format_text_report(r: Dict[str, Any]) -> str:
    L = ["DORA INCIDENT CLASSIFICATION", "Basis: " + r["basis"]]
    inp = r["input"]
    if inp["incident_description"]:
        L.append("Incident: " + str(inp["incident_description"]))
    L.append("Read: %d of 8 criterion inputs provided" % sum(
        1 for k in ("clients_affected", "clients_affected_pct", "duration_hours", "service_downtime_hours",
                    "geographic_spread", "data_loss", "services_critical", "economic_impact_eur")
        if inp[k] is not None))
    L.append("")
    for name, c in r["classification"].items():
        mark = {True: "MET", False: "not met", None: "NOT PROVIDED"}[c["met"]]
        L.append(f"  {name:<18} {mark:<13} value={json.dumps(c['value'])}  rule: {c['rule']}")
        if c["missing"]:
            L.append(f"  {'':<18} fix: {c['missing']}")
    L.append("")
    rep = r["reporting"]
    if rep.get("mandatory") or rep.get("conditional"):
        L.append("REPORTING" + (" (applies if confirmed major)" if rep.get("conditional") else ""))
        for k, s in rep["stages"].items():
            L.append(f"  {k}: {s['rule']} [{s['article']}]" + (f" -> latest {s['latest']}" if s.get("latest") else ""))
        L.append("  " + rep["note"])
        L.append("  " + rep["client_notification"])
    else:
        L.append(rep["note"])
    if r["next_actions"]:
        L.append("")
        L.append("NEXT ACTIONS")
        for i, a in enumerate(r["next_actions"], 1):
            L.append(f"  {i}. {a}")
    L.append("")
    L.append(verdict_line(r))
    return "\n".join(L)


def generate_input_template() -> Dict[str, Any]:
    return {
        "_instructions": "Fill in what you know; delete keys you do not know (they are reported as not provided).",
        "clients_affected": 0,
        "clients_affected_pct": 0,
        "duration_hours": 0,
        "service_downtime_hours": 0,
        "geographic_spread": "local | national | eu_multiple | global",
        "data_loss": "none | availability | authenticity | integrity | confidentiality | multiple",
        "services_critical": "non_critical | important | critical | multiple_critical",
        "economic_impact_eur": 0,
        "detection_time": "YYYY-MM-DDTHH:MM:SS",
        "classification_time": "YYYY-MM-DDTHH:MM:SS",
        "incident_description": "Brief description of the incident",
        "suspected_malicious": False,
    }


def fail(msg: str) -> None:
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(2)


def main():
    p = argparse.ArgumentParser(
        description="Classify an ICT incident against DORA major-incident criteria (Art. 18, RTS 2024/1772). "
                    "Exit 0 not major, 1 major/undetermined, 2 unusable input.")
    p.add_argument("input", nargs="?", help="incident JSON file (same as --config)")
    p.add_argument("--config", help="incident JSON file")
    p.add_argument("--clients-affected", type=int, dest="clients_affected")
    p.add_argument("--clients-affected-pct", type=float, dest="clients_affected_pct",
                   help="percent of clients using the affected service")
    p.add_argument("--duration-hours", type=float, dest="duration_hours")
    p.add_argument("--service-downtime-hours", type=float, dest="service_downtime_hours")
    p.add_argument("--geographic-spread", dest="geographic_spread", choices=GEO)
    p.add_argument("--data-loss", dest="data_loss", choices=DATA)
    p.add_argument("--services-critical", dest="services_critical", choices=CRIT)
    p.add_argument("--economic-impact", type=float, dest="economic_impact", help="EUR")
    p.add_argument("--detection-time", dest="detection_time", help="ISO 8601")
    p.add_argument("--classification-time", dest="classification_time", help="ISO 8601")
    p.add_argument("--description")
    p.add_argument("--malicious", action="store_true")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write output to file")
    p.add_argument("--generate-template", action="store_true", dest="generate_template",
                   help="emit notification templates for the three reporting stages (JSON)")
    p.add_argument("--template", action="store_true", help="print an input template (JSON)")
    args = p.parse_args()

    if args.template:
        print(json.dumps(generate_input_template(), indent=2))
        return

    path = args.input or args.config
    cfg: Dict[str, Any] = {}
    if path:
        try:
            with open(path, encoding="utf-8") as f:
                cfg = json.load(f)
        except OSError as e:
            fail(f"cannot read {path}: {e.strerror}")
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            fail(f"{path} is not valid JSON: {e}")
    else:
        for k in ("clients_affected", "clients_affected_pct", "duration_hours", "service_downtime_hours",
                  "geographic_spread", "data_loss", "services_critical", "detection_time",
                  "classification_time"):
            v = getattr(args, k)
            if v is not None:
                cfg[k] = v
        if args.economic_impact is not None:
            cfg["economic_impact_eur"] = args.economic_impact
        if args.description:
            cfg["incident_description"] = args.description
        if args.malicious:
            cfg["suspected_malicious"] = True
    try:
        inp = normalise(cfg)
        result = classify(inp)
    except InputError as e:
        fail(str(e))

    if args.generate_template:
        output = json.dumps(generate_notification_template(result), indent=2)
    elif args.format == "json" or args.json:
        output = json.dumps(result, indent=2)
    else:
        output = format_text_report(result)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(output + "\n")
        print(f"written to {args.output}")
    else:
        print(output)
    sys.exit(0 if result["verdict"] == "not_major" else 1)


if __name__ == "__main__":
    main()
