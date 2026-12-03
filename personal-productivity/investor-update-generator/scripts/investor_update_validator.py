#!/usr/bin/env python3
"""Investor Update Validator - check a draft monthly investor update.

Reads a markdown draft, finds its sections by heading, and checks each section's
content (not just the keyword): numbers in the metrics, a runway figure in months,
a lowlights section with substance, asks that name a specific person or outcome,
no unfilled template placeholders. Every finding quotes the draft and gives a fix.

Usage:
    investor_update_validator.py update.md
    investor_update_validator.py update.md --format json
    cat update.md | investor_update_validator.py -

Exit codes: 0 clean, 1 findings, 2 unusable input.
"""
import argparse
import json
import re
import sys
from pathlib import Path

SECTIONS = {
    "highlights": r"highlights?|wins?|good news|progress",
    "lowlights": r"lowlights?|challenges?|risks?|concerns?|setbacks?|misses|what.?s (?:not working|hard)",
    "metrics": r"metrics?|kpis?|numbers|financials?",
    "product": r"product|shipped|engineering|roadmap",
    "sales": r"sales|gtm|go.to.market|customers?|pipeline|revenue",
    "team": r"team|hiring|people",
    "asks": r"asks?|how (?:you|investors?) can help|help (?:wanted|needed)",
}
MIN_WORDS = 40
LONG_WORDS = 800  # heuristic, not a measured benchmark
HEAD = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$|^\s*\*\*([^*\n]+?)\*\*:?\s*$")
ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*\S)")
PLACEHOLDER = re.compile(r"\[[^\]\n]{1,80}\]")
NUM = re.compile(r"\$\s?\d[\d,.]*\s?[kKmMbB]?|\d[\d,.]*\s?%|\b\d[\d,.]*\b")
SPECIFIC_ASK = re.compile(
    r"\b(intros?|introductions?|connect(?:ion)?s?\s+(?:us\s+)?(?:to|with)|referrals?|review|feedback on|"
    r"advice on|contacts? at)\b", re.I)
ROLE_WORDS = re.compile(
    r"\b(head|heads|vp|vps|cto|cfo|coo|cro|ceo|director|directors|engineers?|founders?|buyers?|"
    r"leaders?|managers?|investors?|counsel|lawyers?|recruiters?|customers?|at [A-Z]\w+)\b", re.I)


def split_sections(lines):
    secs, cur = [], {"title": "", "level": 0, "line": 0, "body": []}
    for i, ln in enumerate(lines, 1):
        m = HEAD.match(ln)
        if m:
            secs.append(cur)
            cur = {"title": (m.group(2) or m.group(3)).strip(), "level": len(m.group(1) or "#"),
                   "line": i, "body": []}
        else:
            cur["body"].append((i, ln))
    secs.append(cur)
    return [s for s in secs if s["title"] or any(b.strip() for _, b in s["body"])]


def find(secs, key):
    for s in secs:
        if re.search(r"\b(?:%s)\b" % SECTIONS[key], s["title"], re.I):
            return s
    return None


def body_text(s):
    return "\n".join(b for _, b in s["body"]).strip()


def finding(rule, quote, fix, line=None, severity="fix"):
    return {"rule": rule, "line": line, "quote": quote, "fix": fix, "severity": severity}


def validate(text):
    lines = text.splitlines()
    words = re.findall(r"\w+", text)
    secs = split_sections(lines)
    out, found = [], []

    for key in SECTIONS:
        s = find(secs, key)
        if s:
            found.append(key)
    missing = [k for k in SECTIONS if k not in found]

    fixes = {
        "highlights": "Add '## Highlights' with 2-3 bullets, each with a number: '- Signed 4 new logos, MRR $41k (+12% MoM)'.",
        "lowlights": "Add '## Lowlights / risks' with what missed, why, and what you are doing: '- Churned 2 SMB accounts ($3.1k MRR); adding an onboarding call in week 1'.",
        "metrics": "Add '## Metrics' with this month vs last month for revenue, growth, customers, cash and runway.",
        "product": "Add '## Product' naming what shipped and what is next.",
        "sales": "Add '## Sales / GTM' with new customers, pipeline and churn.",
        "team": "Add '## Team' with hires, departures and open roles (write 'no changes' if none).",
        "asks": "Add '## Asks' as a numbered list, each naming a person profile: '1. Intros to VPs of Engineering at 200-1000 person SaaS companies in North America'.",
    }
    for k in missing:
        out.append(finding(f"missing-section:{k}", None, fixes[k]))

    # Unfilled template placeholders
    for i, ln in enumerate(lines, 1):
        for m in PLACEHOLDER.finditer(ln):
            if re.search(r"\]\(", ln[m.start():m.end() + 2]):
                continue  # markdown link
            out.append(finding("unfilled-placeholder", m.group(0),
                               "Replace the template placeholder with your real value or delete the line.", i))
            break

    # Metrics content
    ms = find(secs, "metrics")
    if ms:
        nums = [ln for _, ln in ms["body"] if NUM.search(ln)]
        if len(nums) < 3:
            out.append(finding("metrics-too-thin", f"{len(nums)} line(s) with a number under '{ms['title']}'",
                               "List at least 3 metrics with values, e.g. 'MRR: $41,200 (last month $36,800)'.", ms["line"]))
        if nums and not re.search(r"last (?:month|quarter)|prior|\bvs\.?\b|\bmom\b|\bqoq\b|Δ|\bfrom \$?\d", body_text(ms), re.I):
            out.append(finding("metrics-no-comparison", nums[0].strip(),
                               "Show each metric against last period (a column or '(last month X)') so the direction is visible.", ms["line"]))
    elif not any(NUM.search(l) for l in lines):
        out.append(finding("no-numbers", None, "Add hard numbers: revenue, growth rate, customers, cash."))

    # Runway
    runway = re.search(r"^.*\b(?:runway|cash)\b.*$", text, re.I | re.M)
    if not runway:
        out.append(finding("no-runway", None,
                           "State runway: 'Runway: 14 months at current burn' (or 'cash-flow positive')."))
    elif not re.search(r"\d+(?:\.\d+)?\s*\+?\s*(?:months?|mos?\b)|profitable|cash.?flow positive|break.?even", runway.group(0), re.I):
        # look at whole text near keyword
        if not re.search(r"\d+(?:\.\d+)?\s*(?:months?|mos?\b)\s+(?:of\s+)?(?:runway|cash)|runway[^.\n]{0,40}\d", text, re.I):
            out.append(finding("runway-without-figure", runway.group(0).strip()[:100],
                               "Give runway as a number of months: 'Runway: 14 months at current burn'."))

    # Lowlights substance
    ls = find(secs, "lowlights")
    if ls:
        items = [m.group(1) for _, ln in ls["body"] if (m := ITEM.match(ln))]
        prose = [ln for _, ln in ls["body"] if ln.strip() and not ITEM.match(ln)]
        content = items or prose
        if not content or all(len(re.findall(r"\w+", c)) < 5 for c in content):
            out.append(finding("lowlights-empty", (content[0] if content else ls["title"])[:100],
                               "Write what missed, why, and the plan: '- Pipeline fell 20% after the pricing change; testing annual discount'.", ls["line"]))
    else:
        if not re.search(r"\b(missed|slower than|behind plan|churned|lost|delayed|risk)\b", text, re.I):
            out.append(finding("all-positive", None,
                               "Name at least one thing that went worse than planned; updates with no bad news read as incomplete."))

    # Asks specificity
    asks = find(secs, "asks")
    if asks:
        items = [m.group(1) for _, ln in asks["body"] if (m := ITEM.match(ln))]
        if not items:
            out.append(finding("asks-not-a-list", body_text(asks)[:100] or asks["title"],
                               "Make asks a numbered list so they can be scanned and answered one by one.", asks["line"]))
        for it in items:
            if not (SPECIFIC_ASK.search(it) and ROLE_WORDS.search(it)) or len(re.findall(r"\w+", it)) < 6:
                out.append(finding("vague-ask", it[:120],
                                   "Name who you want to meet or what you want reviewed, e.g. 'Intros to heads of operations at 200-1000 person SaaS companies'."))
    elif not missing or "asks" not in missing:
        pass

    if len(words) > LONG_WORDS:
        out.append(finding("too-long", f"{len(words)} words",
                           f"Trim to under {LONG_WORDS} words (internal heuristic); move detail to a linked appendix.", severity="advice"))

    return {"words": len(words), "sections_found": found, "sections_missing": missing,
            "findings": out}


def render_text(r, source):
    L = [f"Investor update check: {source}",
         f"Read: {r['words']} words; sections found: {', '.join(r['sections_found']) or 'none'}"]
    if r["sections_missing"]:
        L.append(f"Not found: {', '.join(r['sections_missing'])}")
    L.append("")
    for n, f in enumerate(r["findings"], 1):
        loc = f" (line {f['line']})" if f["line"] else ""
        L.append(f"{n}. [{f['rule']}]{loc}")
        if f["quote"]:
            L.append(f"   Found: \"{f['quote']}\"")
        L.append(f"   Fix: {f['fix']}")
    if r["findings"]:
        top = [f["fix"] for f in r["findings"] if f["severity"] == "fix"][:3]
        L.append("")
        L.append("Next actions:")
        for n, t in enumerate(top, 1):
            L.append(f"  {n}. {t}")
        L.append("")
        L.append(f"FIX {len(r['findings'])} issue(s)")
    else:
        L.append("PASS: no structural issues found (this checks structure, not whether the numbers are right).")
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="Check a draft monthly investor update (markdown).")
    p.add_argument("update", help="path to the update markdown file, or - for stdin")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    try:
        text = sys.stdin.read() if a.update == "-" else Path(a.update).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        print(f"BLOCKED: cannot read {a.update}: {e.__class__.__name__}")
        return 2
    words = re.findall(r"\w+", text)
    if len(words) < MIN_WORDS:
        print(f"BLOCKED: {len(words)} words; an investor update needs at least {MIN_WORDS}.")
        return 2
    if not any(HEAD.match(l) for l in text.splitlines()):
        print("BLOCKED: no markdown headings found; start from assets/investor_update_template.md.")
        return 2
    r = validate(text)
    if a.json or a.format == "json":
        r["verdict"] = "FIX" if r["findings"] else "PASS"
        print(json.dumps(r, indent=2))
    else:
        print(render_text(r, a.update))
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
