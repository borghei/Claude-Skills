#!/usr/bin/env python3
"""interview_synthesizer.py

Synthesize customer interview transcripts into:
  1. Themed insight clusters
  2. An opportunity solution tree (Teresa Torres)
  3. A follow-up question list

Input:  JSON file with interview transcripts (see assets/interview_input_template.json)
Output: text (markdown), JSON, Mermaid, Confluence, Notion, or Linear

Standard library only. No ML calls. Deterministic keyword + code matching.

Usage:
  python3 interview_synthesizer.py interviews.json
  python3 interview_synthesizer.py --input interviews.json --format json
  python3 interview_synthesizer.py --demo            # labelled DEMO DATA

Exit codes: 0 no evidence gaps, 1 evidence gaps found, 2 unusable input.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any

SCHEMA = "pm/interview-synthesis/v1"

# Lightweight code lexicons. The tool is deterministic; richer NLP belongs out of
# scope (see SKILL.md "Out of Scope").
PAIN_LEXICON = {
    "manual": ["manual", "re-key", "rekey", "by hand", "exported", "rebuild"],
    "trust": ["don't trust", "do not trust", "can't trust", "cannot trust", "couldn't trust", "could not trust", "verify", "verification"],
    "duplicate": ["duplicate", "duplicates", "dupe"],
    "slow": ["slow", "took hours", "took days", "spent hours", "all night", "waiting on"],
    "opaque": ["didn't tell", "did not tell", "no explanation", "couldn't see", "cannot see", "can't see", "unclear why"],
    "switching": ["export to excel", "switched to", "fall back to", "open another tab"],
}

GAIN_LEXICON = {
    "audit-trail": ["audit", "trace", "explain why", "show me why", "which rule", "the rule behind"],
    "speed": ["faster", "quicker", "fewer days", "save time"],
    "trust": ["trust it", "confidence", "sign off"],
    "automation": ["automate", "automatic", "no manual"],
}

EMOTION_LEXICON = {
    "frustration": ["frustrat", "annoyed", "painful", "hate"],
    "fear": ["worry", "scared", "afraid", "risk"],
    "relief": ["relief", "finally", "thank goodness"],
    "delight": ["love", "great", "amazing", "perfect"],
}

STORY_MARKERS = [
    "last week", "last month", "last tuesday", "last wednesday", "last thursday",
    "last friday", "last quarter", "yesterday", "this morning",
    "started on the", "walked through", "spent", "took", "ended up",
]


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class Snippet:
    participant: str
    role: str
    segment: str
    text: str
    snippet_type: str  # story | emotion | contradiction | surprise | quote
    pain_codes: list[str] = field(default_factory=list)
    gain_codes: list[str] = field(default_factory=list)
    emotion_codes: list[str] = field(default_factory=list)


@dataclass
class Theme:
    headline: str
    code: str
    snippets: list[Snippet] = field(default_factory=list)

    @property
    def participants(self) -> set[str]:
        return {s.participant for s in self.snippets}

    @property
    def strength(self) -> int:
        # 1 = single mention, 2 = >=2 participants, 3 = >=2 participants + a story
        if len(self.participants) < 2:
            return 1
        has_story = any(s.snippet_type == "story" for s in self.snippets)
        return 3 if has_story else 2


@dataclass
class Opportunity:
    title: str
    evidence_themes: list[str]
    affected_segments: list[str]
    strength: int
    solutions: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Extraction + coding
# ---------------------------------------------------------------------------

def _has(text: str, term: str) -> bool:
    # Leading word boundary only, so stems such as "frustrat" still match "frustrated".
    return re.search(r"(?<!\w)" + re.escape(term), text.lower()) is not None


def _match_codes(text: str, lexicon: dict[str, list[str]]) -> list[str]:
    return sorted({code for code, terms in lexicon.items() if any(_has(text, t) for t in terms)})


def _classify_snippet_type(text: str) -> str:
    if any(_has(text, m) for m in STORY_MARKERS):
        return "story"
    if any(_has(text, t) for terms in EMOTION_LEXICON.values() for t in terms):
        return "emotion"
    return "quote"


def extract_snippets(interviews: list[dict[str, Any]]) -> list[Snippet]:
    snippets: list[Snippet] = []
    for idx, entry in enumerate(interviews, 1):
        participant = entry.get("participant") or f"(unnamed-{idx})"
        role = entry.get("role") or "unknown"
        segment = entry.get("segment") or "unknown"
        for qa in entry.get("qa", []):
            answer = (qa.get("answer") or "").strip()
            if not answer:
                continue
            # Split long answers into sentences for finer-grained coding.
            sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", answer) if s.strip()]
            for sent in sentences:
                snippet = Snippet(
                    participant=participant,
                    role=role,
                    segment=segment,
                    text=sent,
                    snippet_type=_classify_snippet_type(sent),
                    pain_codes=_match_codes(sent, PAIN_LEXICON),
                    gain_codes=_match_codes(sent, GAIN_LEXICON),
                    emotion_codes=_match_codes(sent, EMOTION_LEXICON),
                )
                # Keep snippets that produced at least one code, are a story, or are emotional.
                if snippet.pain_codes or snippet.gain_codes or snippet.snippet_type in {"story", "emotion"}:
                    snippets.append(snippet)
    return snippets


# ---------------------------------------------------------------------------
# Theme clustering
# ---------------------------------------------------------------------------

THEME_HEADLINES = {
    "pain:manual": "Participants work around the product by hand",
    "pain:trust": "Participants say they do not trust what the system does",
    "pain:duplicate": "Participants hit duplicates or repeated records",
    "pain:slow": "Participants describe the work as slow or waiting on others",
    "pain:opaque": "Participants cannot see why the system did something",
    "pain:switching": "Participants leave the product for another tool mid-task",
    "gain:audit-trail": "Participants want a traceable record of decisions",
    "gain:speed": "Participants want the work to take less time",
    "gain:trust": "Participants want to be able to rely on the result",
    "gain:automation": "Participants want less manual effort",
}


def cluster_themes(snippets: list[Snippet], min_strength: int = 1) -> list[Theme]:
    buckets: dict[str, list[Snippet]] = defaultdict(list)
    for s in snippets:
        for c in s.pain_codes:
            buckets[f"pain:{c}"].append(s)
        for c in s.gain_codes:
            buckets[f"gain:{c}"].append(s)
    themes: list[Theme] = []
    for code, items in buckets.items():
        if len(items) < 2:
            # Need >=2 snippets to call it a theme candidate
            continue
        theme = Theme(
            headline=THEME_HEADLINES.get(code, f"Recurring signal: {code}"),
            code=code,
            snippets=items,
        )
        if theme.strength >= min_strength:
            themes.append(theme)
    # Strongest themes first
    themes.sort(key=lambda t: (-t.strength, -len(t.snippets)))
    return themes


# ---------------------------------------------------------------------------
# Opportunity tree
# ---------------------------------------------------------------------------

# Solution seeds are generic starting points (heuristic), not findings. Edit them in the trio session.
OPPORTUNITY_TEMPLATES = {
    "pain:manual": ("Customers cannot finish the job without a manual workaround", [
        "Remove the step the workaround replaces",
        "Do nothing (baseline comparison)",
    ]),
    "pain:trust": ("Customers cannot verify the system's output fast enough to rely on it", [
        "Show how each result was produced",
        "Let users confirm a sample before relying on the rest",
        "Do nothing (baseline comparison)",
    ]),
    "pain:duplicate": ("Customers have to find and fix duplicated or repeated records themselves", [
        "Detect and group duplicates before they are saved",
    ]),
    "pain:slow": ("Customers lose time to waiting and exception handling, not core work", [
        "Route exceptions to a queue instead of blocking the flow",
    ]),
    "pain:opaque": ("Customers cannot inspect why the system acted as it did", [
        "Add a per-result explanation: inputs, rule, time",
    ]),
    "pain:switching": ("Customers leave the product mid-task to reach a more controllable tool", [
        "Bring the capability they leave for into the product",
    ]),
    "gain:audit-trail": ("Customers want a defensible record of what happened and why", [
        "Offer an exportable activity record",
    ]),
    "gain:speed": ("Customers want to cut the time the job takes end to end", [
        "Remove the slowest manual checkpoint",
    ]),
    "gain:trust": ("Customers want to rely on results sooner", [
        "Give early, visible proof that results are correct",
    ]),
    "gain:automation": ("Customers want hands-off automation, not assisted automation", [
        "List and remove the mandatory manual checkpoints",
    ]),
}


def build_opportunities(themes: list[Theme]) -> list[Opportunity]:
    opps: list[Opportunity] = []
    seen_titles: set[str] = set()
    for theme in themes:
        template = OPPORTUNITY_TEMPLATES.get(theme.code)
        if not template:
            continue
        title, solutions = template
        if title in seen_titles:
            # Merge segment evidence rather than duplicating
            for opp in opps:
                if opp.title == title:
                    opp.evidence_themes.append(theme.code)
                    opp.affected_segments = sorted(set(opp.affected_segments + sorted({s.segment for s in theme.snippets})))
                    opp.strength = max(opp.strength, theme.strength)
            continue
        opps.append(Opportunity(
            title=title,
            evidence_themes=[theme.code],
            affected_segments=sorted({s.segment for s in theme.snippets}),
            strength=theme.strength,
            solutions=solutions,
        ))
        seen_titles.add(title)
    # Strongest opportunities first
    opps.sort(key=lambda o: -o.strength)
    return opps


# ---------------------------------------------------------------------------
# Follow-up questions
# ---------------------------------------------------------------------------

FOLLOWUP_TEMPLATES = {
    "pain:manual": [
        "Walk me through the last time you did this by hand. What triggered it?",
        "If that manual step disappeared tomorrow, what would you do differently?",
    ],
    "pain:trust": [
        "Tell me about the moment you decided to start trusting (or distrusting) the system.",
        "What would you need to see to trust a result the first time you saw it?",
    ],
    "pain:duplicate": [
        "Tell me about the last duplicate you encountered. How did you resolve it?",
        "What does a missed duplicate cost you today (time, risk)?",
    ],
    "pain:slow": [
        "If you only had to handle the clean cases, how long would it take?",
        "Where in the timeline are you waiting on something or someone else?",
    ],
    "pain:opaque": [
        "When a decision surprises you, what is the first thing you do to investigate?",
        "Describe the ideal explanation the system could give you for a single decision.",
    ],
    "pain:switching": [
        "Walk me through the last time you exported the data to a different tool. What were you trying to do?",
        "What does the external tool let you do that the in-product surface does not?",
    ],
    "gain:audit-trail": [
        "Who consumes the audit trail downstream? What do they need to see?",
        "Describe the last time you needed to prove what happened. What was missing?",
    ],
}


def build_followups(themes: list[Theme]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for theme in themes:
        if theme.strength >= 3:
            continue  # Strong themes do not need more evidence
        questions = FOLLOWUP_TEMPLATES.get(theme.code, [
            f"Tell me about the last time {theme.code.split(':')[-1]} came up for you.",
        ])
        out.append({
            "theme_code": theme.code,
            "headline": theme.headline,
            "current_strength": theme.strength,
            "prompted_by": theme.snippets[0].text,
            "prompted_by_participant": theme.snippets[0].participant,
            "participants_so_far": sorted(theme.participants),
            "questions": questions,
        })
    return out


# ---------------------------------------------------------------------------
# Input validation
# ---------------------------------------------------------------------------

class InputError(Exception):
    """Input cannot be synthesized (exit 2)."""


def validate(payload: Any) -> None:
    if not isinstance(payload, dict):
        raise InputError("top level must be a JSON object with an 'interviews' list")
    interviews = payload.get("interviews")
    if not isinstance(interviews, list) or not interviews:
        raise InputError("'interviews' must be a non-empty list (see assets/interview_input_template.json)")
    answers = 0
    for i, entry in enumerate(interviews, 1):
        if not isinstance(entry, dict):
            raise InputError(f"interviews[{i}] must be an object with participant, role, segment, qa")
        qa = entry.get("qa")
        if not isinstance(qa, list):
            raise InputError(f"interviews[{i}] has no 'qa' list")
        for j, pair in enumerate(qa, 1):
            if not isinstance(pair, dict):
                raise InputError(f"interviews[{i}].qa[{j}] must be an object with question and answer")
            ans = pair.get("answer")
            if ans is not None and not isinstance(ans, str):
                raise InputError(f"interviews[{i}].qa[{j}].answer must be text")
            if (ans or "").strip():
                answers += 1
    if answers == 0:
        raise InputError("no non-empty answers found in any interview")
    if not isinstance(payload.get("study", {}), dict):
        raise InputError("'study' must be an object")


# ---------------------------------------------------------------------------
# Findings (evidence gaps)
# ---------------------------------------------------------------------------

MIN_INTERVIEWS = 3  # heuristic from the skill's own guidance (3-20 interviews), not an external benchmark


def build_findings(payload, interviews, themes, opportunities, outcome_given) -> list[dict[str, str]]:
    f: list[dict[str, str]] = []
    if len(interviews) < MIN_INTERVIEWS:
        f.append({"rule": "sample-size (heuristic: 3+ interviews)",
                  "quote": f"{len(interviews)} interview(s) supplied",
                  "fix": f"Run {MIN_INTERVIEWS - len(interviews)} more interview(s) before treating any theme as a pattern."})
    if not outcome_given:
        f.append({"rule": "outcome-missing",
                  "quote": "study.outcome and --outcome are both empty",
                  "fix": "Set study.outcome (or pass --outcome \"<measurable outcome>\") so the tree has a root."})
    for i, e in enumerate(interviews, 1):
        for key in ("participant", "segment"):
            if not e.get(key):
                f.append({"rule": f"{key}-missing",
                          "quote": f"interviews[{i}] has no '{key}'",
                          "fix": f"Add \"{key}\" to interviews[{i}]; themes cannot be split by segment without it."})
    if not themes:
        f.append({"rule": "no-themes",
                  "quote": "no code reached 2 snippets",
                  "fix": "Check the answers are verbatim and long enough to code, or add interviews; do not invent themes."})
    for t in themes:
        if t.strength == 1:
            s0 = t.snippets[0]
            f.append({"rule": "theme-single-participant (need >=2 participants)",
                      "quote": f"{t.code}: \"{s0.text}\" ({s0.participant}; {len(t.snippets)} snippets, 1 participant)",
                      "fix": "Ask the next participants the follow-up questions for this theme; until a second participant says it, treat it as an anecdote."})
    weak = [o for o in opportunities if o.strength < 2]
    for o in weak:
        f.append({"rule": "opportunity-weak-evidence (need strength 2+)",
                  "quote": f"\"{o.title}\" rests on {', '.join(o.evidence_themes)} at strength {o.strength}/3",
                  "fix": "Keep it off the tree until a second participant supports it."})
    return f


def next_actions(findings, followups) -> list[str]:
    acts: list[str] = []
    if followups:
        top = followups[0]
        acts.append(f"Next interview: ask \"{top['questions'][0]}\" (theme {top['theme_code']}).")
    for fi in findings:
        if fi["rule"].startswith(("outcome", "sample-size")):
            acts.append(fi["fix"])
    if not acts and findings:
        acts.append(findings[0]["fix"])
    return acts[:3]


# ---------------------------------------------------------------------------
# Synthesis pipeline
# ---------------------------------------------------------------------------

def synthesize(payload: dict[str, Any], min_strength: int = 1, outcome_override: str | None = None,
               demo: bool = False) -> dict[str, Any]:
    validate(payload)
    study = payload.get("study", {})
    outcome_given = bool(outcome_override or study.get("outcome"))
    outcome = outcome_override or study.get("outcome") or "(outcome not set)"
    interviews = payload["interviews"]
    snippets = extract_snippets(interviews)
    all_themes = cluster_themes(snippets, min_strength=1)
    themes = [t for t in all_themes if t.strength >= min_strength]
    opportunities = build_opportunities(themes)
    followups = build_followups(themes)
    findings = build_findings(payload, interviews, themes, opportunities, outcome_given)
    n_answers = sum(1 for e in interviews for q in e.get("qa", []) if (q.get("answer") or "").strip())
    verdict = "PASS: no evidence gaps" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"

    def shared(s):  # one sentence counted under several themes is one quote, not several sources
        return sum(s in o.snippets for o in themes) > 1

    return {
        "schema": SCHEMA,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "verdict": verdict,
        "demo": demo,
        "data": {
            "study": study,
            "outcome": outcome,
            "stats": {
                "interview_count": len(interviews),
                "answer_count": n_answers,
                "snippet_count": len(snippets),
                "theme_count": len(themes),
                "opportunity_count": len(opportunities),
                "themes_dropped_by_min_strength": len(all_themes) - len(themes),
            },
            "themes": [
                {
                    "headline": t.headline,
                    "code": t.code,
                    "strength": t.strength,
                    "participant_count": len(t.participants),
                    "segments": sorted({s.segment for s in t.snippets}),
                    "shared_snippet_count": sum(1 for s in t.snippets if shared(s)),
                    "snippets": [dict(asdict(s), shared=shared(s)) for s in t.snippets],
                }
                for t in themes
            ],
            "opportunities": [asdict(o) for o in opportunities],
            "followups": followups,
            "findings": findings,
            "next_actions": next_actions(findings, followups),
        },
    }


# ---------------------------------------------------------------------------
# Renderers
# ---------------------------------------------------------------------------

def _title(data):
    return data["study"].get("title", "Untitled study")


def _banner(result):
    return "DEMO DATA: built-in fixture, not your interviews\n\n" if result.get("demo") else ""


def render_json(result: dict[str, Any]) -> str:
    return json.dumps(result, indent=2)


def render_markdown(result: dict[str, Any]) -> str:
    data = result["data"]
    lines: list[str] = []
    if result.get("demo"):
        lines.append("DEMO DATA: built-in fixture, not your interviews")
        lines.append("")
    lines.append(f"# Interview Synthesis: {_title(data)}")
    lines.append("")
    lines.append(f"**Verdict:** {result['verdict']}")
    lines.append(f"**Outcome:** {data['outcome']}")
    lines.append(f"**Generated:** {result['generated_at']}")
    stats = data["stats"]
    lines.append(f"**Read:** {stats['interview_count']} interviews, {stats['answer_count']} answers, "
                 f"{stats['snippet_count']} coded snippets; {stats['theme_count']} themes, "
                 f"{stats['opportunity_count']} opportunities")
    lines.append("")
    lines.append("## Findings")
    if not data["findings"]:
        lines.append("_None: every theme has 2+ participants and the study has an outcome._")
    for i, fi in enumerate(data["findings"], 1):
        lines.append(f"{i}. **{fi['rule']}** -- {fi['quote']}")
        lines.append(f"   Fix: {fi['fix']}")
    lines.append("")
    lines.append("## Themes")
    if not data["themes"]:
        lines.append("_No themes met the evidence threshold. Lower `--min-strength` or add interviews._")
    for t in data["themes"]:
        lines.append("")
        lines.append(f"### {t['headline']}")
        lines.append(f"- Code: `{t['code']}`")
        shared = f", {t['shared_snippet_count']} shared with another theme" if t["shared_snippet_count"] else ""
        n = t["participant_count"]
        lines.append(f"- Strength: {t['strength']}/3 ({n} participant{'s' if n != 1 else ''}, "
                     f"{len(t['snippets'])} snippets{shared}; segments: {', '.join(t['segments'])})")
        lines.append("- Evidence:")
        for s in t["snippets"][:5]:
            mark = " [shared]" if s.get("shared") else ""
            lines.append(f"  - _\"{s['text']}\"_ -- {s['participant']} ({s['role']}){mark}")
    lines.append("")
    lines.append("## Opportunity Solution Tree")
    lines.append("")
    lines.append("```mermaid")
    lines.append(render_mermaid_tree(data))
    lines.append("```")
    lines.append("")
    lines.append("### Opportunity detail")
    for i, opp in enumerate(data["opportunities"], 1):
        lines.append("")
        lines.append(f"#### Opportunity {i}: {opp['title']}")
        lines.append(f"- Strength: {opp['strength']}/3")
        lines.append(f"- Evidence themes: {', '.join(opp['evidence_themes'])}")
        lines.append(f"- Affected segments: {', '.join(opp['affected_segments'])}")
        lines.append("- Candidate solutions (generic seeds, edit them):")
        for s in opp["solutions"]:
            lines.append(f"  - {s}")
    lines.append("")
    lines.append("## Follow-up Questions for Next Round")
    if not data["followups"]:
        lines.append("_No theme is below strength 3, so no follow-ups were generated._")
    for f in data["followups"]:
        lines.append("")
        lines.append(f"### {f['headline']} (current strength {f['current_strength']}/3)")
        lines.append(f"- Prompted by: _\"{f['prompted_by']}\"_ -- {f['prompted_by_participant']}")
        for q in f["questions"]:
            lines.append(f"- {q}")
    lines.append("")
    if data["next_actions"]:
        lines.append("## Next actions")
        for i, a in enumerate(data["next_actions"], 1):
            lines.append(f"{i}. {a}")
        lines.append("")
    lines.append(result["verdict"])
    lines.append("")
    return "\n".join(lines)


def render_mermaid_tree(data: dict[str, Any]) -> str:
    def esc(t):
        return t.replace('"', "'")
    lines = ["graph LR", f"  O[\"Outcome: {esc(data['outcome'])}\"]"]
    for oi, opp in enumerate(data["opportunities"], 1):
        lines.append(f"  Op{oi}[\"{esc(opp['title'])}\"]")
        lines.append(f"  O --> Op{oi}")
        for si, sol in enumerate(opp["solutions"], 1):
            lines.append(f"  S{oi}_{si}[\"{esc(sol)}\"]")
            lines.append(f"  Op{oi} --> S{oi}_{si}")
    return "\n".join(lines)


def render_mermaid(result: dict[str, Any]) -> str:
    return _banner(result).replace("\n\n", "\n") + "```mermaid\n" + render_mermaid_tree(result["data"]) + "\n```"


def render_confluence(result: dict[str, Any]) -> str:
    data = result["data"]
    parts: list[str] = []
    if result.get("demo"):
        parts.append("<p><strong>DEMO DATA</strong>: built-in fixture, not your interviews</p>")
    parts.append(f"<h1>Interview Synthesis: {_title(data)}</h1>")
    parts.append(f"<p><strong>{result['verdict']}</strong></p>")
    parts.append(f"<p><strong>Outcome:</strong> {data['outcome']}</p>")
    parts.append("<h2>Themes</h2>")
    for t in data["themes"]:
        parts.append(f"<h3>{t['headline']}</h3>")
        parts.append(f"<p>Code: <code>{t['code']}</code> -- Strength {t['strength']}/3 -- "
                     f"{t['participant_count']} participants -- {len(t['snippets'])} snippets</p>")
        parts.append("<ul>")
        for s in t["snippets"][:5]:
            parts.append(f"<li><em>\"{s['text']}\"</em> -- {s['participant']} ({s['role']})</li>")
        parts.append("</ul>")
    parts.append("<h2>Opportunity Solution Tree</h2>")
    parts.append("<ul>")
    parts.append(f"<li><strong>Outcome:</strong> {data['outcome']}<ul>")
    for opp in data["opportunities"]:
        parts.append(f"<li><strong>Opportunity:</strong> {opp['title']}<ul>")
        for sol in opp["solutions"]:
            parts.append(f"<li>{sol}</li>")
        parts.append("</ul></li>")
    parts.append("</ul></li>")
    parts.append("</ul>")
    parts.append("<h2>Follow-up Questions</h2>")
    parts.append("<ul>")
    for f in data["followups"]:
        parts.append(f"<li><strong>{f['headline']}</strong> (strength {f['current_strength']}/3)<ul>")
        for q in f["questions"]:
            parts.append(f"<li>{q}</li>")
        parts.append("</ul></li>")
    parts.append("</ul>")
    return "\n".join(parts)


def render_notion(result: dict[str, Any]) -> str:
    callout = ("> [!NOTE]\n"
               f"> interview_synthesizer -- schema {result['schema']}\n\n")
    return callout + render_markdown(result)


def render_linear(result: dict[str, Any]) -> str:
    data = result["data"]
    lines: list[str] = []
    if result.get("demo"):
        lines.append("DEMO DATA: built-in fixture, not your interviews")
    lines.append(f"## Interview Synthesis -- {_title(data)}")
    lines.append(f"**Outcome:** {data['outcome']}")
    lines.append("")
    lines.append("**Top opportunities (priority = evidence strength):**")
    for i, opp in enumerate(data["opportunities"][:5], 1):
        label = {3: "High", 2: "Medium"}.get(opp["strength"], "Low")
        lines.append(f"{i}. [{label}] {opp['title']}")
    lines.append("")
    lines.append("**Suggested next experiments (one issue each):**")
    for opp in data["opportunities"][:3]:
        if opp["solutions"]:
            lines.append(f"- [ ] {opp['solutions'][0]}")
    return "\n".join(lines)


RENDERERS = {
    "text": render_markdown,
    "json": render_json,
    "markdown": render_markdown,
    "mermaid": render_mermaid,
    "confluence": render_confluence,
    "notion": render_notion,
    "linear": render_linear,
}


# ---------------------------------------------------------------------------
# Demo fixture (only behind --demo, labelled DEMO DATA)
# ---------------------------------------------------------------------------

DEMO_PAYLOAD = {
    "study": {"title": "DEMO DATA - finance close discovery",
              "outcome": "Reduce time-to-close from 14 days to 5 days", "round": 1},
    "interviews": [
        {"participant": "P1", "role": "Senior Finance Lead", "segment": "enterprise",
         "qa": [{"question": "Walk me through your last close.",
                 "answer": "Last Wednesday I pulled the bank feed. Two transactions came in as duplicates, so I spent four hours to re-key the ledger manually. The automation flagged a conflict but did not tell me which rule produced the match."}]},
        {"participant": "P2", "role": "Controller", "segment": "mid-market",
         "qa": [{"question": "How do you verify automated matches?",
                 "answer": "I check every single one for the first three weeks. I do not trust it. I cannot see why it made each decision."}]},
        {"participant": "P3", "role": "AP Specialist", "segment": "enterprise",
         "qa": [{"question": "Tell me about a smooth close.",
                 "answer": "Last quarter took 6 days. The slow part is always reconciling duplicates when rules change underneath us. I usually export to Excel and rebuild."}]},
    ],
}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Synthesize customer interview transcripts into themes, an opportunity tree, and follow-up questions. "
                    "Exit 0 no evidence gaps, 1 evidence gaps, 2 unusable input.",
    )
    parser.add_argument("input_pos", nargs="?", metavar="INPUT", help="Interview JSON file (same as --input)")
    parser.add_argument("--input", help="Path to interview JSON file (see assets/interview_input_template.json)")
    parser.add_argument("--format", choices=sorted(RENDERERS.keys()), default="text",
                        help="Output format (default: text, which is markdown)")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    parser.add_argument("--output", help="Output file path (default: stdout)")
    parser.add_argument("--outcome", help="Override the outcome label at the top of the tree")
    parser.add_argument("--min-strength", type=int, default=1, choices=[1, 2, 3],
                        help="Drop themes below this evidence strength (default: 1)")
    parser.add_argument("--demo", action="store_true", help="Run on a built-in fixture, labelled DEMO DATA")
    args = parser.parse_args(argv)

    path = args.input or args.input_pos
    if not args.demo and not path:
        print("error: pass an input file (or --demo)", file=sys.stderr)
        return 2
    fmt = "json" if args.json else args.format

    if args.demo:
        payload = DEMO_PAYLOAD
    else:
        try:
            with open(path, "r", encoding="utf-8") as f:
                payload = json.load(f)
        except FileNotFoundError:
            print(f"error: input file not found: {path}", file=sys.stderr)
            return 2
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            print(f"error: {path} is not valid JSON: {e}", file=sys.stderr)
            return 2

    try:
        result = synthesize(payload, min_strength=args.min_strength, outcome_override=args.outcome, demo=args.demo)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    rendered = RENDERERS[fmt](result)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(rendered)
            if not rendered.endswith("\n"):
                f.write("\n")
        print(f"{result['verdict']} (wrote {args.output})")
    else:
        print(rendered)

    return 1 if result["data"]["findings"] else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        print(f"error: bad input ({type(exc).__name__}): {exc}", file=sys.stderr)
        sys.exit(2)
