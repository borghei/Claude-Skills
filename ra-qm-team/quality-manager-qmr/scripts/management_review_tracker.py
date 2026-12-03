#!/usr/bin/env python3
"""Management Review Tracker - readiness check for an ISO 13485 clause 5.6 management review.

Reads a JSON file with the review's inputs, action items and quality metrics and reports
what blocks the review: missing or incomplete inputs, overdue actions, metrics outside target.

Usage:
    management_review_tracker.py review.json
    management_review_tracker.py --data review.json --format json
    management_review_tracker.py review.json --as-of 2026-01-20 --status actions --overdue
    management_review_tracker.py --sample > review.json     # template, labelled DEMO DATA

Exit codes: 0 no findings, 1 findings to act on, 2 unusable input.
"""
import argparse
import json
import sys
from datetime import datetime, timedelta

# Internal checklist (heuristic): the inputs this tool expects, a simplified reading of
# ISO 13485:2016 clause 5.6.2. Not a substitute for the full clause list.
REQUIRED_INPUTS = [
    "Audit Results", "Customer Feedback", "Process Performance", "Product Conformity",
    "CAPA Status", "Previous Actions", "QMS Changes", "Recommendations",
]
INPUT_STATUSES = {"not collected", "in progress", "complete", "reviewed"}
ACTION_STATUSES = {"not started", "in progress", "on hold", "overdue", "complete", "verified"}
DONE = {"complete", "verified"}
PRIORITIES = {"high", "medium", "low"}

# Internal default targets (heuristic, from this skill's KPI table). Override per file with
# a top-level "targets" object, e.g. {"targets": {"first_pass_yield": 97}}.
# key: (label, target, direction, unit)
DEFAULT_TARGETS = {
    "complaint_rate": ("Complaint Rate", 0.1, "lower", "%"),
    "capa_overdue": ("CAPA Overdue", 0, "lower", "count"),
    "capa_effectiveness": ("CAPA Effectiveness", 85.0, "higher", "%"),
    "first_pass_yield": ("First Pass Yield", 95.0, "higher", "%"),
    "customer_satisfaction": ("Customer Satisfaction", 4.0, "higher", "of 5"),
    "training_compliance": ("Training Compliance", 95.0, "higher", "%"),
}
OTHER_METRICS = {"complaint_count", "capa_open", "audit_findings_open", "audit_findings_major"}
METRIC_FIX = {
    "complaint_rate": "Run complaint trending by category; open a CAPA for the top category.",
    "capa_overdue": "Close or re-baseline each overdue CAPA with a dated plan before the review.",
    "capa_effectiveness": "Re-check root-cause quality on CAPAs that failed effectiveness verification.",
    "first_pass_yield": "Pareto the top rejection causes and assign a process owner to each.",
    "customer_satisfaction": "Review low survey scores by theme and add the top theme to the action list.",
    "training_compliance": "List overdue trainees by department and schedule catch-up sessions.",
}


class InputError(Exception):
    pass


def parse_date(value, where):
    try:
        return datetime.strptime(str(value), "%Y-%m-%d")
    except ValueError:
        raise InputError(f"{where}: '{value}' is not a YYYY-MM-DD date")


def load(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {path}: {exc}")
    if not text.strip():
        raise InputError(f"{path} is empty")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(f"{path} is not valid JSON: {exc}")
    if not isinstance(data, dict):
        raise InputError("top level must be a JSON object")
    for key in ("review_date", "review_type", "period_start", "period_end"):
        if not data.get(key):
            raise InputError(f"missing required field '{key}'")
    for key in ("review_date", "period_start", "period_end"):
        parse_date(data[key], key)
    if not any(isinstance(data.get(k), (list, dict)) and data.get(k) for k in ("inputs", "actions", "metrics")):
        raise InputError("none of 'inputs', 'actions' or 'metrics' has content; nothing to assess")

    inputs = data.get("inputs", [])
    if not isinstance(inputs, list):
        raise InputError("'inputs' must be a list")
    for i, inp in enumerate(inputs):
        if not isinstance(inp, dict) or not inp.get("topic"):
            raise InputError(f"inputs[{i}]: needs a 'topic'")
        if str(inp.get("status", "")).lower() not in INPUT_STATUSES:
            raise InputError(f"inputs[{i}] ({inp['topic']}): status '{inp.get('status')}' not one of "
                             f"{sorted(INPUT_STATUSES)}")
    actions = data.get("actions", [])
    if not isinstance(actions, list):
        raise InputError("'actions' must be a list")
    for i, act in enumerate(actions):
        if not isinstance(act, dict) or not act.get("action_id"):
            raise InputError(f"actions[{i}]: needs an 'action_id'")
        w = f"actions[{i}] ({act['action_id']})"
        if str(act.get("status", "")).lower() not in ACTION_STATUSES:
            raise InputError(f"{w}: status '{act.get('status')}' not one of {sorted(ACTION_STATUSES)}")
        if str(act.get("priority", "medium")).lower() not in PRIORITIES:
            raise InputError(f"{w}: priority '{act.get('priority')}' not one of {sorted(PRIORITIES)}")
        if act.get("due_date"):
            parse_date(act["due_date"], f"{w} due_date")
    metrics = data.get("metrics", {})
    if not isinstance(metrics, dict):
        raise InputError("'metrics' must be an object")
    known = set(DEFAULT_TARGETS) | OTHER_METRICS
    for k, v in metrics.items():
        if k not in known:
            raise InputError(f"metrics.{k}: unknown metric (known: {sorted(known)})")
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise InputError(f"metrics.{k}: '{v}' is not a number")
    targets = data.get("targets", {})
    if not isinstance(targets, dict):
        raise InputError("'targets' must be an object")
    for k, v in targets.items():
        if k not in DEFAULT_TARGETS or isinstance(v, bool) or not isinstance(v, (int, float)):
            raise InputError(f"targets.{k}: must be one of {sorted(DEFAULT_TARGETS)} with a numeric value")
    return data


def assess(data, today):
    findings = []  # (weight, dict)

    def add(weight, area, quote, rule, fix):
        findings.append((weight, {"area": area, "found": quote, "rule": rule, "fix": fix}))

    # inputs
    by_topic = {str(i["topic"]).strip().lower(): i for i in data.get("inputs", [])}
    ready, incomplete, missing = 0, [], []
    for topic in REQUIRED_INPUTS:
        inp = by_topic.get(topic.lower())
        if inp is None:
            missing.append(topic)
            add(60, "inputs", f"no '{topic}' input in file",
                "clause 5.6.2 input expected (internal checklist)",
                f"Ask the owner to deliver '{topic}' for {data['period_start']} to {data['period_end']} "
                f"and add it to 'inputs' with status Complete.")
        elif str(inp["status"]).lower() in ("complete", "reviewed"):
            ready += 1
        else:
            incomplete.append(topic)
            who = inp.get("responsible") or "the owner"
            add(50, "inputs", f"'{topic}' status '{inp['status']}'",
                "input must be Complete before the review",
                f"Get {who} to finish '{topic}' and set status to Complete.")
    inputs_report = {"required": len(REQUIRED_INPUTS), "complete": ready,
                     "incomplete": incomplete, "missing": missing,
                     "provided": len(data.get("inputs", []))}

    # actions
    overdue, due_soon, done = [], [], 0
    for act in data.get("actions", []):
        st = str(act["status"]).lower()
        if st in DONE:
            done += 1
            continue
        if not act.get("due_date"):
            add(30, "actions", f"{act['action_id']} has no due_date", "every action needs an owner and due date",
                f"Set a due_date on {act['action_id']} ({act.get('description', '')[:50]}).")
            continue
        due = parse_date(act["due_date"], act["action_id"])
        item = {"action_id": act["action_id"], "description": str(act.get("description", ""))[:60],
                "owner": act.get("owner", ""), "due_date": act["due_date"],
                "priority": str(act.get("priority", "medium")).title()}
        if due < today:
            item["days_overdue"] = (today - due).days
            overdue.append(item)
            high = item["priority"] == "High"
            add(55 if high else 40, "actions",
                f"{act['action_id']} '{item['description']}' due {act['due_date']}, status '{act['status']}' "
                f"({item['days_overdue']} days late)",
                "open action past its due date",
                f"Ask {item['owner'] or 'the owner'} for a completion date or close it; "
                f"report it at the review as overdue.")
        elif due <= today + timedelta(days=14):
            item["days_until_due"] = (due - today).days
            due_soon.append(item)
    total = len(data.get("actions", []))
    actions_report = {"total": total, "complete": done, "overdue": overdue, "due_within_14_days": due_soon}

    # metrics
    metrics = data.get("metrics", {})
    targets = data.get("targets", {})
    rows, not_provided = [], []
    for key, (label, default, direction, unit) in DEFAULT_TARGETS.items():
        target = targets.get(key, default)
        src = "file" if key in targets else "internal default"
        if key not in metrics:
            not_provided.append(label)
            rows.append({"metric": label, "value": None, "target": target, "target_source": src, "status": "not provided"})
            add(35, "metrics", f"{label} missing from 'metrics'", "management review needs the value (not scored as zero)",
                f"Collect {label} for the period and add '{key}' to 'metrics'.")
            continue
        v = metrics[key]
        ok = v <= target if direction == "lower" else v >= target
        rows.append({"metric": label, "value": v, "target": target, "target_source": src,
                     "status": "pass" if ok else "fail"})
        if not ok:
            op = "<=" if direction == "lower" else ">="
            add(45, "metrics", f"{label} = {v} {unit}", f"target {op} {target} ({src})", METRIC_FIX[key])
    if metrics.get("audit_findings_major", 0) > 0:
        n = metrics["audit_findings_major"]
        add(70, "metrics", f"audit_findings_major = {n}", "any open major audit finding must be raised at the review",
            f"Put {n} major finding(s) on the agenda with owner, root cause and closure date.")
    metrics_report = {"rows": rows, "not_provided": not_provided}

    findings.sort(key=lambda w: -w[0])
    ordered = [f for _, f in findings]
    return {
        "review_date": data["review_date"], "review_type": data["review_type"],
        "period": f"{data['period_start']} to {data['period_end']}", "as_of": today.strftime("%Y-%m-%d"),
        "read": {"inputs": len(data.get("inputs", [])), "actions": total,
                 "metrics": len(metrics)},
        "inputs": inputs_report, "actions": actions_report, "metrics": metrics_report,
        "findings": ordered,
        "next_actions": [f["fix"] for f in ordered[:3]],
        "verdict": "PASS" if not ordered else f"FIX {len(ordered)} issue{'s' if len(ordered) != 1 else ''}",
    }


def render(rep, status=None, only_overdue=False):
    L = [f"Management review {rep['review_date']} ({rep['review_type']}), period {rep['period']}, "
         f"as of {rep['as_of']}",
         f"Read: {rep['read']['inputs']} inputs, {rep['read']['actions']} actions, {rep['read']['metrics']} metrics", ""]
    show = lambda s: status in (None, s)
    if show("inputs"):
        i = rep["inputs"]
        L.append(f"INPUTS: {i['complete']} of {i['required']} required inputs complete")
        if i["incomplete"]:
            L.append("  incomplete: " + ", ".join(i["incomplete"]))
        if i["missing"]:
            L.append("  missing: " + ", ".join(i["missing"]))
        L.append("")
    if show("actions"):
        a = rep["actions"]
        L.append(f"ACTIONS: {a['complete']} of {a['total']} complete, {len(a['overdue'])} overdue")
        for o in a["overdue"]:
            L.append(f"  OVERDUE {o['action_id']} {o['description']} ({o['owner']}) {o['days_overdue']}d late")
        if not only_overdue:
            for o in a["due_within_14_days"]:
                L.append(f"  due soon {o['action_id']} {o['description']} in {o['days_until_due']}d")
        L.append("")
    if status is None:
        L.append("METRICS (targets: file or internal default, see 'target_source')")
        for r in rep["metrics"]["rows"]:
            v = "not provided" if r["value"] is None else r["value"]
            L.append(f"  {r['metric']:<24} {str(v):<13} target {r['target']:<6} {r['status']}  [{r['target_source']}]")
        L.append("")
    if rep["findings"]:
        L.append("FINDINGS")
        for n, f in enumerate(rep["findings"], 1):
            L.append(f"  {n}. [{f['area']}] {f['found']}")
            L.append(f"     rule: {f['rule']}")
            L.append(f"     fix:  {f['fix']}")
        L.append("")
        L.append("NEXT ACTIONS")
        for n, a in enumerate(rep["next_actions"], 1):
            L.append(f"  {n}. {a}")
        L.append("")
    L.append(rep["verdict"])
    return "\n".join(L)


SAMPLE = {
    "review_date": "2026-01-20", "review_type": "Semi-annual",
    "period_start": "2025-07-01", "period_end": "2025-12-31",
    "inputs": [{"topic": t, "responsible": "Process owner", "status": "Complete", "data_period": "H2 2025"}
               for t in REQUIRED_INPUTS],
    "actions": [{"action_id": "MR-001", "description": "Example action", "owner": "QA Manager",
                 "due_date": "2026-03-31", "priority": "High", "status": "In Progress",
                 "source_review": "previous review"}],
    "metrics": {"complaint_rate": 0.08, "capa_overdue": 0, "capa_effectiveness": 88.0,
                "first_pass_yield": 96.5, "customer_satisfaction": 4.2, "training_compliance": 97.0,
                "audit_findings_major": 0},
    "targets": {},
}


def main(argv=None):
    p = argparse.ArgumentParser(description="Check readiness of an ISO 13485 management review from a JSON file.",
                                epilog="Exit codes: 0 clean, 1 findings, 2 unusable input.")
    p.add_argument("input", nargs="?", help="review data JSON file")
    p.add_argument("--data", "--input", dest="data", help="review data JSON file (same as positional)")
    p.add_argument("--format", choices=["text", "json"], default=None, help="output format (default text)")
    p.add_argument("--output", choices=["text", "json"], help="legacy alias of --format")
    p.add_argument("--json", action="store_true", help="legacy alias of --format json")
    p.add_argument("--as-of", help="evaluate dates as of YYYY-MM-DD (default: today)")
    p.add_argument("--status", choices=["inputs", "actions"], help="text view: only inputs or only actions")
    p.add_argument("--overdue", action="store_true", help="with --status actions: hide due-soon items")
    p.add_argument("--sample", action="store_true", help="print a JSON template labelled DEMO DATA and exit")
    a = p.parse_args(argv)
    fmt = "json" if a.json else (a.format or a.output or "text")

    if a.sample:
        print(json.dumps(dict(SAMPLE, _note="DEMO DATA: replace every value with your own"), indent=2))
        return 0
    path = a.data or a.input
    try:
        if not path:
            raise InputError("no input file given (pass a review JSON file, or --sample for a template)")
        data = load(path)
        today = parse_date(a.as_of, "--as-of") if a.as_of else datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        rep = assess(data, today)
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(rep, indent=2) if fmt == "json" else render(rep, a.status, a.overdue))
    return 0 if not rep["findings"] else 1


if __name__ == "__main__":
    sys.exit(main())
