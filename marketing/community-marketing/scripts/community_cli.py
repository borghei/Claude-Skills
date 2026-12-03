"""
Shared command-line plumbing for the community-marketing tools.

Not a command itself: each tool imports it. Provides the input-error type, safe file reading,
the finding record, the verdict, the next-actions picker and the text/JSON report writer.

Nothing in this skill posts, fetches or logs in. Every tool reads files you hand it.
Exit codes used by every tool: 0 clean, 1 findings to act on, 2 unusable input.
"""

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

OFFLINE_NOTE = "Offline: nothing is posted, fetched or logged in to; only the files you passed were read."


class InputError(Exception):
    """Unusable input: the tool prints one BLOCKED line on stderr and exits 2."""


def read_file(path: str, what: str) -> str:
    p = Path(path)
    if not p.is_file():
        raise InputError(f"{what} not found: {path}")
    try:
        raw = p.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {what} {path}: {exc}")
    if not raw.strip():
        raise InputError(f"{what} {path} is empty")
    return raw


STOPWORDS = set("the a an and or of to in on for with is are was were be it this that you your i we our my not no "
                "do does can will as at by from but if so have has had they them their there what when how why".split())


def looks_like_english(text: str) -> bool:
    """Prose test: at least 12% of words are common English function words. English only."""
    ws = [w.lower() for w in text.replace("'", " ").split() if w.isalpha()]
    return len(ws) >= 3 and sum(w in STOPWORDS for w in ws) >= 0.12 * len(ws)


def finding(check: str, source: str, where: str, quote: str, fix: str, rule: str = "",
            weight: int = 1) -> Dict[str, Any]:
    """One finding. source is 'community rule N' or 'internal heuristic' (or a cited source).
    weight orders next actions: 3 = a pasted community rule is broken, 1 = heuristic."""
    return {"check": check, "source": source, "rule": rule, "where": where, "quote": quote,
            "fix": fix, "weight": weight}


def next_actions(findings: List[Dict[str, Any]], limit: int = 3) -> List[str]:
    ranked = sorted(findings, key=lambda f: -f["weight"])
    out: List[str] = []
    for f in ranked:
        if f["fix"] not in out:
            out.append(f["fix"])
        if len(out) == limit:
            break
    return out


def verdict(findings: List[Dict[str, Any]]) -> str:
    n = len(findings)
    return "PASS" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}"


def render_text(report: Dict[str, Any], extra_sections: Optional[List[str]] = None) -> str:
    lines = [report["verdict"], "", report["read"], OFFLINE_NOTE, ""]
    if report["findings"]:
        lines.append("Findings:")
        for i, f in enumerate(report["findings"], 1):
            lines.append(f"  {i}. [{f['check']}] {f['where']}: {f['quote']}")
            rule = f"{f['source']}" + (f' - "{f["rule"]}"' if f["rule"] else "")
            lines.append(f"     rule: {rule}")
            lines.append(f"     fix:  {f['fix']}")
        lines.append("")
    for block in extra_sections or []:
        lines.append(block)
        lines.append("")
    if report["next_actions"]:
        lines.append("Next actions:")
        lines += [f"  {i}. {a}" for i, a in enumerate(report["next_actions"], 1)]
    return "\n".join(lines).rstrip()


def emit(report: Dict[str, Any], fmt: str, extra_sections: Optional[List[str]] = None) -> int:
    if fmt == "json":
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(render_text(report, extra_sections))
    return 1 if report["findings"] else 0


def blocked(message: str) -> int:
    print(f"BLOCKED: {message}", file=sys.stderr)
    return 2
