"""Shared helpers for the marketing-psychology tools (library module, not a command)."""
import json
import re
import sys
from pathlib import Path

MIN_WORDS = 15
MONTHS = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{1,2}(,?\s+\d{4})?|\d{1,2}\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*(\s+\d{4})?|\d{4}-\d{2}-\d{2}"
DATE_RE = re.compile(MONTHS, re.IGNORECASE)


def die(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(2)


def load_copy(path):
    """Read a text/HTML file and return (plain_text, word_count). Exits 2 on unusable input."""
    p = Path(path)
    if not p.is_file():
        die(f"{path} is not a readable file")
    try:
        raw = p.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError) as e:
        die(f"{path} is not readable text ({type(e).__name__})")
    raw = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", raw)
    plain = re.sub(r"<[^>]+>", " ", raw)
    plain = re.sub(r"&nbsp;|&amp;", " ", plain)
    plain = re.sub(r"\s+", " ", plain).strip()
    words = len(re.findall(r"[A-Za-z0-9$%]+", plain))
    if words < MIN_WORDS:
        die(f"{path} has {words} words; need at least {MIN_WORDS} words of marketing copy")
    return plain, words


def sentences(plain):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\s{2,}", plain) if s.strip()]


def scan(plain, patterns):
    """Return list of (match_text, containing_sentence) for every pattern hit."""
    hits = []
    seen = set()
    for sent in sentences(plain):
        for pat in patterns:
            for m in pat.finditer(sent):
                key = (m.group().lower(), sent)
                if any(sent == h[1] and (m.group().strip().lower() in h[0].lower() or h[0].lower() in m.group().strip().lower()) for h in hits):
                    continue
                if key not in seen:
                    seen.add(key)
                    hits.append((m.group().strip().rstrip(".,;:!"), sent[:160]))
    return hits


def finding(rule, quote, issue, fix, basis):
    return {"rule": rule, "quote": quote, "issue": issue, "fix": fix, "basis": basis}


def add_format_args(parser):
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--json", action="store_const", const="json", dest="format",
                        help="alias for --format json")


def emit(result, fmt, render_text):
    if fmt == "json":
        print(json.dumps(result, indent=2))
    else:
        print(render_text(result))
    sys.exit(1 if result["findings"] else 0)


def render_findings(result, title, extra_lines=()):
    out = [title, f"Read: {result['read']}"]
    out.extend(extra_lines)
    if result["findings"]:
        out.append("")
        for i, f in enumerate(result["findings"], 1):
            out.append(f"{i}. [{f['rule']}] {f['issue']}")
            out.append(f"   Quote: {f['quote']}")
            out.append(f"   Fix:   {f['fix']}")
            out.append(f"   Basis: {f['basis']}")
    out.append("")
    if result["findings"]:
        out.append(f"FIX {len(result['findings'])} issue(s)")
    else:
        out.append("PASS: no findings")
    if result.get("next_actions"):
        out.append("Next actions:")
        for i, a in enumerate(result["next_actions"][:3], 1):
            out.append(f"  {i}. {a}")
    return "\n".join(out)
