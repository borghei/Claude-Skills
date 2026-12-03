#!/usr/bin/env python3
"""ISMS audit scheduler: risk-based annual plan from a control risk register.

Reads a CSV of controls (control_id, name, risk), checks it against the 93
ISO/IEC 27001:2022 Annex A controls, and schedules audits by risk.

Exit codes: 0 plan complete and clean, 1 findings (coverage gaps, bad rows),
2 unusable input.

Usage:
    isms_audit_scheduler.py controls.csv --year 2026
    isms_audit_scheduler.py --controls controls.csv --format json
    isms_audit_scheduler.py --demo
"""
import argparse
import csv
import json
import re
import sys
from datetime import datetime

# ISO/IEC 27001:2022 Annex A: number of controls per theme.
THEMES = {"A.5": 37, "A.6": 8, "A.7": 14, "A.8": 34}
TOTAL = sum(THEMES.values())  # 93
ID_RE = re.compile(r"^A\.([5-8])\.(\d{1,2})$")

# Internal heuristic (not from the standard): audits per year by risk.
FREQUENCY = {"critical": 4, "high": 2, "medium": 1, "low": 1}
ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}
QUARTERS = {"Q1": "January-March", "Q2": "April-June", "Q3": "July-September", "Q4": "October-December"}

DEMO = [
    ("A.5.15", "Access control", "high"),
    ("A.8.2", "Privileged access rights", "critical"),
    ("A.8.15", "Logging", "critical"),
    ("A.5.1", "Policies for information security", "medium"),
]


class InputError(Exception):
    pass


class OneLineParser(argparse.ArgumentParser):
    """Bad flag values give one BLOCKED line and exit 2, not a usage block."""

    def error(self, message):
        print(f"BLOCKED: {message.splitlines()[0]}", file=sys.stderr)
        sys.exit(2)


def valid_id(cid):
    m = ID_RE.match(cid)
    return bool(m) and 1 <= int(m.group(2)) <= THEMES["A." + m.group(1)]


def load_csv(path):
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read {path}: {e}")
    if not text.strip():
        raise InputError(f"{path} is empty")
    reader = csv.DictReader(text.splitlines())
    fields = [(h or "").strip().lower() for h in (reader.fieldnames or [])]
    idcol = "control_id" if "control_id" in fields else "id" if "id" in fields else None
    if idcol is None or "risk" not in fields:
        raise InputError(f"{path} needs a header with control_id (or id) and risk columns; got: {', '.join(fields) or 'none'}")
    rows = []
    for n, raw in enumerate(reader, start=2):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items() if k}
        if not any(row.values()):
            continue
        rows.append((n, row.get(idcol, ""), row.get("name", ""), row.get("risk", "").lower()))
    if not rows:
        raise InputError(f"{path} has a header but no control rows")
    return rows


def build(year, rows, quarters):
    findings, controls, seen = [], {}, {}
    for line, cid, name, risk in rows:
        if not valid_id(cid):
            findings.append({"line": line, "value": cid, "rule": "control id must be an ISO 27001:2022 Annex A id (A.5.1-A.5.37, A.6.1-A.6.8, A.7.1-A.7.14, A.8.1-A.8.34)",
                             "fix": f"replace '{cid}' with a real Annex A id or remove the row"})
            continue
        if cid in seen:
            findings.append({"line": line, "value": cid, "rule": f"duplicate control id (first seen on line {seen[cid]})",
                             "fix": f"delete line {line} or merge it into line {seen[cid]}"})
            continue
        seen[cid] = line
        if risk not in FREQUENCY:
            findings.append({"line": line, "value": f"{cid} risk='{risk}'", "rule": "risk must be critical, high, medium or low; control not scheduled",
                             "fix": f"set the risk of {cid} to one of critical|high|medium|low"})
            continue
        controls[cid] = {"name": name or "(no name given)", "risk": risk}
    missing = [f"A.{t}.{i}" for t, n in ((k[2:], v) for k, v in THEMES.items()) for i in range(1, n + 1) if f"A.{t}.{i}" not in controls]
    return controls, missing, findings


def dates_for(year, freq, slot):
    """Spread audits evenly; single/twice-yearly controls rotate across quarters
    (slot = running index) so no quarter carries the whole load."""
    base = [2, 5, 8, 11]
    if freq >= 4:
        months = base
    elif freq == 2:
        off = slot % 2
        months = [base[off], base[off + 2]]
    else:
        months = [base[slot % 4]]
    return [f"{year}-{m:02d}-15" for m in months]


def quarter_of(date):
    m = int(date[5:7])
    return "Q1" if m <= 3 else "Q2" if m <= 6 else "Q3" if m <= 9 else "Q4"


def plan_for(year, controls, quarters):
    schedule = {q: {"months": QUARTERS[q], "audits": []} for q in quarters}
    cmap = {}
    slots = {}
    for cid, c in controls.items():
        f = FREQUENCY[c["risk"]]
        slot = slots.get(f, 0)
        slots[f] = slot + 1
        ds = dates_for(year, f, slot)
        cmap[cid] = {**c, "audits_per_year": len(ds), "dates": ds}
        for d in ds:
            q = quarter_of(d)
            if q in schedule:
                schedule[q]["audits"].append({"control_id": cid, "name": c["name"], "risk": c["risk"], "date": d})
    for q in schedule.values():
        q["audits"].sort(key=lambda a: (ORDER[a["risk"]], a["date"], a["control_id"]))
    return schedule, cmap


def main():
    p = OneLineParser(description="Risk-based ISMS audit schedule from a control risk CSV (columns: control_id, name, risk).")
    p.add_argument("input", nargs="?", help="CSV file of controls (same as --controls)")
    p.add_argument("--controls", "-c", help="CSV file of controls")
    p.add_argument("--year", "-y", type=int, default=datetime.now().year, help="plan year (default: current year)")
    p.add_argument("--quarters", nargs="+", choices=list(QUARTERS), help="only list these quarters")
    p.add_argument("--format", "-f", choices=["text", "json", "markdown"], default="text", help="text (markdown plan, default) or json")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", "-o", help="write the plan to this file")
    p.add_argument("--demo", action="store_true", help="use 4 built-in demo controls (labelled DEMO DATA)")
    a = p.parse_args()
    fmt = "json" if a.json else a.format
    path = a.controls or a.input
    try:
        if not 2000 <= a.year <= 2100:
            raise InputError(f"year {a.year} is out of range 2000-2100")
        if a.demo and path:
            raise InputError("--demo cannot be combined with an input file; use one or the other")
        if a.demo:
            rows = [(i + 2, c, n, r) for i, (c, n, r) in enumerate(DEMO)]
        elif path:
            rows = load_csv(path)
        else:
            raise InputError("no input: pass a controls CSV (control_id,name,risk) or --demo")
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2

    qs = a.quarters or list(QUARTERS)
    controls, missing, findings = build(a.year, rows, qs)
    if not controls:
        print("BLOCKED: no schedulable controls in the input", file=sys.stderr)
        return 2
    schedule, cmap = plan_for(a.year, controls, qs)
    # Coverage gaps are findings unless demo (demo is a 4-control illustration).
    gap = bool(missing) and not a.demo
    if gap:
        shown = ", ".join(missing[:8]) + (f" ... (+{len(missing) - 8} more)" if len(missing) > 8 else "")
        findings.append({"line": None, "value": f"{len(controls)}/{TOTAL} Annex A controls scheduled", "rule": "plan must cover all 93 Annex A controls within the certification cycle (ISO/IEC 27001:2022)",
                         "fix": f"add rows with a risk rating for: {shown}"})
    risk_counts = {k: sum(1 for c in controls.values() if c["risk"] == k) for k in ORDER}
    total_audits = sum(c["audits_per_year"] for c in cmap.values())
    verdict = "DEMO (illustration only, not a compliance verdict)" if a.demo and not findings else "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    actions = []
    if gap:
        actions.append(f"Rate the {len(missing)} unscheduled Annex A controls and add them to the CSV.")
    if any(f["line"] for f in findings):
        actions.append("Correct the rejected rows listed under Findings and rerun.")
    actions.append("Obtain management approval of the plan and confirm auditor independence per area.")

    result = {
        "verdict": verdict, "demo": a.demo, "year": a.year,
        "read": {"rows": len(rows), "scheduled": len(controls), "rejected": sum(1 for f in findings if f["line"]), "source": "DEMO DATA" if a.demo else path},
        "coverage": {"scheduled": len(controls), "total": TOTAL, "missing": missing},
        "risk_distribution": risk_counts, "audits_planned": total_audits,
        "schedule": schedule, "controls": cmap, "findings": findings, "next_actions": actions[:3],
    }
    if fmt == "json":
        out = json.dumps(result, indent=2)
    else:
        L = [f"# ISMS Audit Plan {a.year}" + (" (DEMO DATA)" if a.demo else ""), "", f"Verdict: {verdict}",
             f"Read: {len(rows)} rows from {result['read']['source']}; {len(controls)} scheduled, {result['read']['rejected']} rejected.",
             f"Coverage: {len(controls)}/{TOTAL} Annex A controls; {total_audits} audits planned (heuristic frequency: critical 4x, high 2x, medium/low 1x per year).",
             f"Risk mix: " + ", ".join(f"{k} {v}" for k, v in risk_counts.items()), ""]
        for q, d in schedule.items():
            n = len(d["audits"])
            L += [f"## {q}: {d['months']} ({n} audit{'' if n == 1 else 's'})", "", "| Control | Name | Risk | Date |", "|---|---|---|---|"]
            L += [f"| {x['control_id']} | {x['name']} | {x['risk']} | {x['date']} |" for x in d["audits"]] + [""]
        if findings:
            L += ["## Findings", ""]
            for f in findings:
                where = f"line {f['line']}: " if f["line"] else ""
                L.append(f"- {where}`{f['value']}` - {f['rule']}. Fix: {f['fix']}.")
            L.append("")
        L += ["## Next actions", ""] + [f"{i}. {t}" for i, t in enumerate(actions[:3], 1)]
        out = "\n".join(L)
    if a.output:
        try:
            with open(a.output, "w", encoding="utf-8") as f:
                f.write(out + "\n")
        except OSError as e:
            print(f"BLOCKED: cannot write {a.output}: {e}", file=sys.stderr)
            return 2
        print(f"{verdict}: plan written to {a.output}")
    else:
        print(out)
    return 0 if not findings else 1


if __name__ == "__main__":
    sys.exit(main())
