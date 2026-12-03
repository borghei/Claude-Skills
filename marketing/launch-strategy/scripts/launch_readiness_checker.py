#!/usr/bin/env python3
"""Launch Readiness Checker - go/no-go gate for a launch checklist you filled in.

Reads a JSON file of yes/no answers per category and item. Items you did not
answer are reported as "not answered" and block a GO: an unknown is not a yes.
Weights and thresholds are internal heuristics, not industry benchmarks.

Usage:
    python3 launch_readiness_checker.py checklist.json [--tier 1|2|3] [--format text|json]
    cat checklist.json | python3 launch_readiness_checker.py - --tier 2

Exit codes: 0 GO or CONDITIONAL GO, 1 NO-GO, 2 unusable input.
"""

import argparse
import json
import sys

# category -> (weight, [(item, how to close it)])
TIER_1 = {
    "positioning": (3, [
        ("One-sentence value prop defined", "Write it with the template 'For [audience] who [pain], [product] is the [category] that [benefit]' and paste it at the top of the launch brief."),
        ("Primary audience segment identified", "Name one segment and one buyer title; list the channels where they already read."),
        ("Key differentiator documented", "Complete 'Unlike [alternative], we [differentiator]' with one provable claim."),
        ("Competitive positioning clear", "Write a three-row table: competitor, what they claim, what you say instead."),
    ]),
    "assets": (3, [
        ("Landing page live or ready to flip", "Build the page behind an unlisted URL and name the person who flips it at T-0."),
        ("Blog post drafted and reviewed", "Draft the announcement post and get one reviewer sign-off in writing."),
        ("Product screenshots or demo video ready", "Capture 3 screenshots of the core flow and a demo under 60 seconds."),
        ("Email announcement drafted", "Draft subject line plus body; load it in the email tool as a scheduled send."),
        ("Social media posts created per platform", "Write one post per platform you will use, with the launch URL and UTM."),
        ("Press release or media pitch prepared", "Write a 150-word pitch and a target list of 10 named reporters (Tier 1 only)."),
        ("Internal FAQ created", "List the 10 questions the team will be asked and one-line answers."),
        ("Customer FAQ created", "Publish the 5 questions customers ask first, with answers, on the help centre."),
    ]),
    "channels": (2, [
        ("Email sequences loaded and tested", "Send a test to three inboxes and click every link."),
        ("Social posts scheduled", "Schedule posts for T-0, staggered 30 minutes apart."),
        ("Product Hunt listing prepared", "Create the draft listing with tagline, gallery and first comment; or mark this item true only if you decided against PH."),
        ("Community posts drafted (HN, Reddit)", "Draft one post per community in that community's own style; check each one's self-promotion rules."),
        ("Paid amplification budget allocated", "Set a budget figure and a stop-loss in the ad account, or record that none is planned."),
        ("Partner co-marketing confirmed", "Get a written yes with a send date from each partner, or drop them from the plan."),
    ]),
    "team": (2, [
        ("Team briefed on launch plan", "Hold a 30-minute briefing and circulate the timeline."),
        ("Support team briefed on new feature", "Give support the FAQ and a demo at least one week before launch."),
        ("Talking points distributed", "Send three talking points and the one-sentence value prop to everyone who may be asked."),
        ("Launch day schedule shared", "Share the T-2h / T-0 / T+2h / T+6h checklist with named owners."),
        ("Escalation contacts identified", "List one engineering and one comms contact with phone numbers."),
    ]),
    "tracking": (2, [
        ("Analytics tracking configured", "Install the analytics tag on the landing page and confirm one test pageview arrives."),
        ("UTM parameters created", "Create a UTM per channel in one sheet and use only those links in posts."),
        ("Conversion events defined", "Define signup and activation events and fire each once in staging."),
        ("Launch metrics dashboard ready", "Build a dashboard with visitors, signups and conversion rate by source."),
    ]),
    "operations": (1, [
        ("Rollback plan documented", "Write the exact steps and the person who can switch the feature off."),
        ("War room channel created", "Create the chat channel and invite the owners listed in the schedule."),
        ("Post-launch follow-up plan ready", "Schedule the day-2, week-1 and week-2 content in the calendar."),
    ]),
}

TIER_2 = {
    "positioning": (3, [
        ("Value prop defined", "Write one sentence: who it is for, what pain it removes, why it is better."),
        ("Target audience identified", "Name the segment and the in-app or email list that reaches it."),
    ]),
    "assets": (3, [
        ("Landing page or feature page ready", "Draft the feature page or the update to the existing page and link it from the app."),
        ("Blog post drafted", "Draft a short announcement post with one screenshot."),
        ("Email announcement drafted", "Draft subject and body; schedule it to the affected segment."),
        ("Social media posts created", "Write one announcement post with the URL and a UTM."),
    ]),
    "channels": (2, [
        ("Email loaded and tested", "Send a test and click every link."),
        ("Social posts scheduled", "Schedule the post for launch time."),
        ("In-app notification configured", "Configure the in-app message for the target segment and preview it."),
    ]),
    "team": (1, [
        ("Team briefed", "Send the launch note with date and talking points."),
        ("Support team aware", "Send support the FAQ and the feature name as shown in the UI."),
    ]),
    "tracking": (2, [
        ("Analytics tracking configured", "Fire the feature-adoption event once in staging."),
        ("UTM parameters created", "Tag every launch link with a UTM."),
    ]),
}

TIER_3 = {
    "assets": (2, [
        ("Changelog entry or short post written", "Write 2-3 sentences on what changed and who benefits."),
        ("Update visible in the product or help docs", "Update the affected help article or tooltip."),
    ]),
    "channels": (1, [
        ("Owned channel send scheduled", "Schedule the changelog or segment email."),
    ]),
    "team": (1, [
        ("Support team aware", "Send support a two-line note about the change."),
    ]),
}

TEMPLATES = {1: TIER_1, 2: TIER_2, 3: TIER_3}
TRUE_WORDS = {"y", "yes", "true", "1", "done"}
FALSE_WORDS = {"n", "no", "false", "0"}


class Unusable(Exception):
    pass


def to_bool(value):
    """Return True/False, or None when the value is not a yes/no answer."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        v = value.strip().lower()
        if v in TRUE_WORDS:
            return True
        if v in FALSE_WORDS:
            return False
    return None


def assess_readiness(data, tier=1):
    template = TEMPLATES[tier]
    if not isinstance(data, dict):
        raise Unusable("checklist must be a JSON object of category -> {item: true/false}")

    known_items = {c: {i.lower(): i for i, _ in items} for c, (_, items) in template.items()}
    unknown = []
    for cat, val in data.items():
        if cat in ("tier", "launch", "name"):
            continue
        if cat not in template:
            unknown.append(cat)
        elif isinstance(val, dict):
            for item in val:
                if item.strip().lower() not in known_items[cat]:
                    unknown.append(f"{cat}/{item}")
        else:
            unknown.append(cat)

    categories = {}
    risks = []
    answered_total = 0
    weighted = weight_total = 0.0
    for cat, (weight, items) in template.items():
        given = data.get(cat) if isinstance(data.get(cat), dict) else {}
        norm = {k.strip().lower(): v for k, v in given.items()}
        done, not_done, unanswered = 0, [], []
        for item, fix in items:
            raw = norm.get(item.lower())
            b = to_bool(raw) if item.lower() in norm else None
            if b is True:
                done += 1
                answered_total += 1
            elif b is False:
                not_done.append((item, fix, raw))
                answered_total += 1
            else:
                unanswered.append((item, fix, raw))
        rate = done / len(items)
        status = "ready" if rate >= 0.8 else ("at_risk" if rate >= 0.5 else "not_ready")
        categories[cat] = {
            "weight": weight, "total_items": len(items), "completed": done,
            "completion_pct": round(rate * 100, 1), "status": status,
            "not_done": [i for i, _, _ in not_done], "not_answered": [i for i, _, _ in unanswered],
        }
        weighted += rate * weight
        weight_total += weight
        sev = "high" if weight >= 3 else ("medium" if weight >= 2 else "low")
        for item, fix, raw in not_done:
            risks.append({"category": cat, "item": item, "severity": sev, "input": f"{item}: {raw!r}", "state": "not done", "fix": fix})
        for item, fix, raw in unanswered:
            shown = f"{item}: {raw!r} (not a yes/no)" if raw is not None else f"{item}: (missing)"
            risks.append({"category": cat, "item": item, "severity": sev, "input": shown, "state": "not answered", "fix": fix})

    if answered_total == 0:
        raise Unusable(f"no Tier {tier} checklist item found in the input; expected categories: {', '.join(template)}")

    score = weighted / weight_total * 100
    blocking = [c for c, r in categories.items() if r["status"] == "not_ready" and r["weight"] >= 2]
    if score >= 80 and not blocking:
        decision = "GO"
    elif score >= 60 and not blocking:
        decision = "CONDITIONAL GO"
    else:
        decision = "NO-GO"
    order = {"high": 0, "medium": 1, "low": 2}
    risks.sort(key=lambda r: order[r["severity"]])
    total = sum(r["total_items"] for r in categories.values())
    return {
        "tier": tier, "decision": decision, "score_pct": round(score, 1),
        "score_basis": "weighted share of completed items; internal heuristic (GO >= 80, CONDITIONAL >= 60, no weight>=2 category below 50%)",
        "read": {"items_answered": answered_total, "items_expected": total,
                 "unrecognised_keys": unknown},
        "categories": categories, "blocking_categories": blocking, "risks": risks,
        "next_actions": [f"[{r['category']}] {r['item']}: {r['fix']}" for r in risks[:3]],
    }


def format_report(a):
    r = a["read"]
    head = f"{a['decision']}: {a['score_pct']:.0f}% weighted, {r['items_answered']}/{r['items_expected']} items answered"
    if a["blocking_categories"]:
        head += f"; blocked by {', '.join(a['blocking_categories'])}"
    lines = [head, f"Tier {a['tier']} readiness. Basis: {a['score_basis']}.", ""]
    for cat, d in a["categories"].items():
        mark = {"ready": "OK ", "at_risk": "!! ", "not_ready": "XX "}[d["status"]]
        lines.append(f"  {mark}{cat:<12} {d['completed']}/{d['total_items']} done ({d['completion_pct']:.0f}%, weight {d['weight']})")
    if r["unrecognised_keys"]:
        lines += ["", "Ignored (not in the Tier %d checklist): %s" % (a["tier"], ", ".join(r["unrecognised_keys"]))]
    if a["risks"]:
        lines += ["", "Gaps"]
        for k in a["risks"]:
            lines.append(f"  [{k['severity']}] {k['category']}: {k['input']} -> {k['state']}")
            lines.append(f"      Fix: {k['fix']}")
        lines += ["", "Next actions"]
        lines += [f"  {n}. {x}" for n, x in enumerate(a["next_actions"], 1)]
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(description="Go/no-go readiness check from a filled-in launch checklist")
    p.add_argument("input", nargs="?", help="JSON checklist file, or - for stdin")
    p.add_argument("--tier", type=int, choices=[1, 2, 3], help="Launch tier (default: 'tier' in the file, else 1)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", dest="json_output", help="Alias for --format json")
    args = p.parse_args()
    if not args.input:
        print("error: give a checklist file (or - for stdin)", file=sys.stderr)
        return 2
    try:
        text = sys.stdin.read() if args.input == "-" else open(args.input, encoding="utf-8").read()
        data = json.loads(text)
        tier = args.tier or (data.get("tier") if isinstance(data, dict) else None) or 1
        if tier not in TEMPLATES:
            raise Unusable(f"tier must be 1, 2 or 3 (got {tier!r}); Tier 4 changelog entries need no gate")
        analysis = assess_readiness(data, tier)
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read {args.input}: {e.__class__.__name__}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as e:
        print(f"error: {args.input} is not valid JSON ({e.msg} at line {e.lineno})", file=sys.stderr)
        return 2
    except Unusable as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(analysis, indent=2) if (args.format == "json" or args.json_output) else format_report(analysis))
    return 0 if analysis["decision"] in ("GO", "CONDITIONAL GO") else 1


if __name__ == "__main__":
    sys.exit(main())
