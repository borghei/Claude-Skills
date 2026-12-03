#!/usr/bin/env python3
"""
Board Decision Tracker - audit a decision log.

Reads a JSON decision log ({"decisions": [...]}) and reports overdue reviews,
overdue action items, duplicate active topics, topics discussed 3+ times,
missing owners/review dates and unparseable dates. Dates are YYYY-MM-DD.
The 3-discussion escalation threshold is an internal heuristic of this skill.

Exit codes: 0 log is clean, 1 findings, 2 unusable input.
"""

import argparse
import json
import sys
from datetime import datetime

DATE = "%Y-%m-%d"


class InputError(Exception):
    pass


def _date(s):
    try:
        return datetime.strptime(s, DATE)
    except (ValueError, TypeError):
        return None


def track_decisions(data, today):
    if not isinstance(data, dict) or not isinstance(data.get("decisions"), list):
        raise InputError("expected a JSON object with a 'decisions' list")
    decisions = data["decisions"]
    if not decisions:
        raise InputError("'decisions' is empty - nothing to audit")
    if any(not isinstance(d, dict) for d in decisions):
        raise InputError("every entry in 'decisions' must be an object")
    for idx, d in enumerate(decisions):
        label = d.get("id") if isinstance(d.get("id"), str) and d.get("id") else "#%d" % (idx + 1)
        for k in ("id", "topic", "status", "owner", "decision_date", "review_date", "superseded_by"):
            if d.get(k) is not None and not isinstance(d[k], str):
                raise InputError("decision %s: '%s' must be a string, got %s" % (label, k, type(d[k]).__name__))
        ai = d.get("action_items")
        if ai is not None and (not isinstance(ai, list) or any(not isinstance(x, dict) for x in ai)):
            raise InputError("decision %s: 'action_items' must be a list of objects" % label)
        for x in ai or []:
            for k in ("action", "owner", "due_date", "status"):
                if x.get(k) is not None and not isinstance(x[k], str):
                    raise InputError("decision %s: action item '%s' must be a string, got %s" % (label, k, type(x[k]).__name__))

    r = {"as_of": today.strftime(DATE), "read": {"decisions": len(decisions), "action_items": 0},
         "summary": {"active": 0, "completed": 0, "superseded": 0, "do_not_resurface": 0,
                     "overdue_review": 0, "overdue_action": 0},
         "decisions": [], "overdue_reviews": [], "overdue_actions": [], "conflicts": [],
         "recurring_topics": {}, "data_issues": [], "owner_workload": {}, "findings": []}
    topics = {}
    for idx, d in enumerate(decisions):
        did = d.get("id") or "#%d" % (idx + 1)
        topic = (d.get("topic") or "").strip()
        status = d.get("status", "active")
        owner = (d.get("owner") or "").strip()
        items = d.get("action_items") or []
        if not topic:
            r["data_issues"].append({"decision": did, "issue": "no topic", "fix": "add a 'topic' string"})
        if not owner:
            r["data_issues"].append({"decision": did, "issue": "no owner", "fix": "set 'owner' to one named role"})
        review = None
        if status == "active":
            rs = d.get("review_date", "")
            review = _date(rs)
            if not rs:
                r["data_issues"].append({"decision": did, "issue": "active decision has no review_date", "fix": "add review_date as YYYY-MM-DD"})
            elif review is None:
                r["data_issues"].append({"decision": did, "issue": "review_date %r is not YYYY-MM-DD" % rs, "fix": "rewrite as YYYY-MM-DD"})
        overdue = []
        for ai in items:
            r["read"]["action_items"] += 1
            ds = ai.get("due_date", "")
            due = _date(ds)
            if due is None:
                r["data_issues"].append({"decision": did, "issue": "action %r has due_date %r (not YYYY-MM-DD)" % (ai.get("action", ""), ds), "fix": "rewrite as YYYY-MM-DD"})
            elif today > due and ai.get("status") != "complete":
                overdue.append(ai)
        rev_over = bool(review and today > review)
        if topic:
            topics.setdefault(topic.lower(), []).append(did)
        wl = r["owner_workload"].setdefault(owner or "(no owner)", {"active": 0, "overdue": 0})
        if status == "active":
            wl["active"] += 1
        wl["overdue"] += len(overdue) + (1 if rev_over else 0)
        rec = {"id": did, "topic": topic, "status": status, "owner": owner, "review_date": d.get("review_date", ""),
               "review_overdue": rev_over, "days_past_review": (today - review).days if rev_over else 0,
               "actions_total": len(items), "actions_overdue": len(overdue)}
        r["decisions"].append(rec)
        s = r["summary"]
        if d.get("do_not_resurface"):
            s["do_not_resurface"] += 1
        elif d.get("superseded_by"):
            s["superseded"] += 1
        elif status == "completed":
            s["completed"] += 1
        else:
            s["active"] += 1
        if rev_over:
            s["overdue_review"] += 1
            r["overdue_reviews"].append(rec)
            r["findings"].append({"input": "%s '%s': review_date %s" % (did, topic, d.get("review_date")),
                                  "rule": "active decision past its review date (%d days)" % rec["days_past_review"],
                                  "fix": "Hold the review with %s, then set a new review_date or status: completed." % (owner or "the owner")})
        for ai in overdue:
            s["overdue_action"] += 1
            r["overdue_actions"].append({"decision_id": did, **ai})
            r["findings"].append({"input": "%s: '%s' (%s) due %s" % (did, ai.get("action", ""), ai.get("owner", "no owner"), ai.get("due_date")),
                                  "rule": "action item past due and not complete",
                                  "fix": "Ask %s for status; mark it complete or move due_date with a reason." % ai.get("owner", "the owner")})

    for t, ids in topics.items():
        if len(ids) >= 3:
            r["recurring_topics"][t] = {"count": len(ids), "decisions": ids}
            r["findings"].append({"input": "topic '%s' in %s" % (t, ", ".join(ids)),
                                  "rule": "same topic logged 3+ times (internal heuristic)",
                                  "fix": "Put it on the next board agenda to decide or formally defer with a date."})
    active = [d for d in decisions if d.get("status", "active") == "active" and not d.get("do_not_resurface") and not d.get("superseded_by") and (d.get("topic") or "").strip()]
    for i, a in enumerate(active):
        for b in active[i + 1:]:
            if a["topic"].strip().lower() == b["topic"].strip().lower():
                c = {"decision_1": a.get("id", ""), "decision_2": b.get("id", ""), "topic": a["topic"]}
                r["conflicts"].append(c)
                r["findings"].append({"input": "%s and %s both active on '%s'" % (c["decision_1"], c["decision_2"], a["topic"]),
                                      "rule": "two active decisions on one topic (exact match)",
                                      "fix": "Set superseded_by on the older one (%s) or merge them." % (a.get("decision_date", "") <= b.get("decision_date", "") and c["decision_1"] or c["decision_2"])})
    for di in r["data_issues"]:
        r["findings"].append({"input": "%s: %s" % (di["decision"], di["issue"]), "rule": "log completeness", "fix": di["fix"]})
    n = len(r["findings"])
    r["verdict"] = "PASS" if n == 0 else "FIX %d issue%s" % (n, "" if n == 1 else "s")
    r["exit"] = 0 if n == 0 else 1
    r["next_actions"] = []
    if r["overdue_reviews"]:
        r["next_actions"].append("Review the %d overdue decision(s), oldest first." % len(r["overdue_reviews"]))
    if r["overdue_actions"]:
        r["next_actions"].append("Chase %d overdue action item(s) with their owners." % len(r["overdue_actions"]))
    if r["conflicts"] or r["recurring_topics"] or r["data_issues"]:
        r["next_actions"].append("Resolve duplicate/recurring topics and fix log gaps before the next meeting.")
    r["next_actions"] = r["next_actions"][:3]
    return r


def format_text(r):
    s = r["summary"]
    lines = ["BOARD DECISION TRACKER (as of %s)" % r["as_of"],
             "Read: %d decisions, %d action items" % (r["read"]["decisions"], r["read"]["action_items"]),
             "Active %d | Completed %d | Superseded %d | DNR %d | Overdue reviews %d | Overdue actions %d" % (
                 s["active"], s["completed"], s["superseded"], s["do_not_resurface"], s["overdue_review"], s["overdue_action"])]
    if r["findings"]:
        lines += ["", "FINDINGS:"]
        for f in r["findings"]:
            lines.append("  - %s\n    rule: %s\n    fix: %s" % (f["input"], f["rule"], f["fix"]))
    lines += ["", "OWNER WORKLOAD:"]
    for o, w in sorted(r["owner_workload"].items(), key=lambda x: -x[1]["overdue"]):
        lines.append("  %s: %d active, %d overdue" % (o, w["active"], w["overdue"]))
    if r["next_actions"]:
        lines += ["", "NEXT:"] + ["  %d. %s" % (i + 1, a) for i, a in enumerate(r["next_actions"])]
    lines.append(r["verdict"])
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(description="Audit a board decision log (JSON).")
    p.add_argument("--input", "-i", required=True, help="JSON file: {\"decisions\": [...]}")
    p.add_argument("--today", help="Override today's date, YYYY-MM-DD (for reproducible audits)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="Alias for --format json")
    a = p.parse_args()
    try:
        today = datetime.now()
        if a.today:
            today = _date(a.today)
            if today is None:
                raise InputError("--today must be YYYY-MM-DD")
        try:
            with open(a.input, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as e:
            raise InputError("cannot read %s: %s" % (a.input, e))
        r = track_decisions(data, today)
    except InputError as e:
        print("error: %s" % e, file=sys.stderr)
        sys.exit(2)
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else format_text(r))
    sys.exit(r["exit"])


if __name__ == "__main__":
    main()
