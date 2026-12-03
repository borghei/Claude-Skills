#!/usr/bin/env python3
"""Ad headline generator and limit checker.

Builds headline variants from the facts you give it and checks each against the
platform character limit. A formula is used only when every fact it needs was
supplied; nothing is invented (no default numbers, no "Guaranteed", no placeholder
brand names).

Usage:
    python3 headline_generator.py --value-prop "Cut churn 30%" --platform google \\
        --product ChurnGuard --audience "CS teams" --pain "churn" --number 400
    python3 headline_generator.py brief.json --format json

Facts (flags, or the same keys in a JSON file given positionally or via --input):
    value_prop (required)  the outcome, e.g. "Cut churn 30%"
    platform               google 30 | meta 40 | linkedin 70 | twitter 70 | tiktok 100
    product, audience, pain, timeframe, topic, number, number_unit, company, metric
    number and number_unit go together: "--number 400 --number-unit teams" ("400 teams");
    a number alone is never given a meaning.
Exit codes: 0 at least one headline fits and none were requested over limit,
1 no formula produces a headline within the limit (shorten the value prop),
2 unusable input.
Limits are common recommended lengths (Google RSA 30; Meta 40; LinkedIn 70;
platform help pages, 2026); twitter/tiktok are heuristics. Check current specs.
"""
import argparse
import json
import re
import sys
from pathlib import Path

PLATFORM_LIMITS = {"google": 30, "meta": 40, "linkedin": 70, "twitter": 70, "tiktok": 100}
FIELDS = ["value_prop", "platform", "product", "audience", "pain", "timeframe", "topic", "number", "number_unit", "company", "metric"]

# (formula, template, needed facts besides outcome)
FORMULAS = [
    ("benefit_first", "{outcome}", []),
    ("benefit_first", "{outcome} Without {Pain}", ["pain"]),
    ("benefit_first", "{outcome} in {timeframe}", ["timeframe"]),
    ("curiosity", "Why Your {topic} Is Failing", ["topic"]),
    ("curiosity", "What {audience} Get Wrong About {topic}", ["audience", "topic"]),
    ("social_proof", "{number} {Unit} Trust {product}", ["number", "number_unit", "product"]),
    ("social_proof", "Join {number} {Unit}", ["number", "number_unit"]),
    ("social_proof", "How {company} Got {outcome}", ["company"]),
    ("problem_agitation", "Still Losing {metric}?", ["metric"]),
    ("problem_agitation", "Tired of {pain}?", ["pain"]),
    ("problem_agitation", "Stop Wasting Time on {Pain}", ["pain"]),
    ("direct", "{product}: {outcome}", ["product"]),
    ("direct", "{outcome}. Try Free.", []),
    ("direct", "{product} for {audience}", ["product", "audience"]),
]


NOTES = []


class BadInput(Exception):
    pass


_ROWS = ["qwertyuiop", "asdfghjkl", "zxcvbnm"]


def plausible_word(w):
    w = w.lower()
    if any(w[i:i + 4] in r for r in _ROWS for i in range(len(w) - 3)):
        return False  # keyboard-row run such as asdf, qwer, zxcv
    if len(w) >= 3 and not re.search(r"[aeiouy]", w):
        return False
    return not re.search(r"[^aeiouy\W\d_]{5,}", w)


def check_words(label, text, min_words):
    words = re.findall(r"[A-Za-z]{2,}", text)
    good = [w for w in words if plausible_word(w)]
    if len(good) < min_words:
        raise BadInput(f"{label} needs at least {min_words} real words, got {text!r}")


def clean(v):
    return " ".join(str(v).split()) if v is not None else ""


def collect(args):
    facts = {}
    src = args.input_ or args.file
    if src:
        try:
            d = json.loads(Path(src).read_text())
        except FileNotFoundError:
            raise BadInput(f"file not found: {src}")
        except (OSError, UnicodeDecodeError) as e:
            raise BadInput(f"cannot read {src}: {e}")
        except json.JSONDecodeError as e:
            raise BadInput(f"{src} is not valid JSON: {e}")
        if not isinstance(d, dict):
            raise BadInput("brief must be a JSON object")
        facts.update({k: clean(d[k]) for k in FIELDS if d.get(k) is not None})
    for k in FIELDS:
        v = getattr(args, k)
        if v:
            facts[k] = clean(v)
    vp = facts.get("value_prop", "")
    if not vp:
        raise BadInput("value_prop is required (use --value-prop or a JSON file)")
    if not re.search(r"[A-Za-z]{3,}", vp) or len(vp.split()) < 2:
        raise BadInput(f"value_prop needs at least two words describing an outcome, got {vp!r}")
    check_words("value_prop", vp, 2)
    if facts.get("number") and not facts.get("number_unit"):
        facts.pop("number")
        NOTES.append("number ignored: give --number-unit (e.g. teams) so the claim says what was counted")
    plat = facts.get("platform", "google")
    if plat not in PLATFORM_LIMITS:
        raise BadInput(f"unknown platform {plat!r}; supported: {', '.join(PLATFORM_LIMITS)}")
    facts["platform"] = plat
    return facts


def generate(f):
    lim = PLATFORM_LIMITS[f["platform"]]
    outcome = f["value_prop"].rstrip(" .!?")
    cap = lambda t: " ".join(w[:1].upper() + w[1:] for w in t.split())
    ctx = dict(f, outcome=outcome, Pain=cap(f.get("pain", "")), Unit=cap(f.get("number_unit", "")))
    rows, skipped = [], []
    for name, tpl, needs in FORMULAS:
        missing = [n for n in needs if not f.get(n)]
        if missing:
            skipped.append({"formula": name, "template": tpl, "needs": missing})
            continue
        if "Without {Pain}" in tpl and f["pain"].lower() in outcome.lower():
            skipped.append({"formula": name, "template": tpl, "needs": ["a pain not already in the value prop"]})
            continue
        text = tpl.format(**ctx)
        rows.append({"text": text, "formula": name, "chars": len(text), "max_chars": lim,
                     "within_limit": len(text) <= lim, "over_by": max(0, len(text) - lim)})
    return lim, rows, skipped


def main():
    p = argparse.ArgumentParser(description="Generate ad headlines from supplied facts and check platform limits.")
    p.add_argument("file", nargs="?", help="optional JSON file with the facts")
    p.add_argument("--input", dest="input_")
    p.add_argument("--value-prop", "-v", dest="value_prop")
    p.add_argument("--platform", "-p", choices=list(PLATFORM_LIMITS))
    for k in FIELDS[2:]:
        p.add_argument(*([f"--{k}", "-a"] if k == "audience" else [f"--{k.replace('_', '-')}"]), dest=k, default=None, help=f"fact: {k}")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    fmt = "json" if a.json else a.format
    try:
        facts = collect(a)
    except BadInput as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    lim, rows, skipped = generate(facts)
    fits = [r for r in rows if r["within_limit"]]
    over = [r for r in rows if not r["within_limit"]]
    findings = []
    if not fits:
        vp = facts["value_prop"]
        cut = vp[:lim].rsplit(" ", 1)[0].rstrip(" ,.") if len(vp) > lim else vp
        findings.append({"found": f"\"{vp}\" ({len(vp)} chars)", "rule": f"{facts['platform']} headline limit {lim} chars; every formula contains the value prop",
                         "fix": f"rewrite the value prop to {lim} chars or fewer (a hard cut reads \"{cut}\")"})
    verdict = f"PASS: {len(fits)} headlines fit {lim} chars" if fits else "FIX 1 issue: no headline fits the limit"
    if skipped and fits:
        verdict += f" ({len(skipped)} formulas skipped for missing facts)"
    need = sorted({n for s in skipped for n in s["needs"] if n in FIELDS})
    actions = []
    if findings:
        actions.append(findings[0]["fix"])
    if need:
        actions.append("Supply these facts to unlock more formulas: " + ", ".join("--" + n.replace("_", "-") for n in need))
    actions = NOTES + actions
    actions.append("Pick the top 3-5, then A/B test them against the current headline.")
    actions = actions[:3]
    out = {"verdict": verdict, "platform": facts["platform"], "char_limit": lim,
           "read": {k: facts[k] for k in FIELDS if k in facts}, "headlines": fits, "over_limit": over,
           "skipped_formulas": skipped, "findings": findings, "next_actions": actions}
    if fmt == "json":
        print(json.dumps(out, indent=2))
    else:
        print(verdict)
        print(f"Read: {', '.join(f'{k}={facts[k]!r}' for k in FIELDS if k in facts)}")
        print(f"\nHeadlines within {lim} chars:")
        for i, r in enumerate(fits, 1):
            print(f"  {i:>2}. [{r['chars']}/{lim}] {r['text']}  ({r['formula']})")
        for r in over:
            print(f"  over by {r['over_by']}: \"{r['text']}\" ({r['formula']})")
        for fd in findings:
            print(f"\n[no fit] Found: {fd['found']}\n  Rule: {fd['rule']}\n  Fix: {fd['fix']}")
        if skipped:
            print("\nSkipped (missing facts): " + "; ".join(f"{s['template']} needs {', '.join(s['needs'])}" for s in skipped))
        print("\nNext actions:")
        for i, t in enumerate(actions, 1):
            print(f"  {i}. {t}")
        print(f"\n{verdict}")
    return 0 if fits else 1


if __name__ == "__main__":
    sys.exit(main())
