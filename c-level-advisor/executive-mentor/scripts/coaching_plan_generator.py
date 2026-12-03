#!/usr/bin/env python3
"""Coaching Plan Generator - Generate structured 90-day executive coaching plans.

Builds a 13-week plan from the development gaps you name, or from the findings of
leadership_assessment.py (--from-assessment). Success-metric targets in the plan are
heuristics, not published benchmarks.

Exit codes: 0 plan produced, 2 unusable input (unknown gap, bad date, unreadable file).

Usage:
    python3 coaching_plan_generator.py --gaps delegation,communication --start-date 2027-01-11
    python3 leadership_assessment.py --input assets/flawed_ratings.json --format json > a.json
    python3 coaching_plan_generator.py --from-assessment a.json --format json
"""

import argparse
import json
import sys
from datetime import datetime, timedelta

GAP_PLANS = {
    "delegation": {
        "name": "Delegation Mastery",
        "phases": [
            {
                "phase": 1, "name": "Awareness & Audit", "weeks": "1-3",
                "activities": [
                    "Audit all tasks you touch weekly; categorize as strategic vs. operational",
                    "Map current delegation levels for top 20 recurring tasks",
                    "Identify 5 tasks to delegate first (use priority order: recurring ops first)"
                ],
                "milestone": "Delegation audit complete with 5 tasks identified for delegation",
                "accountability": "Share audit results with coach or peer; review weekly"
            },
            {
                "phase": 2, "name": "Practice & Trust Building", "weeks": "4-8",
                "activities": [
                    "Delegate 3 tasks at Level 3 (propose solution, you decide)",
                    "Write context documents for each delegated task",
                    "Resist the urge to take back tasks when quality dips initially",
                    "Conduct weekly check-ins on delegated tasks (15 min max)"
                ],
                "milestone": "3 tasks successfully delegated at Level 3 with written parameters",
                "accountability": "Track decision quality of delegated tasks; compare to your own"
            },
            {
                "phase": 3, "name": "Scale & Elevate", "weeks": "9-13",
                "activities": [
                    "Promote 2 tasks from Level 3 to Level 4 (decide and inform)",
                    "Identify 3 new tasks for delegation at Level 2-3",
                    "Measure time freed and redirect to strategic work",
                    "Document delegation framework for your direct reports to cascade"
                ],
                "milestone": "5+ tasks at Level 3-4; 4+ hours/week freed for strategic work",
                "accountability": "Calendar audit shows measurable shift from execution to strategy"
            }
        ],
        "success_metrics": [
            "Time spent on operational tasks reduced by 30%+",
            "At least 5 tasks operating at delegation Level 3 or higher",
            "Direct reports report increased autonomy in anonymous feedback",
            "No task taken back after delegation (barring genuine emergency)"
        ]
    },
    "communication": {
        "name": "Communication Excellence",
        "phases": [
            {
                "phase": 1, "name": "Baseline & Awareness", "weeks": "1-3",
                "activities": [
                    "Run 5-person articulation test: ask 5 team members your top priority",
                    "Audit last month's communications for consistency across audiences",
                    "Identify your communication weak spot: frequency, clarity, or audience adaptation"
                ],
                "milestone": "Communication baseline score established; primary gap identified",
                "accountability": "Share articulation test results with leadership team"
            },
            {
                "phase": 2, "name": "Build the System", "weeks": "4-8",
                "activities": [
                    "Write core narrative document (one paragraph, single source of truth)",
                    "Create audience translation matrix for 3 key audiences",
                    "Redesign all-hands format with 15-min unscreened Q&A",
                    "Establish monthly investor update on fixed schedule"
                ],
                "milestone": "Core narrative documented; all-hands redesigned; first improved investor update sent",
                "accountability": "Run contradiction detection before each major communication"
            },
            {
                "phase": 3, "name": "Reinforce & Measure", "weeks": "9-13",
                "activities": [
                    "Re-run 5-person test; compare to baseline",
                    "Collect Q&A quality metrics from all-hands (number of real questions)",
                    "Solicit feedback on communication clarity from 3 direct reports",
                    "Refine narrative based on feedback and business changes"
                ],
                "milestone": "5-person test score improved by 2+ points; Q&A engagement up",
                "accountability": "Quarterly communication effectiveness review scheduled"
            }
        ],
        "success_metrics": [
            "5-person articulation test score 8/10 or higher",
            "All-hands Q&A produces 5+ substantive questions per session",
            "Investor updates sent consistently on same date each month",
            "Zero narrative contradictions caught by stakeholders"
        ]
    },
    "strategic": {
        "name": "Strategic Clarity",
        "phases": [
            {
                "phase": 1, "name": "Strategy Audit", "weeks": "1-3",
                "activities": [
                    "Write your strategy in one sentence; test if it is falsifiable",
                    "Review resource allocation: does spend match stated priorities?",
                    "Identify where strategy is aspirational vs. operational"
                ],
                "milestone": "One-sentence strategy that is specific enough to be wrong",
                "accountability": "Share with board member or advisor for challenge"
            },
            {
                "phase": 2, "name": "Cascade & Validate", "weeks": "4-8",
                "activities": [
                    "Map strategy to team-level OKRs; identify orphans and conflicts",
                    "Block 4+ hours/week for strategic thinking (non-negotiable)",
                    "Run pre-mortem on top strategic bet",
                    "Schedule monthly strategy review with leadership team"
                ],
                "milestone": "Strategy cascaded to all teams; no orphan goals; pre-mortem complete",
                "accountability": "Strategic thinking time actually protected on calendar"
            },
            {
                "phase": 3, "name": "Decision Quality", "weeks": "9-13",
                "activities": [
                    "Start decision journal: record major decisions with reasoning",
                    "Review 90-day-old decisions for outcome quality",
                    "Apply stress test protocol to one assumption per week",
                    "Conduct quarterly strategy review with full team"
                ],
                "milestone": "Decision journal active; one strategy assumption stress-tested weekly",
                "accountability": "Quarterly strategy review scheduled and executed"
            }
        ],
        "success_metrics": [
            "Strategy articulable in one sentence by CEO and all direct reports",
            "4+ hours/week of protected strategic thinking time maintained",
            "Decision journal shows improving outcome quality over 90 days",
            "Pre-mortem conducted before every major strategic commitment"
        ]
    },
    "decision": {
        "name": "Decision Excellence",
        "phases": [
            {
                "phase": 1, "name": "Decision Audit", "weeks": "1-3",
                "activities": [
                    "List all pending decisions; apply reversibility test to each",
                    "Identify decisions delayed > 2 weeks; decide or delegate within 48 hours",
                    "Start decision log: decision, reasoning, expected outcome, date"
                ],
                "milestone": "Decision backlog cleared; decision log started",
                "accountability": "Zero decisions pending > 2 weeks without explicit reason"
            },
            {
                "phase": 2, "name": "Framework Adoption", "weeks": "4-8",
                "activities": [
                    "Apply Hard Call Framework to next irreversible decision",
                    "Use 10/10/10 analysis for emotionally difficult decisions",
                    "Practice stakeholder impact mapping before major announcements",
                    "Review decision log weekly; identify patterns"
                ],
                "milestone": "Hard Call Framework used for 2+ major decisions",
                "accountability": "Decision log reviewed weekly with coach or peer"
            },
            {
                "phase": 3, "name": "Speed & Quality", "weeks": "9-13",
                "activities": [
                    "Measure average decision cycle time; target < 48 hours for reversible",
                    "Review 90-day outcomes of logged decisions",
                    "Teach decision framework to direct reports for cascaded use",
                    "Define decision rights matrix for team"
                ],
                "milestone": "Decision cycle time within targets; framework cascaded to team",
                "accountability": "Decision quality metrics tracked quarterly"
            }
        ],
        "success_metrics": [
            "Reversible decisions made within 48 hours consistently",
            "Decision log shows > 70% positive outcome rate at 90-day review",
            "Hard Call Framework applied to all irreversible decisions",
            "Direct reports can make decisions independently within defined parameters"
        ]
    },
    "people": {
        "name": "People Leadership",
        "phases": [
            {
                "phase": 1, "name": "Know Your Team", "weeks": "1-3",
                "activities": [
                    "Conduct development conversation with each direct report",
                    "Document career aspirations and growth areas for each person",
                    "Identify your top 3 retention risks and their motivations"
                ],
                "milestone": "Development profile complete for every direct report",
                "accountability": "Can name each person's top career goal from memory"
            },
            {
                "phase": 2, "name": "Develop & Invest", "weeks": "4-8",
                "activities": [
                    "Create development plan for each direct report with specific milestones",
                    "Schedule monthly coaching sessions (30 min each)",
                    "Identify one stretch assignment per direct report this quarter",
                    "Start tracking internal promotion pipeline"
                ],
                "milestone": "Development plans active; monthly coaching cadence established",
                "accountability": "Monthly coaching sessions completed (no cancellations)"
            },
            {
                "phase": 3, "name": "Build Bench Strength", "weeks": "9-13",
                "activities": [
                    "Draft succession plan for your role and 2 key positions",
                    "Evaluate internal promotion readiness for each direct report",
                    "Provide specific, behavioral feedback weekly (not just in reviews)",
                    "Measure team engagement and compare to baseline"
                ],
                "milestone": "Succession plan documented; engagement trending up",
                "accountability": "Succession readiness at Level 2+ for your role"
            }
        ],
        "success_metrics": [
            "Every direct report has active development plan with milestones",
            "Monthly coaching sessions maintained with 90%+ completion rate",
            "At least one internal promotion within 6 months",
            "eNPS improves by 10+ points in next engagement survey"
        ]
    },
    "eq": {
        "name": "Emotional Intelligence",
        "phases": [
            {
                "phase": 1, "name": "Self-Assessment", "weeks": "1-3",
                "activities": [
                    "Identify your emotional triggers in professional settings",
                    "Start end-of-day reflection practice (5 minutes)",
                    "Ask 3 trusted peers: 'How do I show up under stress?'"
                ],
                "milestone": "Trigger map documented; daily reflection habit started",
                "accountability": "Reflection journal maintained for 21 consecutive days"
            },
            {
                "phase": 2, "name": "Regulate & Empathize", "weeks": "4-8",
                "activities": [
                    "Practice pause-before-response in next 3 difficult conversations",
                    "Conduct skip-level 1:1s focused on listening (not solving)",
                    "Seek coaching or therapy for self-regulation skill building",
                    "Practice naming emotions in real-time ('I notice I feel...')"
                ],
                "milestone": "No composure losses in professional settings; 3 skip-level 1:1s completed",
                "accountability": "Ask direct reports if conversations feel more open"
            },
            {
                "phase": 3, "name": "Lead with EQ", "weeks": "9-13",
                "activities": [
                    "Run 360 feedback focused on EQ dimensions",
                    "Practice reading room energy in meetings and adjusting approach",
                    "Model vulnerability by sharing one mistake or learning with team",
                    "Build EQ into your leadership assessment of others"
                ],
                "milestone": "360 feedback shows EQ improvement; team reports increased psychological safety",
                "accountability": "EQ 360 scores as new baseline for next cycle"
            }
        ],
        "success_metrics": [
            "Zero reported composure losses in 90-day period",
            "360 feedback EQ scores improve by 1+ point",
            "Team psychological safety survey improves",
            "Difficult conversations handled without defensiveness (peer-validated)"
        ]
    },
    "execution": {
        "name": "Execution Discipline",
        "phases": [
            {
                "phase": 1, "name": "Baseline & Cadence", "weeks": "1-3",
                "activities": [
                    "Calculate current OKR completion rate for last 2 quarters",
                    "Establish weekly leadership review meeting (1 hour, scorecard-driven)",
                    "Define top 3 metrics every team should track weekly"
                ],
                "milestone": "OKR completion baseline established; weekly review started",
                "accountability": "Weekly review meeting held every week (zero skips)"
            },
            {
                "phase": 2, "name": "Accountability Systems", "weeks": "4-8",
                "activities": [
                    "Create accountability matrix: every initiative has one owner",
                    "Implement commitment tracking (promises made vs. kept)",
                    "Address one missed commitment directly each week",
                    "Remove one standing meeting that does not produce outcomes"
                ],
                "milestone": "Accountability matrix live; commitment tracking operational",
                "accountability": "Commitment completion rate tracked weekly"
            },
            {
                "phase": 3, "name": "Sustainable Execution", "weeks": "9-13",
                "activities": [
                    "Measure OKR completion rate and compare to baseline",
                    "Cascade execution cadence to team-level leaders",
                    "Document standard operating procedures for top 5 processes",
                    "Conduct retrospective on execution system effectiveness"
                ],
                "milestone": "OKR completion > 70%; execution cadence cascaded to teams",
                "accountability": "Quarterly execution retrospective scheduled"
            }
        ],
        "success_metrics": [
            "OKR completion rate above 70%",
            "Weekly review meeting maintained for 13 consecutive weeks",
            "Commitment completion rate above 85%",
            "Cross-functional initiative completion > 80% on time"
        ]
    },
    "self_awareness": {
        "name": "Self-Awareness Development",
        "phases": [
            {
                "phase": 1, "name": "Honest Assessment", "weeks": "1-3",
                "activities": [
                    "Run anonymous 360 feedback with 5 hard questions",
                    "Ask direct reports: 'What should I stop doing?'",
                    "Identify top 3 blind spots from feedback patterns"
                ],
                "milestone": "360 complete; top 3 blind spots documented",
                "accountability": "Share blind spots with coach or trusted peer"
            },
            {
                "phase": 2, "name": "Active Mitigation", "weeks": "4-8",
                "activities": [
                    "Create specific mitigation strategy for each blind spot",
                    "Join executive peer group for external honest feedback",
                    "Start evidence file: document wins, mistakes, and patterns",
                    "Practice separating 'I feel' from 'the facts are'"
                ],
                "milestone": "Mitigation strategies active for all 3 blind spots; peer group joined",
                "accountability": "Evidence file updated weekly; peer group attended monthly"
            },
            {
                "phase": 3, "name": "Continuous Growth", "weeks": "9-13",
                "activities": [
                    "Re-run 360 feedback to measure improvement on blind spots",
                    "Conduct honest self-review: what changed and what didn't?",
                    "Set next quarter's development focus based on evidence",
                    "Model self-awareness by sharing learnings with team"
                ],
                "milestone": "360 scores improved on identified blind spots; next development area selected",
                "accountability": "Annual self-awareness development cycle established"
            }
        ],
        "success_metrics": [
            "Can name top 3 blind spots with specific mitigation strategies",
            "360 feedback scores improve on targeted dimensions",
            "Evidence file maintained with weekly entries",
            "Peer group feedback shows increasing self-awareness"
        ]
    }
}


ASSESSMENT_KEYS = {"Strategic Thinking": "strategic", "Communication": "communication", "Delegation": "delegation",
                   "Decision Quality": "decision", "People Development": "people", "Emotional Intelligence": "eq",
                   "Execution Discipline": "execution", "Self-Awareness": "self_awareness"}


class InputError(Exception):
    pass


def gaps_from_assessment(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {path}: {exc}")
    except json.JSONDecodeError as exc:
        raise InputError(f"{path} is not valid JSON: {exc}")
    if not isinstance(data, dict) or not isinstance(data.get("findings"), list):
        raise InputError(f"{path} is not leadership_assessment.py --format json output (no 'findings' list)")
    gaps = [ASSESSMENT_KEYS[f["dimension"]] for f in data["findings"]
            if isinstance(f, dict) and f.get("dimension") in ASSESSMENT_KEYS]
    if not gaps:
        raise InputError(f"{path} has no findings, so there is nothing to coach; no plan needed")
    return gaps[:3]


def generate_plan(gaps, start_date):
    plans, unknown = [], []
    for gap in gaps:
        key = gap.strip().lower().replace("-", "_").replace(" ", "_")
        if key not in GAP_PLANS:
            unknown.append(gap)
        elif GAP_PLANS[key] not in plans:
            plans.append(GAP_PLANS[key])
    if unknown:
        raise InputError(f"unknown gap(s): {', '.join(repr(g) for g in unknown)}. Valid: {', '.join(GAP_PLANS)}")
    if not plans:
        raise InputError("no gaps given")
    weekly = []
    for week in range(1, 14):
        acts = []
        for plan in plans:
            for ph in plan["phases"]:
                a, b = (int(x) for x in ph["weeks"].split("-"))
                if a <= week <= b:
                    acts.append({"plan": plan["name"], "phase": ph["name"],
                                 "focus": ph["activities"][min(week - a, len(ph["activities"]) - 1)]})
        weekly.append({"week": week, "start_date": (start_date + timedelta(weeks=week - 1)).strftime("%Y-%m-%d"),
                       "activities": acts})
    return {
        "verdict": f"PLAN: {len(plans)} development area(s), 13 weeks from {start_date:%Y-%m-%d}",
        "read": {"gaps_requested": len(gaps), "gaps_used": len(plans)},
        "start_date": start_date.strftime("%Y-%m-%d"),
        "end_date": (start_date + timedelta(weeks=13)).strftime("%Y-%m-%d"),
        "development_areas": [p["name"] for p in plans],
        "plans": plans,
        "weekly_schedule": weekly,
        "checkpoints": [
            {"week": 3, "type": "Phase 1 Review", "action": "Check every Phase 1 milestone is met or re-dated"},
            {"week": 8, "type": "Phase 2 Review", "action": "Check Phase 2 milestones; drop an area if two weeks behind"},
            {"week": 13, "type": "Final Review", "action": "Score each success metric; choose the next 90-day focus"},
        ],
        "next_actions": [f"Week 1 ({weekly[0]['start_date']}): " + a["focus"] for a in weekly[0]["activities"]][:3],
        "note": "Success-metric targets are heuristics chosen for this plan, not published benchmarks.",
    }


def print_human(r):
    print(f"90-DAY COACHING PLAN: {r['start_date']} to {r['end_date']}")
    print(f"Development areas: {', '.join(r['development_areas'])}\n")
    for plan in r["plans"]:
        print(f"--- {plan['name'].upper()} ---")
        for ph in plan["phases"]:
            print(f"\n  Phase {ph['phase']}: {ph['name']} (weeks {ph['weeks']})")
            for act in ph["activities"]:
                print(f"    - {act}")
            print(f"    Milestone: {ph['milestone']}")
            print(f"    Accountability: {ph['accountability']}")
        print("\n  Success metrics (heuristic targets):")
        for m in plan["success_metrics"]:
            print(f"    [ ] {m}")
        print()
    print("CHECKPOINTS")
    for cp in r["checkpoints"]:
        print(f"  Week {cp['week']:>2}: {cp['type']} - {cp['action']}")
    print("\nNEXT ACTIONS")
    for i, a in enumerate(r["next_actions"], 1):
        print(f"  {i}. {a}")
    print(f"\n{r['verdict']}")


def main():
    parser = argparse.ArgumentParser(
        description="Generate a 13-week coaching plan from named gaps or an assessment. "
                    "Exit 0 plan produced, 2 unusable input.")
    parser.add_argument("--gaps", help="Comma-separated gaps: " + ",".join(GAP_PLANS))
    parser.add_argument("--from-assessment", dest="from_assessment",
                        help="leadership_assessment.py --format json output; its findings (max 3) become the gaps")
    parser.add_argument("--start-date", dest="start_date", help="Start date YYYY-MM-DD (default: today)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    args = parser.parse_args()
    try:
        if bool(args.gaps) == bool(args.from_assessment):
            raise InputError("give exactly one of --gaps or --from-assessment")
        try:
            start = datetime.strptime(args.start_date, "%Y-%m-%d") if args.start_date else datetime.now()
        except ValueError:
            raise InputError(f"--start-date must be YYYY-MM-DD, got {args.start_date!r}")
        gaps = gaps_from_assessment(args.from_assessment) if args.from_assessment else \
            [g for g in args.gaps.split(",") if g.strip()]
        r = generate_plan(gaps, start)
    except InputError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(2)
    if args.json or args.format == "json":
        print(json.dumps(r, indent=2))
    else:
        print_human(r)


if __name__ == "__main__":
    main()
