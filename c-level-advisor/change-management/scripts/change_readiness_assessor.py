#!/usr/bin/env python3
"""Change Readiness Assessor - ADKAR readiness, resistance patterns and change fatigue.

Reads a JSON file of ADKAR scores (0-100 per phase), observed resistance patterns and the
list of changes already running. Weights, bands and fatigue rules are internal heuristics
(see SKILL.md), not published benchmarks.

Exit codes: 0 ready, 1 findings to act on, 2 unusable input.
"""
import argparse
import json
import sys

from _common import InputError, load_json, number, run

ADKAR = {
    "awareness": (0.20, "Nobody told me why", ["Re-communicate the WHY with data", "Record a leader video explaining the change", "Publish an FAQ"]),
    "desire": (0.25, "I understand but I don't agree", ["Hold 1:1s on individual concerns", "Involve resisters in designing the HOW", "Name the personal benefit per role"]),
    "knowledge": (0.20, "I want to but I don't know how", ["Run training sessions", "Publish step-by-step guides", "Open office hours and a help channel"]),
    "ability": (0.20, "I know how but I can't do it yet", ["Give practice time with reduced workload", "Pair each person with a buddy", "Staff a support desk"]),
    "reinforcement": (0.15, "We tried but went back to the old way", ["Recognise wins publicly", "Remove old-system access", "Report adoption weekly"]),
}
RESISTANCE = {
    "vocal_opposition": ("I understand but disagree", "desire", "medium"),
    "timing_challenge": ("Why now?", "awareness", "low"),
    "process_complaint": ("I wasn't consulted", "desire", "medium"),
    "capacity_excuse": ("I don't have time", "ability", "medium"),
    "historical_reference": ("We tried this before", "desire", "high"),
    "silent_noncompliance": ("No pushback but doesn't change", "desire", "high"),
    "malicious_compliance": ("Does it technically but undermines", "desire", "critical"),
}
TYPES = {
    "process": ("4-8", "ability"), "org": ("12-24", "desire"),
    "strategy": ("12-48", "awareness"), "culture": ("48-96", "reinforcement"),
}


def band(score):
    return "Strong" if score >= 70 else "Adequate" if score >= 50 else "Weak" if score >= 30 else "Critical"


def assess(data, type_override=None):
    ctype = type_override or data.get("change_type", "process")
    if ctype not in TYPES:
        raise InputError(f"change_type must be one of {', '.join(TYPES)}, got {ctype!r}")
    scores = data.get("adkar_scores")
    if not isinstance(scores, dict) or not scores:
        raise InputError("adkar_scores is required: an object with a 0-100 score for each of " + ", ".join(ADKAR))
    missing = [p for p in ADKAR if p not in scores]
    if missing:
        raise InputError("adkar_scores is missing: " + ", ".join(missing) + " (missing phases are not scored as a default)")
    unknown_pat = [p for p in data.get("resistance_patterns", []) if p not in RESISTANCE]
    if unknown_pat:
        raise InputError("unknown resistance_patterns " + ", ".join(map(repr, unknown_pat)) + "; valid: " + ", ".join(RESISTANCE))
    active = data.get("active_changes", [])
    if not isinstance(active, list):
        raise InputError("active_changes must be a list of {name, absorption_pct}")

    findings, phases, total = [], {}, 0.0
    for p, (w, symptom, fixes) in ADKAR.items():
        s = number(scores[p], f"adkar_scores.{p}")
        total += s * w
        phases[p] = {"score": s, "weight": w, "status": band(s), "failure_symptom": symptom}
        if s < 50:
            findings.append({"rule": "adkar-phase-below-50", "quote": f"{p} = {s}", "threshold": "score < 50 is Weak/Critical (heuristic)",
                             "fix": fixes[0] + "; then " + fixes[1].lower(), "severity": 2 if s < 30 else 1})
    overall = round(total, 1)
    label = "Ready" if overall >= 75 else "Conditionally Ready" if overall >= 55 else "Not Ready" if overall >= 35 else "High Risk"
    weakest = min(phases, key=lambda p: phases[p]["score"])

    resistance = []
    for name in data.get("resistance_patterns", []):
        signal, phase, sev = RESISTANCE[name]
        fix = ADKAR[phase][2][2]
        resistance.append({"pattern": name, "signal": signal, "broken_phase": phase, "severity": sev, "fix": fix})
        if sev in ("high", "critical"):
            findings.append({"rule": "resistance-" + sev, "quote": f"{name}: '{signal}'", "threshold": "severity high/critical",
                             "fix": f"{fix} (targets the {phase} phase)", "severity": 3 if sev == "critical" else 2})

    absorbed, unmeasured = [], []
    for c in active:
        if not isinstance(c, dict) or "name" not in c:
            raise InputError("each active_changes entry needs a name")
        if "absorption_pct" in c:
            absorbed.append(number(c["absorption_pct"], f"active_changes[{c['name']}].absorption_pct"))
        else:
            unmeasured.append(c["name"])
    avg = round(sum(absorbed) / len(absorbed), 1) if absorbed else None
    n = len(active)
    if n >= 4:
        fat = "Critical"
    elif n >= 3 and avg is not None and avg < 70:
        fat = "High"
    elif n >= 2:
        fat = "Moderate"
    else:
        fat = "Low"
    if fat in ("High", "Critical"):
        names = ", ".join(c["name"] for c in active)
        findings.append({"rule": "change-fatigue", "quote": f"{n} active changes ({names}), avg absorption {avg}%",
                         "threshold": "3+ active and <70% absorbed, or 4+ active (heuristic from SKILL.md)",
                         "fix": "Finish or pause the lowest-absorbed change before announcing this one", "severity": 2})
    if label in ("Not Ready", "High Risk"):
        findings.append({"rule": "overall-readiness", "quote": f"overall {overall}/100 ({label})", "threshold": "ready needs >= 55 (heuristic weights)",
                         "fix": f"Do not announce yet. Raise '{weakest}' (score {phases[weakest]['score']}) first: {ADKAR[weakest][2][0]}", "severity": 3 if label == "High Risk" else 2})
    findings.sort(key=lambda f: -f["severity"])
    return {
        "change_type": ctype, "change_description": data.get("change_description", ""),
        "typical_timeline_weeks": TYPES[ctype][0], "hardest_phase": TYPES[ctype][1],
        "read": {"adkar_phases": len(phases), "resistance_patterns": len(resistance), "active_changes": n,
                 "changes_without_absorption": unmeasured},
        "overall_readiness": overall, "readiness_label": label, "weakest_phase": weakest,
        "adkar": phases, "resistance": resistance,
        "fatigue": {"level": fat, "active_changes": n, "avg_absorption_pct": avg},
        "findings": findings, "next_actions": list(dict.fromkeys(f["fix"] for f in findings))[:3],
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
    }


def to_text(r):
    L = [f"CHANGE READINESS: {r['change_description'] or r['change_type']}",
         f"Read: {r['read']['adkar_phases']} ADKAR phases, {r['read']['resistance_patterns']} resistance patterns, {r['read']['active_changes']} active changes",
         f"Overall {r['overall_readiness']}/100 ({r['readiness_label']}); weakest phase: {r['weakest_phase']}; "
         f"typical {r['change_type']} timeline {r['typical_timeline_weeks']} weeks (heuristic)", ""]
    for p, a in r["adkar"].items():
        L.append(f"  {p:<14}{a['score']:>5}  {a['status']}")
    if r["read"]["changes_without_absorption"]:
        L.append("  absorption_pct missing for: " + ", ".join(r["read"]["changes_without_absorption"]))
    L += ["", "FINDINGS:"] if r["findings"] else []
    for f in r["findings"]:
        L.append(f"  - [{f['rule']}] {f['quote']} ({f['threshold']})\n      fix: {f['fix']}")
    if r["next_actions"]:
        L += ["", "NEXT ACTIONS:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", r["verdict"]]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="Assess change readiness (ADKAR) from a JSON file")
    ap.add_argument("--input", "-i", help="JSON file ('-' for stdin)")
    ap.add_argument("--type", choices=list(TYPES), help="override change_type in the file")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    r = assess(load_json(a.input), a.type)
    print(json.dumps(r, indent=2) if a.json or a.format == "json" else to_text(r))
    return 0 if not r["findings"] else 1


if __name__ == "__main__":
    run(main)
