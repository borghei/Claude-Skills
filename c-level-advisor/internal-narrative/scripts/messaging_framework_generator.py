#!/usr/bin/env python3
"""Messaging Framework Generator - turn one core narrative into per-audience message drafts.

Classifies the narrative (negative change, strategic shift, uncertainty, positive change)
from the words it contains, then writes a draft per audience that quotes your narrative and
carries the figures in it, with the remaining [slots] you must fill. Refuses narratives it
cannot classify instead of defaulting to a positive spin.

Exit codes: 0 drafts written, 2 unusable input (empty/too short/unclassifiable narrative,
unknown audience).

Usage:
    python3 messaging_framework_generator.py --narrative "We missed Q2 targets by 15%"
    python3 messaging_framework_generator.py --input narrative.txt --audiences employees,investors --format json
    python3 messaging_framework_generator.py --narrative "..." --type strategic_shift
"""

import argparse
import json
import re
import sys

AUDIENCE_LENSES = {
    "employees": {
        "name": "Employees",
        "primary_question": "How does this affect my job, my team, and the company's future?",
        "principles": ["Explain the why before the what", "Address job impact directly",
                       "Give next steps and how they can contribute", "Follow up in writing within 48 hours"],
        "tone": "Direct, honest, empathetic",
        "channel": "All-hands + written follow-up email",
        "frame_templates": {
            "positive_change": "This positions us for [outcome]. What it means for your work: [specific impact]. Your part in it: [role].",
            "negative_change": "What happened: [fact]. Why: [honest reason]. The plan: [specific actions]. How you can help: [contribution].",
            "strategic_shift": "We are making this change because [evidence-based reason]. Your work on [previous] matters because [connection]. Going forward: [new direction].",
            "uncertainty": "What we know: [facts]. What we do not know yet: [honest uncertainty]. I will update you by [specific date]."}},
    "investors": {
        "name": "Investors",
        "primary_question": "What does this mean for the business trajectory and my investment?",
        "principles": ["Lead with metrics and business impact", "Include challenges alongside wins",
                       "Make a specific ask", "Keep the update short"],
        "tone": "Data-driven, strategic, honest",
        "channel": "Monthly written update + board meeting",
        "frame_templates": {
            "positive_change": "[Metric impact]: this drives [financial outcome]. Rationale: [evidence]. Timeline: [specific].",
            "negative_change": "[Metric] came in at [actual] vs [target]. Root cause: [analysis]. Recovery plan: [actions with dates]. Ask: [specific help].",
            "strategic_shift": "Market signal: [data]. Our response: [move]. Expected impact: [projection]. Investment needed: [amount].",
            "uncertainty": "Current position: [metrics]. Scenario range: [base/stress/severe]. Hedges in place: [specific]. Decision point: [date]."}},
    "customers": {
        "name": "Customers",
        "primary_question": "How does this affect my experience, my product, and my relationship with this company?",
        "principles": ["Only what is relevant to their experience", "Focus on continuity of service",
                       "Name a point of contact", "Do not share internal financial detail unless it affects them"],
        "tone": "Professional, reassuring, value-focused",
        "channel": "Email + account-manager outreach for key accounts",
        "frame_templates": {
            "positive_change": "We are [change] to serve you better. What it means for you: [benefit]. Your current [service] [continuity statement].",
            "negative_change": "We are aware of [issue]. Impact to you: [honest assessment]. What we are doing: [fix with date]. Contact: [name].",
            "strategic_shift": "We are focusing on [direction] because [customer benefit]. Your [existing commitment] remains [unchanged/details].",
            "uncertainty": "To keep you informed: [relevant fact]. Your service is [status]. Next update: [date]. Questions: [person]."}},
    "candidates": {
        "name": "Candidates",
        "primary_question": "Is this a company I want to join? Is it growing, stable, and honest?",
        "principles": ["The story must match what employees would say", "Show ambition and self-awareness",
                       "Connect to mission and growth", "Be honest about challenges"],
        "tone": "Energetic, mission-driven, transparent",
        "channel": "Careers page + interview conversations",
        "frame_templates": {
            "positive_change": "We are [change] because we see [opportunity]. It creates roles in [areas].",
            "negative_change": "We faced [challenge] and responded by [decisive action]. (Share externally only if already public.)",
            "strategic_shift": "We decided to focus on [area] based on [evidence]. For you that means [opportunity].",
            "uncertainty": "Our direction is [clear statement]. We are building [thing] and looking for people who [traits]."}},
    "partners": {
        "name": "Partners",
        "primary_question": "Does this affect our integration, our joint roadmap, or our business relationship?",
        "principles": ["Be specific about timeline and technical impact", "Focus on joint value",
                       "Give a clear escalation path", "Offer a review meeting if the change is significant"],
        "tone": "Professional, collaborative, specific",
        "channel": "Direct message from the partnership lead",
        "frame_templates": {
            "positive_change": "We are [change]. Impact on our partnership: [specific]. Joint opportunity: [collaboration]. Next step: [meeting].",
            "negative_change": "Change affecting our integration: [specific]. Mitigation: [plan]. Timeline: [dates]. Proposed call: [time].",
            "strategic_shift": "Our focus is shifting to [area]. For our partnership: [impact]. Review meeting: [date].",
            "uncertainty": "We are evaluating [topic]. Potential impact: [range]. We will share more by [date]. Current commitments: [details]."}},
}

TYPE_KEYWORDS = {
    "negative_change": ["missed", "miss", "failed", "loss", "losses", "decline", "declined", "below", "reduction",
                        "layoff", "layoffs", "cut", "cuts", "shortfall", "delayed", "outage", "breach"],
    "strategic_shift": ["shifting", "shift", "pivot", "pivoting", "moving", "transitioning", "restructuring",
                        "reorganizing", "refocusing", "sunsetting", "changing direction"],
    "uncertainty": ["uncertain", "evaluating", "exploring", "investigating", "unknown", "considering", "don't know"],
    "positive_change": ["launched", "launching", "record", "exceeded", "beat", "signed", "raised", "won", "achieved",
                        "growth", "grew", "acquired", "expanding", "hit"],
}
TYPE_PRIORITY = ["negative_change", "uncertainty", "strategic_shift", "positive_change"]

# Order is a heuristic (internal-first practice), not an external standard.
SEQUENCE = ["employees", "investors", "partners", "customers", "candidates"]
FIG_RE = re.compile(r"[$€£]?\d[\d,]*(?:\.\d+)?\s?(?:%|[kmb]\b)?|\bQ[1-4]\b", re.I)


def die(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(2)


def classify(narrative):
    lower = narrative.lower()
    hits = {}
    for t, kws in TYPE_KEYWORDS.items():
        found = [k for k in kws if re.search(r"(?<![\w'])" + re.escape(k) + r"(?![\w'])", lower)]
        if found:
            hits[t] = found
    if not hits:
        return None, {}
    best = max(hits, key=lambda t: (len(hits[t]), -TYPE_PRIORITY.index(t)))
    return best, hits


def build(narrative, audiences, ntype, matched):
    figures = []
    for m in FIG_RE.finditer(narrative):
        f = m.group(0).strip()
        if f not in figures:
            figures.append(f)
    drafts = []
    for key in audiences:
        lens = AUDIENCE_LENSES[key]
        drafts.append({
            "audience": lens["name"], "key": key, "they_ask": lens["primary_question"],
            "tone": lens["tone"], "channel": lens["channel"],
            "draft": f"Core fact (verbatim, do not reword): \"{narrative}\"\n{lens['frame_templates'][ntype]}",
            "principles": lens["principles"],
        })
    order = [k for k in SEQUENCE if k in audiences]
    return {
        "verdict": f"OK: {len(drafts)} draft(s) for a {ntype.replace('_', ' ')}; fill the [slots] before sending",
        "core_narrative": narrative, "narrative_type": ntype, "matched_words": matched,
        "figures_to_keep_identical": figures, "drafts": drafts,
        "sequence": [{"order": i + 1, "audience": AUDIENCE_LENSES[k]["name"]} for i, k in enumerate(order)],
        "sequence_basis": "heuristic: employees first, then investors, partners, customers, candidates",
        "next_actions": [
            "Fill every [slot] using facts from one source-of-truth document",
            "Send in the listed order; no audience should learn from another first",
            "Run narrative_consistency_checker.py on the finished drafts before sending",
        ],
    }


def render(res):
    out = ["MESSAGING FRAMEWORK", f"Narrative: {res['core_narrative']}",
           f"Type: {res['narrative_type']} (matched: {', '.join(res['matched_words']) or 'set by --type'})"]
    if res["figures_to_keep_identical"]:
        out.append("Figures to keep identical everywhere: " + ", ".join(res["figures_to_keep_identical"]))
    for d in res["drafts"]:
        out += ["", f"--- {d['audience'].upper()} ---", f"They ask: {d['they_ask']}", f"Tone: {d['tone']}",
                f"Channel: {d['channel']}", "Draft:"] + ["  " + l for l in d["draft"].split("\n")]
        out.append("Principles: " + "; ".join(d["principles"]))
    out += ["", "SEQUENCE (" + res["sequence_basis"] + ")"]
    out += [f"  {s['order']}. {s['audience']}" for s in res["sequence"]]
    out += ["", "NEXT ACTIONS"] + [f"  {i}. {a}" for i, a in enumerate(res["next_actions"], 1)]
    out += ["", res["verdict"]]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description="Generate per-audience message drafts from a core narrative")
    ap.add_argument("--narrative", help="core narrative statement")
    ap.add_argument("--input", help="file containing the core narrative")
    ap.add_argument("--audiences", default="employees,investors,customers,candidates,partners",
                    help="comma-separated: " + ",".join(AUDIENCE_LENSES))
    ap.add_argument("--type", choices=TYPE_PRIORITY, help="override the detected narrative type")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    args = ap.parse_args()
    fmt = "json" if args.json else args.format

    text = args.narrative
    if args.input:
        try:
            with open(args.input, encoding="utf-8") as fh:
                text = fh.read()
        except (OSError, UnicodeDecodeError) as exc:
            die(f"cannot read {args.input}: {exc.__class__.__name__}")
    if text is None:
        die("give --narrative \"...\" or --input FILE")
    text = " ".join(text.split())
    if len(re.findall(r"\w+", text)) < 4:
        die("narrative needs at least 4 words (state what happened or what changes)")
    audiences = [a.strip().lower() for a in args.audiences.split(",") if a.strip()]
    unknown = [a for a in audiences if a not in AUDIENCE_LENSES]
    if unknown or not audiences:
        die(f"unknown audience {unknown or ''}; choose from {', '.join(AUDIENCE_LENSES)}")
    ntype, hits = classify(text)
    matched = hits.get(ntype, []) if ntype else []
    if args.type:
        ntype = args.type
    if ntype is None:
        die("cannot tell what kind of change this is (no words like missed, shifting, evaluating, launched); "
            "rewrite it as a statement of what happened, or pass --type")
    res = build(text, audiences, ntype, matched)
    print(json.dumps(res, indent=2) if fmt == "json" else render(res))


if __name__ == "__main__":
    main()
