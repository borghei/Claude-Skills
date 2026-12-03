#!/usr/bin/env python3
"""Board deck structure validator.

Checks a board deck description (JSON written by whoever built the deck) against
the section list and quality checks in SKILL.md. The flags are self-reported:
this tool checks that every section and check was confirmed, not that the slides
are good.

Exit codes: 0 nothing to fix, 1 findings, 2 unusable input.
"""

import argparse
import json
import sys

# Weights and per-type section lists are internal heuristics taken from SKILL.md,
# not an external benchmark.
SECTIONS = {
    "executive_summary": ("CEO", 15, {
        "three_sentence_rule": "Cut the summary to three sentences: state of the business, biggest development, forward priority.",
        "forward_looking": "Make sentence 3 a dated priority, e.g. 'Q4 priority: close Series A and hit $2.8M ARR'.",
        "no_vague_language": "Replace phrases like 'good quarter, lots of progress' with a number and a comparison.",
    }),
    "metrics_dashboard": ("COO", 15, {
        "has_targets": "Add a target column; every metric needs one.",
        "has_status_indicators": "Add a G/Y/R status per metric (run metrics_dashboard_generator.py).",
        "max_8_metrics": "Cut the dashboard to 6-8 metrics the board actually tracks.",
    }),
    "financial_update": ("CFO", 15, {
        "pnl_summary": "Add a P&L table: revenue, COGS, gross margin, OpEx, net burn, with a variance column.",
        "cash_position": "State cash balance and runway in months as one bold line.",
        "variance_explanations": "Give each variance to plan a one-sentence cause.",
        "forecast": "Add next-quarter forecast as conservative / base / upside.",
    }),
    "revenue_pipeline": ("CRO", 10, {
        "arr_waterfall": "Add the ARR waterfall: opening, new, expansion, contraction, churn, closing.",
        "nrr_trend": "Show NRR for the last four quarters.",
        "pipeline_by_stage": "Show pipeline by stage in dollars, not only counts.",
        "forecast_confidence": "Attach a confidence level to the forecast, e.g. 'high confidence $2.6M, upside $2.9M'.",
    }),
    "product_update": ("CPO", 8, {
        "shipped_items": "List 3-5 shipped items with the user impact of each.",
        "upcoming_items": "List 3-5 items shipping next quarter with target dates.",
        "pmf_signals": "Add NPS trend, DAU/MAU or feature adoption.",
    }),
    "growth_marketing": ("CMO", 7, {
        "cac_by_channel": "Add CAC per channel with the trend.",
        "pipeline_contribution": "Add pipeline dollars by channel.",
        "experiments": "List what is working, being cut and being tested, with the hypothesis.",
    }),
    "engineering_technical": ("CTO", 5, {
        "delivery_velocity": "Show four-quarter delivery velocity.",
        "tech_debt": "State the tech-debt ratio and the plan to reduce it.",
        "infrastructure": "Give uptime, incidents and cost trend in a few lines.",
    }),
    "team_people": ("CHRO", 8, {
        "headcount_vs_plan": "Show actual headcount against plan.",
        "hiring_pipeline": "Show offers out, pipeline and time-to-fill.",
        "attrition": "Split attrition into regrettable and non-regrettable.",
        "engagement": "Add the latest engagement score and trend.",
    }),
    "risk_security": ("CISO", 5, {
        "security_posture": "State the status of critical controls in one line.",
        "compliance_status": "List certifications in progress with deadlines.",
        "incidents": "Report incidents with impact, resolution and prevention, or state 'none'.",
        "top_risks": "List the top 3 risks with mitigation status.",
    }),
    "strategic_outlook": ("CEO", 10, {
        "next_quarter_priorities": "List 3-5 ranked priorities for next quarter.",
        "board_decisions_needed": "List each vote or approval you need, stated as a motion.",
        "specific_asks": "Rewrite asks as named, actionable requests, e.g. '3 warm intros to Series B CFOs'.",
    }),
    "appendix": ("function leads", 2, {
        "financial_model": "Attach the current financial model.",
        "pipeline_data": "Attach the full pipeline data.",
        "cohort_charts": "Attach cohort retention charts.",
    }),
}

ALL = list(SECTIONS)
REQUIRED_BY_TYPE = {
    "quarterly": ALL,
    "monthly": ["executive_summary", "metrics_dashboard", "financial_update",
                "revenue_pipeline", "risk_security", "strategic_outlook"],
    "fundraising": ["executive_summary", "metrics_dashboard", "financial_update",
                    "revenue_pipeline", "strategic_outlook"],
    "emergency": ["executive_summary", "financial_update", "strategic_outlook"],
}
SLIDES = {"quarterly": (20, 30), "monthly": (8, 12), "fundraising": (12, 15), "emergency": (5, 8)}

QUALITY = {
    "narrative_throughline": ("high", "Restructure into 4 acts: where we said we'd be, where we are, why the gap, what we do."),
    "opening_by_slide_3": ("high", "Move the key message (beat / miss / decision needed) to slide 1-3."),
    "no_vague_asks": ("high", "Rewrite each ask with a named person, action and date."),
    "numbers_consistent": ("critical", "Have the CFO cross-check every figure against the financial model before sending."),
    "bad_news_souf": ("medium", "Present each miss as State, Own, Understand, Fix."),
    "max_6_lines_per_slide": ("medium", "Cut any slide over 6 lines; move detail to speaker notes."),
    "variance_explained": ("high", "Add a one-sentence cause to every variance from target."),
    "action_items_from_last": ("medium", "Add a slide closing out last meeting's action items."),
    "consistent_formatting": ("low", "Apply one template, one color scheme, one font."),
    "pre_read_ready": ("medium", "Make the deck readable standalone: full-sentence titles, 3-takeaway cover note."),
}
SEV_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def fail(msg):
    print(f"BLOCKED: {msg}")
    sys.exit(2)


def validate(deck, deck_type, slides):
    sections = deck["sections"]
    flags = deck.get("quality_flags", {})
    required = REQUIRED_BY_TYPE[deck_type]
    findings = []
    parsed = {"sections_read": len(sections), "quality_flags_read": len(flags)}
    earned = total = 0.0
    rows = []
    for sid in ALL:
        owner, weight, checks = SECTIONS[sid]
        present = sid in sections
        if not present and sid not in required:
            continue
        data = sections.get(sid, {}) if present else {}
        passed = [c for c in checks if data.get(c) is True]
        failed = [c for c in checks if c not in passed]
        total += weight
        earned += weight * len(passed) / len(checks)
        rows.append({"section": sid, "owner": owner, "present": present,
                     "checks_passed": len(passed), "checks_total": len(checks)})
        if not present:
            findings.append({"severity": "high", "rule": "required section", "section": sid,
                             "quote": f"sections.{sid} absent",
                             "detail": f"{deck_type} deck requires it (owner {owner}).",
                             "fix": f"Ask the {owner} for: " + "; ".join(v.rstrip(".") for v in checks.values()) + "."})
            continue
        for c in failed:
            findings.append({"severity": "medium", "rule": "section check", "section": sid,
                             "quote": f"{sid}.{c} = {data.get(c, 'missing')}",
                             "detail": f"Not confirmed for {sid} (owner {owner}).",
                             "fix": checks[c]})
    for qid, (sev, fix) in QUALITY.items():
        if flags.get(qid) is not True:
            findings.append({"severity": sev, "rule": "quality check", "section": "deck",
                             "quote": f"quality_flags.{qid} = {flags.get(qid, 'missing')}",
                             "detail": f"Not confirmed ({sev}).", "fix": fix})
    sca = {"count": slides}
    if slides:
        lo, hi = SLIDES[deck_type]
        sca["range"] = f"{lo}-{hi}"
        if slides > hi or slides < lo:
            findings.append({"severity": "medium", "rule": "slide count", "section": "deck",
                             "quote": f"slide_count = {slides}",
                             "detail": f"{deck_type} decks run {lo}-{hi} slides (SKILL.md heuristic).",
                             "fix": f"{'Cut' if slides > hi else 'Add'} {abs(slides - (hi if slides > hi else lo))} slide(s)."})
    else:
        sca["note"] = "slide count not given; not assessed"
    findings.sort(key=lambda f: ({"critical": 0, "high": 1, "medium": 2, "low": 3}[f["severity"]]))
    top = []
    for f in findings:
        if len(top) < 3:
            top.append(f"[{f['severity']}] {f['section']}: {f['fix']}")
    return {
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issues",
        "deck_type": deck_type,
        "read": parsed,
        "readiness_pct_of_required_checks": round(earned / total * 100) if total else 0,
        "slide_count": sca,
        "sections": rows,
        "findings": findings,
        "next_actions": top,
    }


def to_text(r):
    L = [f"Deck type: {r['deck_type']}  |  read {r['read']['sections_read']} sections, "
         f"{r['read']['quality_flags_read']} quality flags",
         f"Confirmed checks (weighted, internal heuristic): {r['readiness_pct_of_required_checks']}%",
         f"Slides: {r['slide_count'].get('count') or 'not given'}"
         + (f" (expected {r['slide_count']['range']})" if 'range' in r['slide_count'] else ""), ""]
    for f in r["findings"]:
        L += [f"[{f['severity'].upper()}] {f['section']}: {f['rule']}",
              f"  input: {f['quote']}", f"  {f['detail']}", f"  fix: {f['fix']}"]
    if r["next_actions"]:
        L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", r["verdict"]]
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="Validate a board deck description (JSON) against SKILL.md's section and quality checks.")
    p.add_argument("input_pos", nargs="?", metavar="input", help="JSON file ('-' for stdin)")
    p.add_argument("--input", "-i", dest="input_opt", help="JSON file ('-' for stdin)")
    p.add_argument("--type", "-t", choices=list(SLIDES), help="deck type (overrides the file's 'type'; default quarterly)")
    p.add_argument("--slides", "-s", type=int, default=0, help="slide count (overrides the file)")
    p.add_argument("--sections", nargs="*", help="section ids present (their checks count as unconfirmed)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.input_opt or a.input_pos
    if path:
        try:
            raw = sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()
        except (OSError, UnicodeDecodeError) as e:
            fail(f"cannot read {path}: {e}")
        if not raw.strip():
            fail(f"{path} is empty")
        try:
            deck = json.loads(raw)
        except ValueError as e:
            fail(f"{path} is not valid JSON: {e}")
    elif a.sections:
        deck = {"sections": {s: {} for s in a.sections}}
    else:
        fail("no input: give a JSON file or --sections (see --help)")
    if not isinstance(deck, dict) or not isinstance(deck.get("sections"), dict) or not deck["sections"]:
        fail('expected a JSON object with a non-empty "sections" object')
    unknown = [s for s in deck["sections"] if s not in SECTIONS]
    if unknown:
        fail(f"unknown section id(s): {', '.join(unknown)}; valid: {', '.join(ALL)}")
    for s, v in deck["sections"].items():
        if not isinstance(v, dict):
            fail(f'section "{s}" must be an object of check: true/false')
        bad = [c for c in v if c not in SECTIONS[s][2]]
        if bad:
            fail(f'section "{s}" has unknown check(s): {", ".join(bad)}; valid: {", ".join(SECTIONS[s][2])}')
    qf = deck.get("quality_flags", {})
    if not isinstance(qf, dict) or [k for k in qf if k not in QUALITY]:
        fail(f'quality_flags must be an object using: {", ".join(QUALITY)}')
    deck_type = a.type or deck.get("type", "quarterly")
    if deck_type not in SLIDES:
        fail(f"unknown deck type {deck_type!r}; valid: {', '.join(SLIDES)}")
    slides = a.slides or deck.get("slide_count", 0)
    if not isinstance(slides, int) or isinstance(slides, bool) or slides < 0:
        fail("slide_count must be a non-negative integer")
    r = validate(deck, deck_type, slides)
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else to_text(r))
    sys.exit(0 if not r["findings"] else 1)


if __name__ == "__main__":
    main()
