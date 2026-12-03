#!/usr/bin/env python3
"""Founder Wellness Checker - screen for burnout signals and say what to change.

This is a screen, not a diagnosis. Input is flags or a JSON file (--input). Nothing is defaulted:
a factor you do not give is reported as "not provided" and left out of the screen.

Sources: sleep of 7+ hours for adults is the Sleep Research Society / AASM consensus (Watson et al.,
2015); 150 minutes of moderate activity a week is the WHO guideline (2020), roughly 3 sessions of
50 minutes. Every other threshold (hours worked, days off, decision fatigue, the early/mid/late
stage rule) is an internal heuristic of this skill and labelled as such.

Usage:
    python3 founder_wellness_checker.py --hours-per-week 65 --sleep-hours 5.5 --exercise-days 1
    python3 founder_wellness_checker.py --input checkin.json --format json

JSON keys: hours_per_week, sleep_hours, exercise_days, has_peer_group, has_coach,
           vacation_days, decision_fatigue

Exit codes: 0 no risk factors, 1 risk factors found, 2 unusable input.
"""

import argparse
import json
import sys

SEV = {"yellow": 1, "orange": 2, "red": 3}

STAGE_ACTIONS = {
    "early": "Protect recovery this week: cut commitments by about 20% for 2 weeks.",
    "mid": "Get work under 50 hours this week and book a first therapy or coaching session.",
    "late": "Tell your co-founder, board chair or most trusted advisor today, and see a doctor or "
            "therapist this week. Hold major decisions until you have support.",
}
STAGE_LABEL = {
    "healthy": "Healthy", "early": "Early warning (internal heuristic)",
    "mid": "Mid-stage (internal heuristic)", "late": "Late-stage (internal heuristic)",
}


class BadInput(Exception):
    pass


def num(raw, key, lo, hi, required=False, integer=False):
    v = raw.get(key)
    if v is None:
        if required:
            raise BadInput(f"{key} is required")
        return None
    if isinstance(v, bool):
        raise BadInput(f"{key} must be a number, got {v!r}")
    try:
        v = float(v)
    except (TypeError, ValueError):
        raise BadInput(f"{key} must be a number, got {v!r}")
    if not lo <= v <= hi:
        raise BadInput(f"{key} must be between {lo:g} and {hi:g}, got {v:g}")
    return int(v) if integer else v


def flag(raw, key):
    v = raw.get(key)
    if v is not None and not isinstance(v, bool):
        raise BadInput(f"{key} must be true or false, got {v!r}")
    return v


def screen(raw):
    hours = num(raw, "hours_per_week", 0, 168, required=True)
    sleep = num(raw, "sleep_hours", 0, 24, required=True)
    exercise = num(raw, "exercise_days", 0, 7, required=True, integer=True)
    vacation = num(raw, "vacation_days", 0, 183, integer=True)
    fatigue = num(raw, "decision_fatigue", 1, 10, integer=True)
    peer, coach = flag(raw, "has_peer_group"), flag(raw, "has_coach")

    findings, protective, status = [], [], {}

    def add(factor, level, quote, threshold, fix):
        status[factor] = level
        findings.append({"factor": factor, "level": level, "input": quote,
                         "threshold": threshold, "fix": fix})

    if hours > 70:
        add("work_hours", "red", f"{hours:g} hours/week", "> 70 (internal heuristic)",
            f"Cut {hours - 55:g} hours to reach 55: pick two recurring commitments to drop and one "
            "responsibility to hand over this week.")
    elif hours > 60:
        add("work_hours", "orange", f"{hours:g} hours/week", "> 60 (internal heuristic)",
            f"Cut {hours - 55:g} hours to reach 55: block two evenings as off and tell your team.")
    elif hours > 50:
        add("work_hours", "yellow", f"{hours:g} hours/week", "> 50 (internal heuristic)",
            f"Trim {hours - 50:g} hours to reach 50: end one working day early this week.")
    else:
        status["work_hours"] = "green"

    src = "Sleep Research Society / AASM consensus, 2015"
    if sleep < 5:
        add("sleep", "red", f"{sleep:g} hours/night", f"< 5 hours (heuristic cut); recommended 7+ ({src})",
            f"Move bedtime {round((7 - sleep) * 60)} minutes earlier in steps of 30 minutes over 2 weeks; "
            "see a doctor if short sleep is not a choice.")
    elif sleep < 6:
        add("sleep", "orange", f"{sleep:g} hours/night", f"< 6 hours (heuristic cut); recommended 7+ ({src})",
            f"Move bedtime {round((7 - sleep) * 60)} minutes earlier; set a hard phone-off time.")
    elif sleep < 7:
        add("sleep", "yellow", f"{sleep:g} hours/night", f"< 7 hours; recommended 7+ ({src})",
            f"Move bedtime {round((7 - sleep) * 60)} minutes earlier.")
    else:
        status["sleep"] = "green"
        protective.append(f"Sleep {sleep:g} hours/night (7+ recommended, {src})")

    who = "WHO guideline 2020: 150 min/week"
    if exercise == 0:
        add("exercise", "red", "0 exercise days/week", f"< 1 day; target 3 ({who})",
            "Book three 30-50 minute sessions in your calendar this week, starting with a 20-minute walk tomorrow.")
    elif exercise == 1:
        add("exercise", "orange", "1 exercise day/week", f"< 2 days; target 3 ({who})",
            "Add two more 30-50 minute sessions to the calendar this week.")
    elif exercise == 2:
        add("exercise", "yellow", "2 exercise days/week", f"< 3 days; target 3 ({who})",
            "Add one more 30-50 minute session to the calendar this week.")
    else:
        status["exercise"] = "green"
        protective.append(f"Exercise {exercise} days/week")

    if vacation is not None:
        if vacation < 3:
            add("recovery_days", "red", f"{vacation} days off in 6 months", "< 3 days (internal heuristic)",
                "Block 3 consecutive days off in the next 4 weeks and put them in the shared calendar now.")
        elif vacation < 7:
            add("recovery_days", "orange", f"{vacation} days off in 6 months", "< 7 days (internal heuristic)",
                f"Block {7 - vacation} more days off in the next 6 weeks.")
        elif vacation < 15:
            add("recovery_days", "yellow", f"{vacation} days off in 6 months", "< 15 days (internal heuristic)",
                f"Block {15 - vacation} more days off over the next quarter.")
        else:
            status["recovery_days"] = "green"
            protective.append(f"{vacation} days off in 6 months")

    if fatigue is not None:
        if fatigue >= 8:
            add("decision_fatigue", "red", f"decision fatigue {fatigue}/10", ">= 8 (internal heuristic)",
                "Name 5 decisions you made this week that someone else could own, and hand 3 over with written limits.")
        elif fatigue >= 6:
            add("decision_fatigue", "orange", f"decision fatigue {fatigue}/10", ">= 6 (internal heuristic)",
                "Hand over 3 recurring decisions with written limits (spend cap, who can say yes).")
        elif fatigue >= 4:
            add("decision_fatigue", "yellow", f"decision fatigue {fatigue}/10", ">= 4 (internal heuristic)",
                "Batch decisions into two fixed slots a day.")
        else:
            status["decision_fatigue"] = "green"

    if peer is False:
        add("peer_group", "orange", "has_peer_group=false", "no peer group (internal heuristic)",
            "Ask two founders at your stage for a monthly 90-minute meeting; first date within 3 weeks.")
    elif peer:
        status["peer_group"] = "green"
        protective.append("Active peer group")
    if coach is False:
        add("professional_support", "yellow", "has_coach=false", "no coach or therapist (internal heuristic)",
            "Book one intro session with a therapist or coach this month.")
    elif coach:
        status["professional_support"] = "green"
        protective.append("Coach or therapist in place")

    reds = sum(1 for v in status.values() if v == "red")
    oranges = sum(1 for v in status.values() if v == "orange")
    if reds >= 3 or (reds >= 2 and oranges >= 2):
        stage = "late"
    elif reds >= 1 or oranges >= 2:
        stage = "mid"
    elif oranges >= 1 or len(findings) >= 3:
        stage = "early"
    else:
        stage = "healthy"

    findings.sort(key=lambda f: -SEV[f["level"]])
    actions = []
    if stage in STAGE_ACTIONS:
        actions.append(STAGE_ACTIONS[stage])
    actions += [f["fix"] for f in findings if f["fix"] not in actions]
    not_provided = [k for k, v in (("vacation_days", vacation), ("decision_fatigue", fatigue),
                                   ("has_peer_group", peer), ("has_coach", coach)) if v is None]
    return {
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
        "read": {"hours_per_week": hours, "sleep_hours": sleep, "exercise_days": exercise,
                 "vacation_days": vacation, "decision_fatigue": fatigue,
                 "has_peer_group": peer, "has_coach": coach},
        "not_provided": not_provided,
        "stage": stage, "stage_label": STAGE_LABEL[stage],
        "findings": findings, "protective": protective, "next_actions": actions[:3],
        "basis": "A self-report screen, not a diagnosis. Sleep: SRS/AASM 2015. Exercise: WHO 2020. "
                 "All other thresholds and the stage rule are internal heuristics.",
    }


def render(r):
    L = [f"Verdict: {r['verdict']}", "", f"Screen result: {r['stage_label']}"]
    if r["not_provided"]:
        L.append("Not provided (left out of the screen): " + ", ".join(r["not_provided"]))
    if r["findings"]:
        L += ["", "## Findings"]
        for i, f in enumerate(r["findings"], 1):
            L += [f"{i}. [{f['level'].upper()}] {f['factor']}: {f['input']} (threshold: {f['threshold']})",
                  f"   Fix: {f['fix']}"]
    if r["protective"]:
        L += ["", "Protective: " + "; ".join(r["protective"])]
    if r["next_actions"]:
        L += ["", "## Next actions"] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", f"Basis: {r['basis']}", f"Verdict: {r['verdict']}"]
    return "\n".join(L)


class _OneLine(argparse.ArgumentParser):
    def error(self, message):
        print(f"BLOCKED: {message}", file=sys.stderr)
        sys.exit(2)


def main():
    p = _OneLine(description="Screen for founder burnout signals")
    p.add_argument("--input", help="JSON file with the check-in (flags override it)")
    p.add_argument("--hours-per-week", type=float, help="Average work hours per week")
    p.add_argument("--sleep-hours", type=float, help="Average sleep hours per night")
    p.add_argument("--exercise-days", type=int, help="Exercise days per week (0-7)")
    p.add_argument("--has-peer-group", action=argparse.BooleanOptionalAction, default=None)
    p.add_argument("--has-coach", action=argparse.BooleanOptionalAction, default=None,
                   help="Has a therapist, coach or similar")
    p.add_argument("--vacation-days", type=int, help="Days off in the last 6 months")
    p.add_argument("--decision-fatigue", type=int, help="Self-rating 1-10")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="Alias for --format json")
    a = p.parse_args()
    try:
        raw = {}
        if a.input:
            try:
                with open(a.input, encoding="utf-8") as f:
                    raw = json.load(f)
            except (OSError, ValueError) as e:
                raise BadInput(f"cannot read {a.input}: {e}")
            if not isinstance(raw, dict) or not raw:
                raise BadInput(f"{a.input} must be a non-empty JSON object")
        for k, v in (("hours_per_week", a.hours_per_week), ("sleep_hours", a.sleep_hours),
                     ("exercise_days", a.exercise_days), ("has_peer_group", a.has_peer_group),
                     ("has_coach", a.has_coach), ("vacation_days", a.vacation_days),
                     ("decision_fatigue", a.decision_fatigue)):
            if v is not None:
                raw[k] = v
        result = screen(raw)
    except BadInput as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)
    if a.json or a.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print(render(result))
    sys.exit(1 if result["findings"] else 0)


if __name__ == "__main__":
    main()
