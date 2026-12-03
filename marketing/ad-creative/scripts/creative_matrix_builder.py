#!/usr/bin/env python3
"""Creative matrix builder.

Turns a creative brief into ad copy variants by hook type, funnel stage and platform,
and checks every variant against the platform character limits. Copy is built only
from facts in the brief; a hook whose fact is missing is skipped and reported.

Usage:
    python3 creative_matrix_builder.py brief.json
    python3 creative_matrix_builder.py brief.json --format json

Brief JSON keys:
    required: product, key_benefit, platforms (google|meta|linkedin), funnel_stages
              (awareness|consideration|decision)
    optional: proof_point        -> social_proof hook
              pain_point         -> curiosity + problem_agitation hooks, written as an
                                    "-ing" phrase, e.g. "Losing customers without knowing why"
              urgency_deadline   -> urgency hook, e.g. "Offer ends 31 Jan"
              target_audience    -> shown in the report only
    benefit hook always runs.

Exit codes: 0 every variant fits its limits, 1 some variant is over a limit (with a
rewrite to make), 2 unusable brief.
Limits are the platforms' recommended text lengths (Google RSA 30/90, Meta 40/125,
LinkedIn 70/150; platform help pages, 2026). Check current specs before upload.
"""
import argparse
import json
import re
import sys
from pathlib import Path

PLATFORM_SPECS = {
    "google": {"headline": 30, "body": 90},
    "meta": {"headline": 40, "body": 125},
    "linkedin": {"headline": 70, "body": 150},
}
CTA_BY_STAGE = {
    "awareness": "Learn More",
    "consideration": "Start Free Trial",
    "decision": "Get Started",
}


class BadInput(Exception):
    pass


def text(brief, key, required=False):
    v = brief.get(key)
    if v is None or (isinstance(v, str) and not v.strip()):
        if required:
            raise BadInput(f"brief is missing required field '{key}'")
        return None
    if not isinstance(v, str):
        raise BadInput(f"'{key}' must be a string")
    v = " ".join(v.split())
    if not any(c.isalpha() for c in v):
        raise BadInput(f"'{key}' has no words: {v!r}")
    return v


_ROWS = ["qwertyuiop", "asdfghjkl", "zxcvbnm"]


def plausible_word(w):
    w = w.lower()
    if any(w[i:i + 4] in r for r in _ROWS for i in range(len(w) - 3)):
        return False
    if len(w) >= 3 and not re.search(r"[aeiouy]", w):
        return False
    return not re.search(r"[^aeiouy\W\d_]{5,}", w)


def lower_first(s):
    return s[0].lower() + s[1:] if s else s


def trim_end(s):
    return s.rstrip(" .!?:;,-")


def hooks(brief):
    """Return (hooks, skipped) where hooks = {name: (headline, body)}."""
    product = text(brief, "product", True)
    if len(product) < 2:
        raise BadInput(f"'product' must be a real name, got {product!r}")
    benefit = trim_end(text(brief, "key_benefit", True))
    words = [w for w in benefit.replace("%", " % ").split() if any(c.isalnum() for c in w)]
    if len(words) < 2 or len(benefit) < 8:
        raise BadInput(f"'key_benefit' needs a real outcome of two or more words, got {benefit!r}")
    if any(not plausible_word(w) for w in re.findall(r"[A-Za-z]{2,}", benefit)):
        raise BadInput(f"'key_benefit' contains text that is not words: {benefit!r}")
    proof = text(brief, "proof_point")
    pain = text(brief, "pain_point")
    deadline = text(brief, "urgency_deadline")
    out, skipped = {}, []
    out["benefit"] = (benefit, f"{product}: {lower_first(benefit)}." + (f" {trim_end(proof)}." if proof else ""))
    if proof:
        out["social_proof"] = (trim_end(proof), f"{trim_end(proof)}. {product}: {lower_first(benefit)}.")
    else:
        skipped.append(("social_proof", "no proof_point in the brief", "add a real proof_point, e.g. 'Used by 400 SaaS teams'"))
    if pain:
        first = pain.split()[0].lower()
        if not first.endswith("ing"):
            skipped.append(("curiosity", f"pain_point {pain!r} does not start with an -ing word", f"rewrite it as a phrase like 'Losing {lower_first(pain)}'"))
            skipped.append(("problem_agitation", "same pain_point problem", "see curiosity"))
        else:
            out["curiosity"] = (f"Why are you still {lower_first(trim_end(pain))}?", f"Why are you still {lower_first(trim_end(pain))}? {product}: {lower_first(benefit)}.")
            out["problem_agitation"] = (f"Still {lower_first(trim_end(pain))}?", f"{product}: {lower_first(benefit)}.")
    else:
        skipped.append(("curiosity", "no pain_point in the brief", "add pain_point as an -ing phrase"))
        skipped.append(("problem_agitation", "no pain_point in the brief", "add pain_point as an -ing phrase"))
    if deadline:
        out["urgency"] = (f"{benefit}. {trim_end(deadline)}", f"{product}: {lower_first(benefit)}. {trim_end(deadline)}.")
    else:
        skipped.append(("urgency", "no urgency_deadline in the brief (no invented scarcity)", "add urgency_deadline only if a real deadline exists"))
    return out, skipped


def shorten_hint(s, limit):
    cut = s[:limit].rsplit(" ", 1)[0] if len(s) > limit else s
    return trim_end(cut)


def build(brief):
    plats = brief.get("platforms")
    stages = brief.get("funnel_stages")
    if not isinstance(plats, list) or not plats or not isinstance(stages, list) or not stages:
        raise BadInput("'platforms' and 'funnel_stages' must be non-empty lists")
    for p in plats:
        if p not in PLATFORM_SPECS:
            raise BadInput(f"unknown platform {p!r}; supported: {', '.join(PLATFORM_SPECS)}")
    for s in stages:
        if s not in CTA_BY_STAGE:
            raise BadInput(f"unknown funnel stage {s!r}; supported: {', '.join(CTA_BY_STAGE)}")
    h, skipped = hooks(brief)
    rows, findings = [], []
    for stage in stages:
        for name, (head, body) in h.items():
            for plat in plats:
                lim = PLATFORM_SPECS[plat]
                row = {"funnel_stage": stage, "hook_type": name, "platform": plat, "headline": head,
                       "headline_chars": f"{len(head)}/{lim['headline']}", "body": body,
                       "body_chars": f"{len(body)}/{lim['body']}", "cta": CTA_BY_STAGE[stage]}
                row["within_limits"] = len(head) <= lim["headline"] and len(body) <= lim["body"]
                rows.append(row)
                for field, val, mx in (("headline", head, lim["headline"]), ("body", body, lim["body"])):
                    if len(val) > mx:
                        findings.append({
                            "where": f"{plat} {name} {field} ({stage})", "found": f"\"{val}\" ({len(val)}/{mx} chars)",
                            "rule": f"{plat} recommended {field} limit {mx} chars",
                            "fix": f"cut {len(val) - mx} chars: rewrite the brief field behind it (key_benefit, proof_point or pain_point) as a shorter phrase; a hard cut would read \"{shorten_hint(val, mx)}\""})
    return rows, findings, skipped


def main():
    p = argparse.ArgumentParser(description="Build an ad creative testing matrix from a brief JSON.")
    p.add_argument("file", nargs="?")
    p.add_argument("--input", dest="input_")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    fmt = "json" if a.json else a.format
    path = a.input_ or a.file
    try:
        if not path:
            raise BadInput("no brief file given")
        try:
            brief = json.loads(Path(path).read_text())
        except FileNotFoundError:
            raise BadInput(f"file not found: {path}")
        except (OSError, UnicodeDecodeError) as e:
            raise BadInput(f"cannot read {path}: {e}")
        except json.JSONDecodeError as e:
            raise BadInput(f"{path} is not valid JSON: {e}")
        if not isinstance(brief, dict):
            raise BadInput("brief must be a JSON object")
        rows, findings, skipped = build(brief)
    except BadInput as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2

    verdict = "PASS: all variants fit their limits" if not findings else f"FIX {len(findings)} over-limit field{'s' if len(findings) != 1 else ''}"
    actions = []
    if findings:
        actions.append(f"Fix the {len(findings)} over-limit field(s) above before upload.")
    if skipped:
        actions.append(f"Add the missing brief facts to unlock {len(skipped)} skipped hook(s): " + "; ".join(sorted({s[2] for s in skipped}))[:200])
    actions.append("Test one variable at a time per ad set; keep each variant live 7-14 days (heuristic) before judging.")
    actions = actions[:3]
    out = {"verdict": verdict, "read": {"product": brief.get("product"), "platforms": brief["platforms"], "funnel_stages": brief["funnel_stages"],
           "variants": len(rows)}, "matrix": rows, "findings": findings,
           "skipped_hooks": [{"hook": s[0], "reason": s[1], "fix": s[2]} for s in skipped], "next_actions": actions}
    if fmt == "json":
        print(json.dumps(out, indent=2))
    else:
        print(verdict)
        print(f"Read: product {brief.get('product')!r}; {len(rows)} variants across {', '.join(brief['platforms'])} x {', '.join(brief['funnel_stages'])}")
        cur = None
        for r in rows:
            if r["funnel_stage"] != cur:
                cur = r["funnel_stage"]
                print(f"\n## {cur.title()}")
            print(f"\n[{r['hook_type']}] {r['platform']}\n  Headline ({r['headline_chars']}): {r['headline']}\n  Body ({r['body_chars']}): {r['body']}\n  CTA: {r['cta']}")
        for f in findings:
            print(f"\n[over limit] {f['where']}\n  Found: {f['found']}\n  Rule: {f['rule']}\n  Fix: {f['fix']}")
        for s in out["skipped_hooks"]:
            print(f"\n[skipped] {s['hook']}: {s['reason']}. Fix: {s['fix']}")
        print("\nNext actions:")
        for i, t in enumerate(actions, 1):
            print(f"  {i}. {t}")
        print(f"\n{verdict}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
