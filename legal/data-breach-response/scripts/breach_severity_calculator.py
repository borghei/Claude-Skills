#!/usr/bin/env python3
"""
Breach Severity Calculator

Scores a personal data breach with the ENISA severity formula SE = (DPC x EI) + CB
(ENISA, "Recommendations for a methodology of the assessment of severity of personal
data breaches", 2013) and lists the notification duties of the regimes you say apply.

Exit codes: 0 = LOW (log internally, no external duty from the score),
            1 = MEDIUM or higher, or a deadline already expired (action needed),
            2 = unusable input (bad value, bad date, unreadable file).

Usage:
    python3 breach_severity_calculator.py --dpc 3 --ei 0.75 --confidentiality 0.5 --malicious
    python3 breach_severity_calculator.py --input breach.json --format json
    python3 breach_severity_calculator.py --dpc 3 --ei 1.0 --t0 2026-04-10T08:00:00 --regimes gdpr,pci
    python3 breach_severity_calculator.py --template > breach.json
"""

import argparse
import json
import sys
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

DPC_LABELS: Dict[int, str] = {1: "Simple demographic data", 2: "Behavioral or financial data",
                              3: "Sensitive personal data", 4: "Special category or highly sensitive data"}
EI_LABELS: Dict[float, str] = {0.25: "Negligible", 0.5: "Limited", 0.75: "Significant", 1.0: "Maximum (direct identifiers)"}
VALID_EI = [0.25, 0.5, 0.75, 1.0]
VALID_LOSS = [0.0, 0.25, 0.5]
REGIMES = ["gdpr", "ccpa", "hipaa", "pci", "nis2"]
# (regime, label, hours, urgent threshold). Sources: GDPR Art. 33(1); NIS2 Directive (EU) 2022/2555 Art. 23(4);
# PCI 24h is a common card-brand/acquirer contract term (heuristic: check your merchant agreement).
DEADLINES = [("gdpr", "GDPR Art. 33 SA notification (72h)", 72, 12),
             ("nis2", "NIS2 Art. 23 early warning (24h)", 24, 6),
             ("nis2", "NIS2 Art. 23 incident notification (72h)", 72, 12),
             ("pci", "PCI card-brand notice (24h, contract term)", 24, 6)]
THRESHOLD_NOTE = ("ENISA bands are a scoring aid: the legal test under GDPR Art. 33/34 is risk to rights "
                  "and freedoms, so a LOW score still needs a documented reasoned decision (Art. 33(5)).")


class InputError(Exception):
    pass


def calculate_cb(confidentiality: float, integrity: float, availability: float, malicious: bool):
    comps = {"confidentiality_loss": confidentiality, "integrity_loss": integrity,
             "availability_loss": availability, "malicious_intent": 0.5 if malicious else 0.0}
    return sum(comps.values()), comps


def calculate_severity(dpc: int, ei: float, cb: float):
    se = round(dpc * ei + cb, 2)
    if se < 2:
        return se, "LOW"
    if se < 3:
        return se, "MEDIUM"
    if se < 4:
        return se, "HIGH"
    return se, "VERY HIGH"


def obligations(verdict: str, regimes: List[str]) -> List[Dict[str, str]]:
    out = [{"regulation": "GDPR Art. 33(5)", "action": "Record the breach and the reasoning in the breach register",
            "deadline": "Immediately", "trigger": "Every breach"}]
    if "gdpr" in regimes:
        if verdict != "LOW":
            out.append({"regulation": "GDPR Art. 33", "action": "Notify the supervisory authority",
                        "deadline": "72 hours from T0", "trigger": f"Score {verdict}: risk is likely"})
        if verdict in ("HIGH", "VERY HIGH"):
            out.append({"regulation": "GDPR Art. 34", "action": "Notify affected data subjects",
                        "deadline": "Without undue delay", "trigger": f"Score {verdict}: high risk"})
        if verdict == "VERY HIGH":
            out.append({"regulation": "GDPR Art. 34(3)(c)", "action": "Public communication if individual notice is disproportionate effort",
                        "deadline": "Without undue delay", "trigger": "Score VERY HIGH"})
    if "ccpa" in regimes:
        out.append({"regulation": "California Civ. Code 1798.82", "action": "Notify affected California residents",
                    "deadline": "Most expedient time possible", "trigger": "Unencrypted personal information acquired"})
    if "nis2" in regimes:
        out.append({"regulation": "NIS2 Art. 23", "action": "Early warning, then incident notification, to the CSIRT",
                    "deadline": "24h early warning, 72h notification", "trigger": "Significant incident at an essential/important entity"})
    if "hipaa" in regimes:
        out.append({"regulation": "HIPAA 45 CFR 164.404-408", "action": "Notify individuals and HHS (media if >500 in a state)",
                    "deadline": "60 days from discovery", "trigger": "Unsecured PHI compromised"})
    if "pci" in regimes:
        out.append({"regulation": "PCI DSS / card-brand rules", "action": "Notify acquirer and card brands",
                    "deadline": "24 hours (check merchant agreement)", "trigger": "Cardholder data compromised"})
    return out


def countdown(t0: datetime, now: datetime, regimes: List[str]) -> Dict[str, Any]:
    rows = []
    for reg, label, hours, urgent in DEADLINES:
        if reg not in regimes:
            continue
        due = t0 + timedelta(hours=hours)
        rem = round((due - now).total_seconds() / 3600, 1)
        rows.append({"label": label, "due": due.isoformat(timespec="seconds"), "remaining_hours": rem,
                     "status": "EXPIRED" if rem <= 0 else "URGENT" if rem <= urgent else "OK"})
    return {"t0": t0.isoformat(timespec="seconds"), "now": now.isoformat(timespec="seconds"),
            "elapsed_hours": round((now - t0).total_seconds() / 3600, 1), "deadlines": rows}


def parse_dt(text: str) -> datetime:
    try:
        return datetime.fromisoformat(str(text))
    except ValueError:
        raise InputError(f"invalid date '{text}': use ISO 8601, e.g. 2026-04-10T08:00:00")


def validate(p: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for key in ("dpc", "ei"):
        if p.get(key) is None:
            raise InputError(f"missing required value '{key}' (dpc 1-4, ei 0.25/0.5/0.75/1.0)")
    for key in ("dpc", "ei", "confidentiality", "integrity", "availability"):
        if isinstance(p.get(key), bool):
            raise InputError(f"{key} must be a number, not true/false")
    if "malicious" in p and not isinstance(p["malicious"], bool):
        raise InputError("malicious must be true or false")
    try:
        dpc = int(p["dpc"])
        ei = float(p["ei"])
    except (TypeError, ValueError):
        raise InputError("dpc must be an integer 1-4 and ei a number")
    if dpc not in DPC_LABELS or dpc != float(p["dpc"]):
        raise InputError(f"dpc {p['dpc']} invalid: choose 1, 2, 3 or 4")
    if ei not in VALID_EI:
        raise InputError(f"ei {p['ei']} invalid: choose one of {VALID_EI}")
    out["dpc"], out["ei"] = dpc, ei
    for key in ("confidentiality", "integrity", "availability"):
        try:
            val = float(p.get(key) or 0)
        except (TypeError, ValueError):
            raise InputError(f"{key} must be a number")
        if val not in VALID_LOSS:
            raise InputError(f"{key} {p.get(key)} invalid: choose one of {VALID_LOSS}")
        out[key] = val
    out["malicious"] = bool(p.get("malicious", False))
    regimes = p.get("regimes") or ["gdpr"]
    if isinstance(regimes, str):
        regimes = [r.strip().lower() for r in regimes.split(",") if r.strip()]
    bad = [r for r in regimes if r not in REGIMES]
    if bad:
        raise InputError(f"unknown regime {bad}: choose from {REGIMES}")
    out["regimes"] = regimes
    out["t0"] = parse_dt(p["t0"]) if p.get("t0") else None
    out["now"] = parse_dt(p["now"]) if p.get("now") else datetime.now()
    return out


def assess(p: Dict[str, Any]) -> Dict[str, Any]:
    cb, comps = calculate_cb(p["confidentiality"], p["integrity"], p["availability"], p["malicious"])
    se, verdict = calculate_severity(p["dpc"], p["ei"], cb)
    obs = obligations(verdict, p["regimes"])
    cd = countdown(p["t0"], p["now"], p["regimes"]) if p["t0"] else None
    findings: List[Dict[str, str]] = []
    if verdict != "LOW":
        findings.append({"rule": "severity-band", "quote": f"SE = ({p['dpc']} x {p['ei']}) + {round(cb, 2)} = {se}",
                         "threshold": "MEDIUM >= 2, HIGH >= 3, VERY HIGH >= 4 (ENISA 2013)",
                         "fix": ("Notify the supervisory authority within 72h of T0" +
                                 ("; notify data subjects without undue delay" if verdict != "MEDIUM" else "")) })
    near = [t for t in (2, 3, 4) if 0 < t - se <= 0.25]
    if near:
        findings.append({"rule": "borderline", "quote": f"SE {se} is within 0.25 below {near[0]}",
                         "threshold": "heuristic: 0.25 is one ENISA scoring step",
                         "fix": f"Treat as the next band up unless you can document why a score of {se} is not understated"})
    if cd:
        for d in cd["deadlines"]:
            if d["status"] == "EXPIRED":
                findings.append({"rule": "deadline-expired", "quote": f"{d['label']} was due {d['due']}",
                                 "threshold": d["label"],
                                 "fix": "File now with what is known and state the reason for delay (GDPR Art. 33(1) last sentence; phased filing Art. 33(4))"})
    fields = [("Date and time of awareness (T0)", p["t0"].isoformat(timespec="seconds") if p["t0"] else "not provided"),
              ("Data category (DPC)", f"{p['dpc']} - {DPC_LABELS[p['dpc']]}"),
              ("Ease of identification (EI)", f"{p['ei']} - {EI_LABELS[p['ei']]}"),
              ("Loss types", ", ".join(k for k in ("confidentiality", "integrity", "availability") if p[k]) or "none recorded"),
              ("Malicious intent", "yes" if p["malicious"] else "no"),
              ("Severity", f"{verdict} (SE {se})"),
              ("Regimes assessed", ", ".join(p["regimes"]))]
    artifact = "## Breach register entry\n\n" + "\n".join(f"- **{k}:** {v}" for k, v in fields)
    artifact += ("\n- **Number of data subjects / records:** not provided\n- **Measures taken:** not provided"
                 "\n- **Likely consequences:** not provided\n\n_Art. 33(3) requires the last three fields in the SA notice._")
    nxt: List[str] = []
    if cd and any(d["status"] == "EXPIRED" for d in cd["deadlines"]):
        nxt.append("File the overdue notice now, with reasons for the delay.")
    if verdict != "LOW":
        nxt.append("Prepare the SA notification (Art. 33(3) content) and file within 72h of T0.")
    if verdict in ("HIGH", "VERY HIGH"):
        nxt.append("Draft the data-subject notice (Art. 34(2)): nature, contact point, consequences, measures.")
    if not nxt:
        nxt.append("Record the breach and the scoring rationale in the register (Art. 33(5)).")
    return {"verdict": verdict, "severity_score": se, "formula": f"SE = ({p['dpc']} x {p['ei']}) + {round(cb, 2)} = {se}",
            "cb_components": comps, "read": {"dpc": p["dpc"], "ei": p["ei"], "regimes": p["regimes"],
                                              "t0": p["t0"].isoformat(timespec="seconds") if p["t0"] else None},
            "note": THRESHOLD_NOTE, "notification_obligations": obs, "countdown": cd, "findings": findings,
            "next_actions": nxt[:3], "artifact": artifact}


def render(r: Dict[str, Any]) -> str:
    lines = [f"Read: DPC {r['read']['dpc']}, EI {r['read']['ei']}, regimes {', '.join(r['read']['regimes'])}"
             + (f", T0 {r['read']['t0']}" if r["read"]["t0"] else ", no T0 given (deadlines not computed)"),
             r["formula"], f"Verdict: {r['verdict']}", r["note"], ""]
    if r["countdown"]:
        lines.append("Deadlines:")
        for d in r["countdown"]["deadlines"]:
            lines.append(f"  [{d['status']}] {d['label']}: due {d['due']} ({d['remaining_hours']}h)")
        lines.append("")
    lines.append("Obligations:")
    for o in r["notification_obligations"]:
        lines.append(f"  - {o['regulation']}: {o['action']} | {o['deadline']} | when: {o['trigger']}")
    if r["findings"]:
        lines.append("\nFindings:")
        for i, f in enumerate(r["findings"], 1):
            lines.append(f"  {i}. [{f['rule']}] {f['quote']} (rule: {f['threshold']})\n     Fix: {f['fix']}")
    lines.append("\nNext actions:")
    for i, a in enumerate(r["next_actions"], 1):
        lines.append(f"  {i}. {a}")
    lines += ["", r["artifact"], ""]
    lines.append("PASS: LOW severity, log internally" if not r["findings"]
                 else f"FIX {len(r['findings'])} finding(s): severity {r['verdict']}")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="ENISA breach severity calculator (exit 0 LOW, 1 action needed, 2 bad input)")
    ap.add_argument("--input", help="JSON file with the same keys as --template")
    ap.add_argument("--dpc", type=int, help="Data category 1-4")
    ap.add_argument("--ei", type=float, help="Ease of identification 0.25/0.5/0.75/1.0")
    ap.add_argument("--confidentiality", type=float, help="0, 0.25 or 0.5")
    ap.add_argument("--integrity", type=float, help="0, 0.25 or 0.5")
    ap.add_argument("--availability", type=float, help="0, 0.25 or 0.5")
    ap.add_argument("--malicious", action="store_true", help="Malicious intent (+0.5)")
    ap.add_argument("--t0", help="Moment of awareness, ISO 8601")
    ap.add_argument("--now", help="Override the current time (ISO 8601), for reproducible runs")
    ap.add_argument("--regimes", help=f"Comma list from {REGIMES} (default: gdpr)")
    ap.add_argument("--template", action="store_true", help="Print an input template and exit")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="Alias for --format json")
    a = ap.parse_args()
    if a.template:
        print(json.dumps({"dpc": None, "ei": None, "confidentiality": 0, "integrity": 0, "availability": 0,
                          "malicious": False, "regimes": ["gdpr"], "t0": None}, indent=2))
        return 0
    try:
        params: Dict[str, Any] = {}
        if a.input:
            try:
                with open(a.input, encoding="utf-8") as fh:
                    params = json.load(fh)
            except (OSError, ValueError) as e:
                raise InputError(f"cannot read {a.input}: {e}")
            if not isinstance(params, dict):
                raise InputError(f"{a.input} must hold a JSON object")
        for k in ("dpc", "ei", "confidentiality", "integrity", "availability", "t0", "now", "regimes"):
            if getattr(a, k) is not None:
                params[k] = getattr(a, k)
        if a.malicious:
            params["malicious"] = True
        result = assess(validate(params))
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if a.format == "json" or a.json:
        print(json.dumps(result, indent=2, default=str))
    else:
        print(render(result))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
