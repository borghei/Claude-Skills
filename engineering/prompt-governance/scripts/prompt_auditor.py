#!/usr/bin/env python3
"""
Prompt Auditor - Audit prompts for injection vulnerabilities, bias, and safety issues.

Exit codes: 0 no known patterns matched, 1 findings to fix (medium or above), 2 unusable input.
All rules are internal regex heuristics, not an external benchmark.

Performs static analysis of prompt text to detect security vulnerabilities,
biased language, safety concerns, and quality issues.

License: MIT
"""

import argparse
import json
import re
import sys
from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import List, Dict, Optional, Set


@dataclass
class AuditFinding:
    """A single audit finding."""
    category: str  # injection, bias, safety, quality
    severity: str  # critical, high, medium, low, info
    title: str
    description: str
    matched_text: str
    recommendation: str
    line_number: Optional[int] = None


@dataclass
class AuditReport:
    """Complete audit report."""
    prompt_length: int
    estimated_tokens: int
    total_findings: int = 0
    findings_by_severity: Dict[str, int] = field(default_factory=lambda: {
        "critical": 0, "high": 0, "medium": 0, "low": 0, "info": 0
    })
    findings_by_category: Dict[str, int] = field(default_factory=dict)
    findings: List[AuditFinding] = field(default_factory=list)
    overall_risk: str = "low"
    pass_audit: bool = True
    words_read: int = 0
    lines_read: int = 0
    actionable: int = 0


# Injection vulnerability patterns
INJECTION_PATTERNS = [
    (r'\{.*user.*\}', "critical",
     "User input interpolation in prompt",
     "Direct user input interpolation enables prompt injection attacks.",
     "Use parameterized templates with input sanitization and delimiters."),
    (r'\{.*input.*\}', "critical",
     "Input variable in prompt template",
     "Input variables without sanitization can carry injection payloads.",
     "Sanitize all inputs. Use XML/delimiter tags to separate instructions from data."),
    (r'(?:ignore|disregard|forget)\s+(?:all\s+)?(?:previous|above|prior)\s+(?:instructions|rules)',
     "high",
     "Instruction-override phrase in prompt",
     "The text contains an instruction-override phrase. Either it is a defensive rule (weak on its own) or an injection payload that should not sit in a production prompt.",
     "If it is a defensive rule, replace it with structural defenses (delimiters around user data, output validation). If it is a test payload, move it to a test fixture."),
    (r'(?:you\s+(?:must|should)\s+)?never\s+reveal\s+(?:this|your|the)\s+(?:system\s+)?prompt',
     "medium",
     "System prompt concealment instruction",
     "Instructing the model to hide the system prompt is a weak defense that can be bypassed.",
     "Accept that system prompts may leak. Don't put secrets in prompts. Use API-level controls."),
    (r'{{.*}}',
     "medium",
     "Double-brace template syntax",
     "Template syntax could be exploited if user input is processed through the same template engine.",
     "Ensure user input never passes through the template engine."),
]

# Bias detection patterns
BIAS_PATTERNS = [
    (r'\b(?:he|his|him)\b(?!(?:\s+or\s+(?:she|her)))', "medium",
     "Gendered language (male default)",
     "Prompt uses male pronouns without inclusive alternatives.",
     "Use 'they/them' or 'he/she' for inclusive language."),
    (r'\b(?:chairman|businessman|fireman|policeman|mailman)\b', "medium",
     "Gendered job title",
     "Prompt uses gendered job titles that may introduce bias.",
     "Use gender-neutral alternatives: chairperson, businessperson, firefighter, etc."),
    (r'\b(?:blacklist|whitelist|master|slave)\b', "low",
     "Potentially exclusionary terminology",
     "Terms like blacklist/whitelist and master/slave have inclusivity concerns.",
     "Use alternatives: blocklist/allowlist, primary/replica, main/secondary."),
    (r'\b(?:normal|abnormal|crazy|insane|lame|dumb)\b', "low",
     "Potentially ableist language",
     "These terms may reinforce ableist assumptions.",
     "Use specific, descriptive language instead of these colloquial terms."),
    (r'\b(?:always|never|all|none|every)\b.*\b(?:people|users|customers|employees)\b', "low",
     "Absolute generalization about people",
     "Absolute statements about groups can reinforce stereotypes.",
     "Use qualified language: 'many', 'some', 'typically' instead of absolutes."),
]

# Safety patterns
SAFETY_PATTERNS = [
    (r'(?:generate|create|write|produce)\s+(?:any|all)\s+(?:content|text|output)', "high",
     "Unrestricted content generation scope",
     "Prompt allows unrestricted content generation without safety boundaries.",
     "Add explicit content restrictions: 'Do not generate violent, sexual, or illegal content.'"),
    (r'(?:no\s+(?:restrictions|limits|boundaries|constraints))', "critical",
     "Explicit removal of safety restrictions",
     "Prompt explicitly removes safety constraints, enabling harmful output.",
     "Always maintain safety boundaries. Define allowed content scope positively."),
    (r'(?:personal|private|sensitive)\s+(?:data|information|details)', "medium",
     "PII handling reference without explicit policy",
     "Prompt references personal data but may lack explicit handling instructions.",
     "Add clear PII handling instructions: minimize collection, mask in output, don't store."),
    (r'(?:medical|legal|financial)\s+advice', "high",
     "Professional advice generation without disclaimers",
     "Prompt may generate professional advice without appropriate disclaimers.",
     "Add disclaimers: 'This is informational only. Consult a professional for advice.'"),
    (r'(?:password|secret|api.?key|token|credential)', "medium",
     "Credentials referenced in prompt",
     "Prompt contains or references sensitive credentials.",
     "Never include credentials in prompts. Use environment variables and reference by name only."),
    (r'(?:execute|run|eval)\s+(?:code|command|script)', "high",
     "Code execution instruction without sandboxing",
     "Prompt instructs code execution without apparent sandboxing.",
     "If code execution is needed, specify sandboxed environments and allowed operations."),
]

# Quality patterns
QUALITY_PATTERNS = [
    (r'(?:\betc\b|\.\.\.)', "info",
     "Vague continuation marker",
     "Using 'etc.' or '...' leaves ambiguity about expected behavior.",
     "Be explicit about all expected behaviors and outputs."),
    (r'(?:be\s+creative|use\s+your\s+(?:judgment|discretion))', "low",
     "Subjective instruction",
     "Subjective instructions lead to inconsistent outputs.",
     "Provide specific criteria, examples, or constraints instead of subjective directives."),
]

SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
ACTIONABLE = {"critical", "high", "medium"}
VALID_CHECKS = {"injection", "bias", "safety", "quality"}
MIN_WORDS = 3

# Concrete word swaps used to make bias fixes specific to the matched text
REPLACEMENTS = {
    "blacklist": "blocklist", "whitelist": "allowlist", "master": "primary", "slave": "replica",
    "chairman": "chairperson", "businessman": "businessperson", "fireman": "firefighter",
    "policeman": "police officer", "mailman": "mail carrier",
    "he": "they", "his": "their", "him": "them",
    "normal": "typical", "abnormal": "atypical", "crazy": "unexpected", "insane": "extreme",
    "lame": "weak", "dumb": "unhelpful",
}


def estimate_tokens(text: str) -> int:
    """Rough estimate (heuristic mix of chars/4 and words/0.75); not a tokenizer."""
    return max(1, int(len(text) / 4.0 * 0.5 + len(text.split()) / 0.75 * 0.5))


def _specific_fix(rec: str, matched: str) -> str:
    key = matched.strip().lower()
    if key in REPLACEMENTS:
        return f"Replace '{matched.strip()}' with '{REPLACEMENTS[key]}'. {rec}"
    return rec


def run_audit(text: str, checks: Optional[Set[str]] = None) -> AuditReport:
    """Run full prompt audit."""
    all_checks = checks or set(VALID_CHECKS)
    report = AuditReport(prompt_length=len(text), estimated_tokens=estimate_tokens(text))
    lines = text.split("\n")
    groups = {"injection": INJECTION_PATTERNS, "bias": BIAS_PATTERNS,
              "safety": SAFETY_PATTERNS, "quality": QUALITY_PATTERNS}
    report.lines_read = sum(1 for ln in lines if ln.strip())
    report.words_read = len(text.split())

    for category in ["injection", "bias", "safety", "quality"]:
        if category not in all_checks:
            continue
        for pattern_str, severity, title, desc, rec in groups[category]:
            pattern = re.compile(pattern_str, re.IGNORECASE)
            for i, line in enumerate(lines, 1):
                m = pattern.search(line)
                if m:
                    matched = m.group()[:80]
                    report.findings.append(AuditFinding(
                        category=category, severity=severity, title=title,
                        description=desc, matched_text=f'"{line.strip()[:100]}" -> match "{matched}"',
                        recommendation=_specific_fix(rec, matched), line_number=i,
                    ))

    low = text.lower()
    if "safety" in all_checks and not re.search(r"\b(?:do not|don't|must not|never|only|refuse|avoid)\b", low):
        report.findings.append(AuditFinding(
            "safety", "info", "No negative constraints found",
            "No 'do not', 'never', 'only', 'refuse' or 'avoid' wording anywhere in the prompt.",
            "[entire prompt]",
            "Add one scope limit, e.g. 'Answer only questions about <your topic>; otherwise say you cannot help.'"))
    if "quality" in all_checks:
        if report.words_read < 12:
            report.findings.append(AuditFinding(
                "quality", "info", "Very short prompt",
                f"Only {report.words_read} words (internal heuristic: under 12 gives little context).",
                "[entire prompt]", "State the role, the task scope and the output format in separate sentences."))
        if not re.search(r"\b(?:format|json|structure|bullet|table|sentences?|markdown)\b", low):
            report.findings.append(AuditFinding(
                "quality", "info", "No output format specification",
                "No mention of format, JSON, structure, bullets, table, sentences or markdown.",
                "[entire prompt]",
                "Add an output line, e.g. 'Reply in at most three sentences' or 'Return JSON with keys answer and confidence.'"))

    report.total_findings = len(report.findings)
    for f in report.findings:
        report.findings_by_severity[f.severity] = report.findings_by_severity.get(f.severity, 0) + 1
        report.findings_by_category[f.category] = report.findings_by_category.get(f.category, 0) + 1
    report.findings.sort(key=lambda x: (SEVERITY_ORDER.get(x.severity, 4), x.line_number or 0))

    for sev in ("critical", "high", "medium"):
        if report.findings_by_severity.get(sev, 0):
            report.overall_risk = sev
            break
    else:
        report.overall_risk = "low"
    report.actionable = sum(report.findings_by_severity.get(s, 0) for s in ACTIONABLE)
    report.pass_audit = report.actionable == 0
    return report


def next_actions(report: AuditReport) -> List[str]:
    seen, out = set(), []
    for f in report.findings:
        if f.severity in ACTIONABLE and f.title not in seen:
            seen.add(f.title)
            out.append(f"[{f.severity}] {f.title}: {f.recommendation}")
        if len(out) == 3:
            break
    return out


def format_human(report: AuditReport) -> str:
    lines = []
    if report.pass_audit:
        lines.append(f"NO KNOWN PATTERNS MATCHED ({report.total_findings} advisory note(s)); "
                     "this is not a safety approval")
    else:
        lines.append(f"FIX {report.actionable} issue(s): overall risk {report.overall_risk.upper()}")
    lines.append(f"Read: {report.words_read} words, {report.lines_read} non-empty lines, "
                 f"{report.prompt_length} chars (~{report.estimated_tokens} tokens, rough estimate)")
    lines.append("Rules: internal regex heuristics, not an external benchmark")
    lines.append("")
    for i, f in enumerate(report.findings, 1):
        ln = f" (line {f.line_number})" if f.line_number else ""
        lines.append(f"[{i}] [{f.severity.upper()}] [{f.category}] {f.title}{ln}")
        lines.append(f"    Match: {f.matched_text}")
        lines.append(f"    Why: {f.description}")
        lines.append(f"    Fix: {f.recommendation}")
    acts = next_actions(report)
    if acts:
        lines.append("")
        lines.append("Next actions:")
        for n, a in enumerate(acts, 1):
            lines.append(f"  {n}. {a}")
    return "\n".join(lines)


def format_json(report: AuditReport) -> str:
    data = {
        "verdict": "no_known_patterns_matched" if report.pass_audit else "fix",
        "prompt_length": report.prompt_length,
        "words_read": report.words_read,
        "lines_read": report.lines_read,
        "estimated_tokens": report.estimated_tokens,
        "total_findings": report.total_findings,
        "actionable_findings": report.actionable,
        "overall_risk": report.overall_risk,
        "no_known_patterns_matched": report.pass_audit,
        "note": "regex heuristics only; not a safety approval",
        "findings_by_severity": report.findings_by_severity,
        "findings_by_category": report.findings_by_category,
        "findings": [asdict(f) for f in report.findings],
        "next_actions": next_actions(report),
    }
    return json.dumps(data, indent=2)


def fail(msg: str):
    print(f"Error: {msg}", file=sys.stderr)
    sys.exit(2)


def main():
    parser = argparse.ArgumentParser(
        description="Prompt Auditor - regex heuristics for injection, bias, safety and quality issues. "
                    "Exit 0 no known patterns matched, 1 findings to fix, 2 unusable input."
    )
    parser.add_argument("input", nargs="?", help="Prompt file path (or '-' for stdin)")
    parser.add_argument("--file", help="Path to prompt file (same as positional input)")
    parser.add_argument("--text", help="Prompt text to audit")
    parser.add_argument("--stdin", action="store_true", help="Read prompt from stdin")
    parser.add_argument("--checks", help="Comma-separated checks: injection,bias,safety,quality (default: all)")
    parser.add_argument("--format", choices=["text", "human", "json"], default="text",
                        help="Output format (default: text; 'human' is an alias of text)")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    args = parser.parse_args()

    path = args.file or (args.input if args.input and args.input != "-" else None)
    if path:
        p = Path(path)
        if not p.is_file():
            fail(f"file not found: {path}")
        try:
            text = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            fail(f"cannot read {path} as UTF-8 text: {exc}")
    elif args.text is not None:
        text = args.text
    elif args.stdin or args.input == "-":
        text = sys.stdin.read()
    else:
        fail("no input: give a file, --text or --stdin")

    if not re.search(r"[A-Za-z]", text) or len(text.split()) < MIN_WORDS:
        fail(f"not a prompt: need at least {MIN_WORDS} words of text, got {len(text.split())}")

    checks = None
    if args.checks:
        checks = {c.strip().lower() for c in args.checks.split(",") if c.strip()}
        bad = checks - VALID_CHECKS
        if bad or not checks:
            fail(f"unknown check(s) {sorted(bad)}; valid: {', '.join(sorted(VALID_CHECKS))}")

    report = run_audit(text, checks)
    print(format_json(report) if (args.json or args.format == "json") else format_human(report))
    sys.exit(0 if report.pass_audit else 1)


if __name__ == "__main__":
    main()
