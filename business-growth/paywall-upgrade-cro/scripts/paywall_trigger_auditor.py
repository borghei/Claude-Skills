#!/usr/bin/env python3
"""Paywall Trigger Auditor - audit paywall trigger rules for timing, frequency and fairness.

Reads {"triggers": [...]} and checks each trigger against internal heuristics (each finding names
its rule). Fields that are absent are reported as "not set", never assumed to be safe or unsafe.

Exit codes: 0 no findings, 1 findings, 2 unusable input.

Usage:
    python3 paywall_trigger_auditor.py triggers.json
    python3 paywall_trigger_auditor.py triggers.json --format json
"""

import argparse
import json
import re
import sys

MIN_COOLDOWN_DAYS = 3      # heuristic
MAX_PER_MONTH = 3          # heuristic
MAX_PER_SESSION = 1        # heuristic
MIN_SECONDS_BEFORE = 5     # heuristic
VALID_TYPES = ["feature_gate", "usage_limit", "trial_expiration", "time_based", "milestone_based", "team_based"]
SHAME = re.compile(
    r"\b(no,?\s+i\s+(don'?t|do not|hate|want to miss|prefer)|i\s+(don'?t|do not)\s+(need|like|want)|"
    r"i'?ll\s+pay\s+full\s+price|i\s+hate\s+saving)", re.I)
HEURISTIC = "internal heuristic"


class InputError(Exception):
    pass


def num(trigger, key):
    v = trigger.get(key)
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise InputError(f"trigger {trigger.get('id', '?')!r}: {key} must be a number, got {v!r}")
    return v


def audit_trigger(t, i):
    tid = t.get("id", f"trigger_{i}")
    out = []

    def add(sev, quote, rule, fix):
        out.append({"trigger_id": tid, "severity": sev, "quote": quote, "rule": rule, "fix": fix})

    for field in ("id", "type", "timing"):
        if field not in t:
            add("error", "(missing)", f"required field '{field}'", f'Add "{field}" to trigger #{i + 1}')
    ttype = t.get("type")
    if ttype and ttype not in VALID_TYPES:
        add("warn", f"type: {ttype}", "unknown trigger type", f"Use one of: {', '.join(VALID_TYPES)}")

    cd = num(t, "cooldown_days")
    if cd is None:
        add("warn", "cooldown_days not set", f"cooldown after dismissal unknown ({HEURISTIC}: >= {MIN_COOLDOWN_DAYS} days)",
            f'Set "cooldown_days": {MIN_COOLDOWN_DAYS}')
    elif cd < MIN_COOLDOWN_DAYS:
        add("warn", f"cooldown_days: {cd}", f"{HEURISTIC}: >= {MIN_COOLDOWN_DAYS} days after a dismissal",
            f'Change "cooldown_days" to {MIN_COOLDOWN_DAYS} or more')

    pm = num(t, "max_per_month")
    if pm is None:
        add("warn", "max_per_month not set", f"no monthly cap ({HEURISTIC}: <= {MAX_PER_MONTH})", f'Set "max_per_month": {MAX_PER_MONTH}')
    elif pm > MAX_PER_MONTH:
        add("warn", f"max_per_month: {pm}", f"{HEURISTIC}: <= {MAX_PER_MONTH} per month", f'Change "max_per_month" to {MAX_PER_MONTH}')

    ps = num(t, "max_per_session")
    if ps is None:
        add("warn", "max_per_session not set", f"no session cap ({HEURISTIC}: <= {MAX_PER_SESSION})", f'Set "max_per_session": {MAX_PER_SESSION}')
    elif ps > MAX_PER_SESSION:
        add("warn", f"max_per_session: {ps}", f"{HEURISTIC}: <= {MAX_PER_SESSION} per session", f'Change "max_per_session" to {MAX_PER_SESSION}')

    delay = num(t, "min_seconds_before_trigger")
    if delay is not None and delay < MIN_SECONDS_BEFORE:
        add("warn", f"min_seconds_before_trigger: {delay}", f"{HEURISTIC}: >= {MIN_SECONDS_BEFORE}s after the screen loads",
            f'Change it to {MIN_SECONDS_BEFORE}')

    esc = t.get("has_escape_hatch")
    if esc is None:
        add("warn", "has_escape_hatch not set", "dismiss option unverified", 'Set "has_escape_hatch": true and show a visible "Not now"')
    elif esc is False:
        add("error", "has_escape_hatch: false", "a dismiss option is required; hiding it is a dark pattern",
            'Set "has_escape_hatch": true and add a "Not now" button')

    fba = t.get("fires_before_activation")
    if fba is None:
        add("warn", "fires_before_activation not set", "value-first rule unverified (paywall only after the aha moment)",
            'Set "fires_before_activation": false once the trigger waits for the activation event')
    elif fba:
        add("error", "fires_before_activation: true", "value-first rule: no paywall before the user has had value",
            "Gate the trigger on your activation event, then set it to false")

    if t.get("fires_during_active_task"):
        add("warn", "fires_during_active_task: true", "do not interrupt a task in progress",
            "Fire on a natural pause (task completed, session start) and set it to false")

    decline = t.get("decline_text")
    if isinstance(decline, str) and SHAME.search(decline):
        add("error", f"decline_text: {decline!r}", "shame language in decline text (dark pattern)",
            'Change "decline_text" to "Not now"')
    return out


def load(path):
    try:
        raw = sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc.strerror}")
    except UnicodeDecodeError:
        raise InputError(f"{path} is not UTF-8 text")
    if not raw.strip():
        raise InputError(f"{path} is empty")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise InputError(f"{path} is not valid JSON ({exc.msg} at line {exc.lineno})")
    if not isinstance(data, dict) or not isinstance(data.get("triggers"), list):
        raise InputError('expected {"triggers": [ {...}, ... ]}')
    if not data["triggers"]:
        raise InputError("'triggers' is empty; nothing to audit")
    if not all(isinstance(t, dict) for t in data["triggers"]):
        raise InputError("every entry in 'triggers' must be an object")
    return data


def build(data):
    trig = data["triggers"]
    findings = []
    for i, t in enumerate(trig):
        findings += audit_trigger(t, i)
    findings.sort(key=lambda x: 0 if x["severity"] == "error" else 1)
    types = sorted({t.get("type") for t in trig if t.get("type") in VALID_TYPES})
    errors = sum(1 for x in findings if x["severity"] == "error")
    n = len(findings)
    return {
        "verdict": "PASS" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}",
        "read": {"triggers": len(trig), "trigger_types_seen": types,
                 "trigger_types_not_used": sorted(set(VALID_TYPES) - set(types))},
        "summary": {"errors": errors, "warnings": n - errors},
        "findings": findings,
        "next_actions": [f"{x['trigger_id']}: {x['fix']}" for x in findings[:3]],
        "note": "Thresholds are internal heuristics, not measured benchmarks. Unused trigger types are information, not defects.",
    }


def render(r):
    out = ["Paywall trigger audit",
           f"Read: {r['read']['triggers']} trigger(s); types in use: {', '.join(r['read']['trigger_types_seen']) or 'none valid'}",
           f"Errors: {r['summary']['errors']}  Warnings: {r['summary']['warnings']}"]
    for x in r["findings"]:
        out += ["", f"[{x['severity'].upper()}] {x['trigger_id']}: {x['quote']}", f"  Rule: {x['rule']}", f"  Fix: {x['fix']}"]
    if r["next_actions"]:
        out += ["", "Next actions (highest impact first):"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    out += ["", r["note"], r["verdict"]]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description="Audit paywall trigger rules (JSON) for timing, frequency and fairness.")
    ap.add_argument("input_file", help='JSON file: {"triggers": [...]} ("-" for stdin)')
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    try:
        r = build(load(a.input_file))
    except InputError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else render(r))
    return 0 if not r["findings"] else 1


if __name__ == "__main__":
    sys.exit(main())
