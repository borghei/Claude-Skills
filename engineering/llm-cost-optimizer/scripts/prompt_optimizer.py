#!/usr/bin/env python3
"""
Prompt Optimizer - Analyze prompts for token reduction opportunities.

Identifies verbose patterns, redundancies, and optimization opportunities
in LLM prompts to reduce token usage while preserving intent.

License: MIT
"""

import argparse
import json
import math
import re
import sys
from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import List, Dict, Optional, Tuple


@dataclass
class Optimization:
    """A single optimization opportunity."""
    category: str
    description: str
    original_text: str
    suggested_text: str
    token_savings_estimate: int
    line_number: Optional[int] = None
    confidence: str = "medium"  # high, medium, low


@dataclass
class OptimizationReport:
    """Full optimization analysis."""
    original_tokens: int
    optimized_tokens_estimate: int
    reduction_pct: float
    optimizations: List[Optimization] = field(default_factory=list)
    summary: Dict[str, int] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)


# Filler phrases that can be removed without changing meaning
FILLER_PHRASES = [
    (r'\bplease\s+', '', "Remove 'please' - politeness words add tokens without changing behaviour (heuristic)"),
    (r'\bkindly\s+', '', "Remove 'kindly'"),
    (r'\bbasically\b\s*,?\s*', '', "Remove filler word 'basically'"),
    (r'\bactually\b\s*,?\s*', '', "Remove filler word 'actually'"),
    (r'\bessentially\b\s*,?\s*', '', "Remove filler word 'essentially'"),
    (r'\bliterally\b\s*,?\s*', '', "Remove filler word 'literally'"),
    (r'\bhonestly\b\s*,?\s*', '', "Remove filler word 'honestly'"),
    (r'\bobviously\b\s*,?\s*', '', "Remove filler word 'obviously'"),
    (r'\bclearly\b\s*,?\s*', '', "Remove filler word 'clearly'"),
    (r'\bsimply\b\s*,?\s*', '', "Remove filler word 'simply'"),
    (r'\bjust\b\s+', '', "Remove filler word 'just'"),
    (r'\breally\b\s*', '', "Remove filler word 'really'"),
    (r'\bvery\b\s+', '', "Remove filler word 'very'"),
    (r'\bin order to\b', 'to', "Simplify 'in order to' -> 'to'"),
    (r'\bdue to the fact that\b', 'because', "Simplify verbose conjunction"),
    (r'\bat this point in time\b', 'now', "Simplify verbose phrase"),
    (r'\bin the event that\b', 'if', "Simplify 'in the event that' -> 'if'"),
    (r'\bfor the purpose of\b', 'to', "Simplify verbose phrase"),
    (r'\bwith regard to\b', 'about', "Simplify 'with regard to' -> 'about'"),
    (r'\bin light of\b', 'given', "Simplify verbose phrase"),
    (r'\bit is important to note that\b', '', "Remove unnecessary preamble"),
    (r'\bI would like you to\b', '', "Remove unnecessary preamble"),
    (r'\bcould you please\b', '', "Remove unnecessary politeness"),
    (r'\bI want you to\b', '', "Remove unnecessary preamble"),
    (r'\bmake sure to\b', '', "Simplify - the instruction itself implies this"),
    (r'\bensure that you\b', '', "Remove unnecessary emphasis"),
]

# Redundant-instruction patterns: (regex, replacement, advice). The replacement is applied to the
# matched text to build the rewritten line shown as the fix; "" deletes the match.
def _role(m):
    art = "an" if m.group(3)[0].lower() in "aeiou" else "a"
    return f"{m.group(1)} {art} {m.group(3)}"


def _shout(m):
    return m.group(0).lower()


REDUNDANT_PATTERNS = [
    (r'(?:be|try to be)\s+(?:as\s+)?(?:concise|brief|short)\s+(?:as\s+possible|and\s+clear)',
     "", "Conciseness instruction: set a max-output-tokens limit and show the target length in an example instead"),
    (r'(?:do not|don\'t)\s+(?:make up|hallucinate|fabricate)\s+(?:information|data|facts)',
     "", "Generic honesty instruction: replace with the concrete rule, e.g. 'answer only from the document; say \"not stated\" otherwise'"),
    (r'\b(you are|act as)\s+(a|an)\s+(?:helpful|expert|professional|skilled)\s+(\w+)',
     _role, "Role preamble: the adjective adds tokens but no behaviour; name the role and the task"),
    (r'(?:remember|keep in mind|note)\s+that\s+you\s+',
     "you ", "Meta-instruction: state the requirement directly"),
    (r'(?:the following|below)\s+(?:is|are)\s+(?:the|a)\s+',
     "", "Verbose lead-in: present the content under a label instead"),
    (r'[^.\n]*(?:(?:think|reason|work)\s+(?:it\s+)?(?:through\s+)?step[- ]by[- ]step|let\'?s think|chain[- ]of[- ]thought)[^.\n]*\.?',
     "", "Reasoning scaffold: delete it and use the model's reasoning-effort / thinking setting if you need more reasoning"),
    (r'(?-i:\b(?:MUST|NEVER|ALWAYS|CRITICAL|IMPORTANT)\b)',
     _shout, "All-caps emphasis: state the rule in lower case with its reason; shouting causes over-triggering"),
]


def estimate_tokens(text: str) -> int:
    """Quick token estimation."""
    if not text:
        return 0
    chars = len(text)
    words = len(text.split())
    return max(1, int((chars / 4.0 * 0.4) + (words / 0.75 * 0.4) + (len(re.findall(r'\w+|[^\w\s]', text)) * 0.85 * 0.2)))


def find_repeated_content(text: str) -> List[Optimization]:
    """Find repeated phrases and sentences."""
    optimizations = []
    sentences = re.split(r'[.!?]\s+', text)
    seen = {}

    for i, sent in enumerate(sentences):
        normalized = sent.strip().lower()
        if len(normalized) < 20:
            continue
        if normalized in seen:
            tokens_saved = estimate_tokens(sent)
            optimizations.append(Optimization(
                category="repetition",
                description="Sentence repeated (an earlier copy exists): keep one",
                original_text=sent.strip()[:80],
                suggested_text="[delete the repeated sentence]",
                token_savings_estimate=tokens_saved,
                confidence="high",
            ))
        else:
            seen[normalized] = i

    # Find repeated phrases (3+ words, appearing 3+ times)
    words = text.split()
    for n in range(7, 2, -1):
        phrase_counts: Dict[str, int] = {}
        for i in range(len(words) - n + 1):
            phrase = " ".join(words[i:i+n]).lower()
            phrase_counts[phrase] = phrase_counts.get(phrase, 0) + 1

        for phrase, count in phrase_counts.items():
            if count >= 3 and len(phrase) > 15 and not any(
                    phrase in o.original_text and o.description.startswith("Phrase repeated") for o in optimizations):
                tokens_saved = estimate_tokens(phrase) * (count - 1)
                optimizations.append(Optimization(
                    category="repetition",
                    description=f"Phrase repeated {count} times",
                    original_text=phrase[:80],
                    suggested_text=f"Define once near the top, then refer to it by name ({count-1} copies removed)",
                    token_savings_estimate=tokens_saved,
                    confidence="medium",
                ))

    return optimizations


def find_filler_optimizations(text: str) -> List[Optimization]:
    """Find filler words and verbose phrases."""
    optimizations = []
    lines = text.split("\n")

    for filler_pattern, replacement, desc in FILLER_PHRASES:
        for i, line in enumerate(lines, 1):
            matches = list(re.finditer(filler_pattern, line, re.IGNORECASE))
            for match in matches:
                original = match.group()
                tokens_saved = max(1, estimate_tokens(original) - estimate_tokens(replacement))
                optimizations.append(Optimization(
                    category="filler",
                    description=desc,
                    original_text=original.strip(),
                    suggested_text=replacement if replacement else "[remove]",
                    token_savings_estimate=tokens_saved,
                    line_number=i,
                    confidence="high",
                ))

    return optimizations


def find_redundant_instructions(text: str) -> List[Optimization]:
    """Find redundant or unnecessary instructions; the fix is the rewritten line."""
    optimizations = []
    lines = text.split("\n")
    for pattern, repl, desc in REDUNDANT_PATTERNS:
        for i, line in enumerate(lines, 1):
            if not re.search(pattern, line, re.IGNORECASE):
                continue
            flags = 0 if pattern.startswith("(?-i:") else re.IGNORECASE
            fixed = re.sub(pattern, repl, line, flags=flags)
            fixed = re.sub(r"\s{2,}", " ", fixed).strip()
            if fixed and fixed[0].islower():
                fixed = fixed[0].upper() + fixed[1:]
            optimizations.append(Optimization(
                category="redundant", description=desc,
                original_text=line.strip()[:120],
                suggested_text=fixed or "[delete this line]",
                token_savings_estimate=max(0, estimate_tokens(line) - estimate_tokens(fixed)),
                line_number=i, confidence="medium"))
    return optimizations


def find_formatting_optimizations(text: str) -> List[Optimization]:
    """Find formatting-based optimization opportunities."""
    optimizations = []
    lines = text.split("\n")

    # Excessive blank lines
    consecutive_blank = 0
    blank_start = 0
    for i, line in enumerate(lines, 1):
        if not line.strip():
            if consecutive_blank == 0:
                blank_start = i
            consecutive_blank += 1
        else:
            if consecutive_blank >= 3:
                optimizations.append(Optimization(
                    category="formatting",
                    description=f"{consecutive_blank} consecutive blank lines (lines {blank_start}-{blank_start+consecutive_blank-1})",
                    original_text=f"[{consecutive_blank} blank lines]",
                    suggested_text="[1 blank line]",
                    token_savings_estimate=consecutive_blank - 1,
                    line_number=blank_start,
                    confidence="high",
                ))
            consecutive_blank = 0

    # Long markdown headers/dividers
    for i, line in enumerate(lines, 1):
        if re.match(r'^[-=*#]{10,}$', line.strip()):
            tokens_saved = max(1, estimate_tokens(line) - 2)
            optimizations.append(Optimization(
                category="formatting",
                description="Long decorative divider line",
                original_text=line.strip()[:40],
                suggested_text="---",
                token_savings_estimate=tokens_saved,
                line_number=i,
                confidence="high",
            ))

    # Verbose list markers
    numbered_items = [i for i, l in enumerate(lines) if re.match(r'^\s*\d+\.\s', l)]
    if len(numbered_items) > 10:
        optimizations.append(Optimization(
            category="formatting",
            description=f"Long numbered list ({len(numbered_items)} items) - consider condensing",
            original_text=f"[{len(numbered_items)} numbered items]",
            suggested_text="Use dash lists (-) or combine related items",
            token_savings_estimate=len(numbered_items),
            confidence="low",
        ))

    return optimizations


def analyze_prompt(text: str, target_reduction: Optional[float] = None) -> OptimizationReport:
    """Perform full prompt optimization analysis."""
    original_tokens = estimate_tokens(text)

    all_optimizations = []
    all_optimizations.extend(find_filler_optimizations(text))
    all_optimizations.extend(find_redundant_instructions(text))
    all_optimizations.extend(find_repeated_content(text))
    all_optimizations.extend(find_formatting_optimizations(text))

    # Deduplicate by line number and category
    seen = set()
    unique_optimizations = []
    for opt in all_optimizations:
        key = (opt.category, opt.line_number, opt.original_text[:30])
        if key not in seen:
            seen.add(key)
            unique_optimizations.append(opt)

    # Sort by savings descending
    unique_optimizations.sort(key=lambda x: x.token_savings_estimate, reverse=True)

    # Overlapping findings must not be counted twice: cap each line's savings at that line's size,
    # and the total below the original size.
    lines_tokens = {i: estimate_tokens(l) for i, l in enumerate(text.split("\n"), 1)}
    per_line: Dict[int, int] = {}
    total_savings = 0
    for o in unique_optimizations:
        if o.line_number is None:
            total_savings += o.token_savings_estimate
        else:
            per_line[o.line_number] = per_line.get(o.line_number, 0) + o.token_savings_estimate
    total_savings += sum(min(v, lines_tokens.get(k, v)) for k, v in per_line.items())
    total_savings = min(total_savings, max(0, original_tokens - 1))
    optimized_estimate = max(1, original_tokens - total_savings)
    reduction_pct = (total_savings / max(original_tokens, 1)) * 100

    # Category summary
    summary: Dict[str, int] = {}
    for opt in unique_optimizations:
        summary[opt.category] = summary.get(opt.category, 0) + opt.token_savings_estimate

    report = OptimizationReport(
        original_tokens=original_tokens,
        optimized_tokens_estimate=optimized_estimate,
        reduction_pct=round(reduction_pct, 1),
        optimizations=unique_optimizations,
        summary=summary,
    )

    if target_reduction and reduction_pct < target_reduction:
        report.warnings.append(
            f"Target reduction of {target_reduction}% not reached by these edits "
            f"({reduction_pct:.1f}% found). Shorten the content itself: cut examples, move rarely-used rules to retrieval."
        )

    return report


def verdict(report: OptimizationReport) -> str:
    n = len(report.optimizations)
    return "PASS: no token waste found" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}"


def next_actions(report: OptimizationReport) -> List[str]:
    acts = []
    for o in report.optimizations[:3]:
        where = f"line {o.line_number}" if o.line_number else "the prompt"
        acts.append(f"Edit {where} (~{o.token_savings_estimate} tokens): {o.original_text!r} -> {o.suggested_text!r}")
    return acts


def format_human(report: OptimizationReport, stats: Dict) -> str:
    lines = [f"PROMPT OPTIMIZATION (token figures are heuristic estimates)",
             f"Read: {stats['lines']} lines, {stats['words']} words, ~{report.original_tokens:,} tokens"]
    if report.optimizations:
        lines.append(f"If all edits apply: ~{report.optimized_tokens_estimate:,} tokens "
                     f"({report.reduction_pct}% fewer). Apply them, then re-run your prompt's evals.")
    lines.append("")
    for w in report.warnings:
        lines.append(f"WARNING: {w}")
    if report.warnings:
        lines.append("")
    for i, opt in enumerate(report.optimizations[:20], 1):
        ln = f"line {opt.line_number}" if opt.line_number else "whole prompt"
        lines.append(f"{i}. [{opt.category}] {ln}, ~{opt.token_savings_estimate} tokens, confidence {opt.confidence}")
        lines.append(f"   Rule: {opt.description}")
        lines.append(f"   Before: {opt.original_text}")
        lines.append(f"   After:  {opt.suggested_text}")
    if len(report.optimizations) > 20:
        lines.append(f"... and {len(report.optimizations) - 20} more (see --format json)")
    acts = next_actions(report)
    if acts:
        lines.append("")
        lines.append("Next actions:")
        for i, a in enumerate(acts, 1):
            lines.append(f"  {i}. {a}")
    lines.append("")
    lines.append(verdict(report))
    return "\n".join(lines)


def format_json(report: OptimizationReport, stats: Dict) -> str:
    data = {
        "verdict": verdict(report),
        "read": stats,
        "token_figures_are_heuristic": True,
        "original_tokens": report.original_tokens,
        "optimized_tokens_estimate": report.optimized_tokens_estimate,
        "reduction_pct": report.reduction_pct,
        "summary": report.summary,
        "warnings": report.warnings,
        "next_actions": next_actions(report),
        "optimizations": [asdict(o) for o in report.optimizations],
    }
    return json.dumps(data, indent=2)


class OneLineParser(argparse.ArgumentParser):
    """argparse that reports usage errors as one line and exits 2."""

    def error(self, message):
        print(f"Error: {message}", file=sys.stderr)
        sys.exit(2)


def fail(msg):
    print(f"Error: {msg}", file=sys.stderr)
    sys.exit(2)


def main():
    parser = OneLineParser(
        description="Prompt Optimizer - find token waste in a prompt and give the rewritten line. "
                    "Exit codes: 0 nothing to fix, 1 findings, 2 unusable input.")
    parser.add_argument("input", nargs="?", help="path to a prompt file (same as --file)")
    parser.add_argument("--file", help="path to prompt file")
    parser.add_argument("--text", help="prompt text")
    parser.add_argument("--stdin", action="store_true", help="read from stdin")
    parser.add_argument("--target-reduction", type=float,
                        help="target token reduction percentage (e.g. 30 for 30%%); warns if the edits fall short")
    parser.add_argument("--format", choices=["text", "human", "json"], default="text")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    args = parser.parse_args()

    if args.input and not args.file:
        args.file = args.input
    if len([x for x in (args.file, args.text is not None, args.stdin) if x]) != 1:
        fail("give exactly one input: a file path, --text, or --stdin")
    if args.target_reduction is not None and not (0 < args.target_reduction < 100):
        fail("--target-reduction must be between 0 and 100")

    if args.file:
        path = Path(args.file)
        if not path.is_file():
            fail(f"not a readable file: {args.file}")
        try:
            raw = path.read_bytes()
        except OSError as exc:
            fail(f"cannot read {args.file}: {exc}")
        if b"\x00" in raw:
            fail(f"{args.file} looks binary (contains NUL bytes); pass a text file")
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            fail(f"{args.file} is not valid UTF-8 text")
    elif args.text is not None:
        text = args.text
    else:
        text = sys.stdin.read()

    if not text.strip():
        fail("empty input")
    if len(text.split()) < 5:
        fail(f"input too short to judge ({len(text.split())} word(s)); give at least 5 words of prompt text")

    report = analyze_prompt(text, args.target_reduction)
    stats = {"lines": len(text.splitlines()), "words": len(text.split()), "characters": len(text)}
    if args.json or args.format == "json":
        print(format_json(report, stats))
    else:
        print(format_human(report, stats))
    sys.exit(1 if report.optimizations else 0)


if __name__ == "__main__":
    main()
