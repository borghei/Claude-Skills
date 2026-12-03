#!/usr/bin/env python3
"""
Board Meeting Simulator - validate a board meeting against the 6-phase protocol.

Two modes:
  roster check   --type T --roles CEO CFO ...   checks only who is in the room
  full check     --input meeting.json           roster, phase sequencing and
                                                contribution format (strict format
                                                from SKILL.md, Phase 2)
Nothing is assumed: phases or contributions that are not in the input are
reported as "not provided", never scored as done. Role rosters per topic and the
6-attendee cap are the protocol's own rules (see SKILL.md), not external data.

Exit codes: 0 protocol satisfied, 1 findings, 2 unusable input.
"""

import argparse
import json
import sys

ROLES = ["CEO", "CFO", "CMO", "CPO", "CRO", "COO", "CHRO", "CTO", "CISO"]

TOPIC_ROUTING = {
    "market_expansion": {"required": ["CEO", "CMO", "CFO", "CRO", "COO"], "optional": ["CTO"]},
    "product_direction": {"required": ["CEO", "CPO", "CTO", "CMO"], "optional": ["CFO"]},
    "hiring_org": {"required": ["CEO", "CHRO", "CFO", "COO"], "optional": ["CTO", "CMO"]},
    "pricing": {"required": ["CMO", "CFO", "CRO", "CPO"], "optional": []},
    "technology": {"required": ["CTO", "CPO", "CFO", "CISO"], "optional": []},
    "fundraising": {"required": ["CEO", "CFO", "CRO"], "optional": []},
    "security_incident": {"required": ["CEO", "CTO", "CISO", "COO"], "optional": []},
    "m_and_a": {"required": ["CEO", "CFO", "CTO", "CHRO", "COO"], "optional": []},
    "strategy": {"required": ["CEO", "CFO", "CMO", "CPO", "CRO"], "optional": ["COO"]},
    "cost_reduction": {"required": ["CEO", "CFO", "COO", "CHRO"], "optional": []},
}

PHASES = [
    {"phase": 1, "name": "Context Gathering", "required_outputs": ["agenda", "activated_roles", "context_loaded"]},
    {"phase": 2, "name": "Independent Contributions", "required_outputs": ["isolated_contributions"]},
    {"phase": 3, "name": "Critic Analysis", "required_outputs": ["consensus_assessment", "unvalidated_assumptions", "missing_perspectives", "uncomfortable_truth"]},
    {"phase": 4, "name": "Synthesis", "required_outputs": ["decision_required", "perspectives_summary", "agreements", "disagreements", "recommended_decision", "action_items"]},
    {"phase": 5, "name": "Founder Review", "required_outputs": ["founder_decision"]},
    {"phase": 6, "name": "Decision Extraction", "required_outputs": ["decisions_logged", "action_items_assigned"]},
]
MAX_ATTENDEES = 6
STATUSES = ("not_started", "in_progress", "complete")
CONF = ("high", "medium", "low")


class InputError(Exception):
    pass


def meeting_type(score):
    # same bands as complexity_scorer.py
    return "Full Board" if score >= 9 else "Multi-Advisor" if score >= 7 else "Dual Advisor" if score >= 4 else "Single Advisor"


def simulate_meeting(data):
    if not isinstance(data, dict):
        raise InputError("input must be a JSON object")
    topic = str(data.get("topic") or "").strip()
    if not topic:
        raise InputError("missing 'topic'")
    ttype = data.get("topic_type")
    if ttype not in TOPIC_ROUTING:
        raise InputError("'topic_type' must be one of: %s (got %r)" % (", ".join(TOPIC_ROUTING), ttype))
    roles = data.get("activated_roles")
    if not isinstance(roles, list) or not roles:
        raise InputError("'activated_roles' must be a non-empty list")
    bad = [x for x in roles if x not in ROLES]
    if bad:
        raise InputError("unknown role(s) %s (valid: %s)" % (", ".join(map(str, bad)), ", ".join(ROLES)))
    cx = data.get("complexity_score")
    if cx is not None and (isinstance(cx, bool) or not isinstance(cx, int) or not 0 <= cx <= 10):
        raise InputError("'complexity_score' must be an integer 0-10 when given")
    phases = data.get("phase_status")
    contribs = data.get("contributions")
    if phases is not None and not isinstance(phases, dict):
        raise InputError("'phase_status' must be an object keyed by phase number")
    if contribs is not None and not isinstance(contribs, dict):
        raise InputError("'contributions' must be an object keyed by role")

    routing = TOPIC_ROUTING[ttype]
    missing = [x for x in routing["required"] if x not in roles]
    extra = [x for x in roles if x not in routing["required"] and x not in routing["optional"]]
    findings = []

    def add(inp, rule, fix):
        findings.append({"input": inp, "rule": rule, "fix": fix})

    if missing:
        add("roster: %s" % ", ".join(roles), "%s needs %s (Role Activation Matrix)" % (ttype, ", ".join(routing["required"])),
            "Add %s to activated_roles." % ", ".join(missing))
    if len(roles) > MAX_ATTENDEES:
        keep = [x for x in roles if x in routing["required"]] + [x for x in roles if x in routing["optional"]]
        add("%d attendees" % len(roles), "maximum %d attendees per meeting (protocol rule)" % MAX_ATTENDEES,
            "Drop %s." % ", ".join(extra) if extra else "Drop optional roles until %d remain." % MAX_ATTENDEES)
    elif extra:
        add("roles outside the matrix for %s: %s" % (ttype, ", ".join(extra)), "role not in required/optional list for this topic",
            "Remove %s unless their team is directly affected." % ", ".join(extra))

    res = {"topic": topic, "topic_type": ttype, "complexity_score": cx,
           "meeting_type": meeting_type(cx) if cx is not None else "not provided",
           "roster": {"activated": roles, "required": routing["required"], "optional": routing["optional"],
                      "missing_required": missing, "extra": extra, "count": len(roles), "max": MAX_ATTENDEES},
           "phases": "not provided", "contributions": "not provided",
           "read": {"roles": len(roles), "phases": 0, "contributions": 0}}

    if phases is not None:
        out, prev_done = [], True
        for pc in PHASES:
            pd = phases.get(str(pc["phase"]), {})
            if not isinstance(pd, dict):
                raise InputError("phase_status[%d] must be an object" % pc["phase"])
            st = pd.get("status", "not_started")
            if st not in STATUSES:
                raise InputError("phase %d status %r must be one of %s" % (pc["phase"], st, ", ".join(STATUSES)))
            have = [o for o in pc["required_outputs"] if pd.get(o)]
            lack = [o for o in pc["required_outputs"] if not pd.get(o)]
            out.append({"phase": pc["phase"], "name": pc["name"], "status": st, "outputs_present": have, "outputs_missing": lack})
            if st == "complete" and lack:
                add("phase %d %s marked complete" % (pc["phase"], pc["name"]), "complete phase must have all required outputs",
                    "Produce %s or set status to in_progress." % ", ".join(lack))
            if st != "not_started" and not prev_done:
                add("phase %d %s is %s while an earlier phase is not complete" % (pc["phase"], pc["name"], st),
                    "phases run in order 1-6 (protocol rule)", "Finish phase %d first." % (pc["phase"] - 1))
            prev_done = st == "complete" and not lack
        res["phases"] = out
        res["read"]["phases"] = len(phases)
        done = sum(1 for p in out if p["status"] == "complete" and not p["outputs_missing"])
        res["phases_complete"] = "%d/6" % done

    if contribs is not None:
        cq = {}
        for role in roles:
            c = contribs.get(role)
            if not isinstance(c, dict):
                add("role %s" % role, "no Phase 2 contribution provided", "Collect %s's contribution in the strict format." % role)
                cq[role] = {"provided": False}
                continue
            res["read"]["contributions"] += 1
            kp = c.get("key_points") or []
            probs = []
            if not kp:
                probs.append(("no key_points", "Add 1-5 key points, each with confidence and source."))
            elif len(kp) > 5:
                probs.append(("%d key points" % len(kp), "Cut to the 5 strongest (hard cap)."))
            if not c.get("recommendation"):
                probs.append(("no recommendation", "State one clear position, even at Low confidence."))
            conf = str(c.get("confidence") or "")
            if not conf:
                probs.append(("no confidence", "Add Confidence: High, Medium or Low."))
            elif conf.lower() not in CONF:
                probs.append(("confidence %r" % conf, "Use High, Medium or Low."))
            if not c.get("key_assumption"):
                probs.append(("no key_assumption", "Name the one assumption the recommendation depends on."))
            if not c.get("what_would_change_mind"):
                probs.append(("no what_would_change_mind", "State a specific data point that would reverse the position."))
            cq[role] = {"provided": True, "key_points": len(kp), "problems": [p[0] for p in probs]}
            for what, fix in probs:
                add("%s contribution: %s" % (role, what), "strict contribution format (SKILL.md Phase 2)", fix)
        for role in contribs:
            if role not in roles:
                add("contribution from %s" % role, "contributor not in activated_roles", "Activate %s or drop the contribution." % role)
        res["contributions"] = cq
    if data.get("cross_pollination_detected"):
        add("cross_pollination_detected: true", "Phase 2 contributions must be isolated (critical)", "Discard and re-run Phase 2 with each role blind to the others.")

    res["findings"] = findings
    n = len(findings)
    res["verdict"] = "PASS" if n == 0 else "FIX %d issue%s" % (n, "" if n == 1 else "s")
    res["exit"] = 0 if n == 0 else 1
    na = []
    if missing:
        na.append("Activate missing roles: %s." % ", ".join(missing))
    if contribs is not None and any(f["rule"].startswith("strict") or f["rule"].startswith("no Phase 2") for f in findings):
        na.append("Fix contributions before Phase 3.")
    if phases is not None and res["phases_complete"] != "6/6":
        na.append("Complete the next open phase.")
    res["next_actions"] = na[:3]
    return res


def format_text(r):
    ro = r["roster"]
    lines = ["BOARD MEETING PROTOCOL CHECK: %s" % r["topic"],
             "Type: %s | Complexity: %s | Meeting: %s" % (r["topic_type"], r["complexity_score"] if r["complexity_score"] is not None else "not provided", r["meeting_type"]),
             "Read: %d roles, %d phases, %d contributions" % (r["read"]["roles"], r["read"]["phases"], r["read"]["contributions"]),
             "Roster (%d/%d): %s" % (ro["count"], ro["max"], ", ".join(ro["activated"])),
             "Required: %s%s" % (", ".join(ro["required"]), "  MISSING: " + ", ".join(ro["missing_required"]) if ro["missing_required"] else "")]
    if isinstance(r["phases"], list):
        lines.append("Phases:")
        for p in r["phases"]:
            lines.append("  [%s] %d %s%s" % ({"complete": "x", "in_progress": "~"}.get(p["status"], " "), p["phase"], p["name"],
                                              " (missing: %s)" % ", ".join(p["outputs_missing"]) if p["outputs_missing"] and p["status"] != "not_started" else ""))
    else:
        lines.append("Phases: not provided (use --input to check sequencing)")
    if r["contributions"] == "not provided":
        lines.append("Contributions: not provided")
    if r["findings"]:
        lines += ["", "FINDINGS:"]
        for f in r["findings"]:
            lines.append("  - %s\n    rule: %s\n    fix: %s" % (f["input"], f["rule"], f["fix"]))
    if r["next_actions"]:
        lines += ["", "NEXT:"] + ["  %d. %s" % (i + 1, a) for i, a in enumerate(r["next_actions"])]
    lines.append(r["verdict"])
    return "\n".join(lines)


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        print("error: %s" % message, file=sys.stderr)
        sys.exit(2)


def main():
    p = _Parser(description="Validate a board meeting against the 6-phase protocol.")
    p.add_argument("--input", "-i", help="JSON file: topic, topic_type, activated_roles, [complexity_score, phase_status, contributions]")
    p.add_argument("--topic", help="Meeting topic (roster mode)")
    p.add_argument("--type", choices=list(TOPIC_ROUTING), help="Topic type (roster mode)")
    p.add_argument("--complexity", type=int, help="Complexity score 0-10 (from complexity_scorer.py)")
    p.add_argument("--roles", nargs="*", help="Activated roles (roster mode)")
    p.add_argument("--list-topics", action="store_true", help="List topic types and their roles, then exit")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="Alias for --format json")
    a = p.parse_args()
    if a.list_topics:
        for t, rt in TOPIC_ROUTING.items():
            print("%s: %s (optional: %s)" % (t, ", ".join(rt["required"]), ", ".join(rt["optional"]) or "none"))
        return
    try:
        if a.input:
            try:
                with open(a.input, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError) as e:
                raise InputError("cannot read %s: %s" % (a.input, e))
        else:
            if not (a.type and a.roles):
                raise InputError("give --input FILE, or --type and --roles for a roster check")
            data = {"topic": a.topic or a.type, "topic_type": a.type, "activated_roles": a.roles}
            if a.complexity is not None:
                data["complexity_score"] = a.complexity
        r = simulate_meeting(data)
    except InputError as e:
        print("error: %s" % e, file=sys.stderr)
        sys.exit(2)
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else format_text(r))
    sys.exit(r["exit"])


if __name__ == "__main__":
    main()
