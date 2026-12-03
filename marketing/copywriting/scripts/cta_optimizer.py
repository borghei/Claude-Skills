#!/usr/bin/env python3
"""
CTA Optimizer

Judges call-to-action labels and rewrites weak ones from your product words.
A label passes when it starts with an action verb and says what the visitor
gets ("Start my free 14-day trial"). Vague labels ("Learn more", "Submit",
"Get started") get a specific rewrite. Give the product and offer with
--product/--offer, or pass --page to read them (and the CTAs) from a page.

Usage:
    python3 cta_optimizer.py "Learn more" "Submit" --product "payout matching" --offer trial
    python3 cta_optimizer.py --file ctas.txt --product "payout matching"
    python3 cta_optimizer.py --page landing.html --format json

Exit codes: 0 every label is specific, 1 at least one weak label, 2 no usable input.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import copy_rules as R  # noqa: E402


def analyse(labels, ctx):
    out = []
    for text, line, source in labels:
        reasons = R.judge_cta(text)
        item = {"cta": text, "source": source, "line": line, "status": "WEAK" if reasons else "OK",
                "reasons": reasons}
        if reasons:
            item["rewrite"] = R.rewrite_cta(text, ctx)
        out.append(item)
    return out


def main():
    ap = argparse.ArgumentParser(description="Judge CTA labels and rewrite weak ones from your product words.")
    ap.add_argument("cta", nargs="*", help="One or more CTA labels")
    ap.add_argument("--file", "-f", help="Text file, one CTA label per line")
    ap.add_argument("--page", help="HTML or markdown page: read its buttons/CTA links and product words")
    ap.add_argument("--product", default="", help="Product phrase used in rewrites, e.g. 'payout matching'")
    ap.add_argument("--offer", default="", help="What the CTA gives: trial, demo, guide, checklist, quote ...")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="Alias for --format json")
    args = ap.parse_args()

    labels, blocks, brand = [], [], ""
    for c in args.cta:
        if c.strip():
            labels.append((c.strip(), 0, "argument"))
    for path, kind in ((args.file, "file"), (args.page, "page")):
        if not path:
            continue
        try:
            raw = Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            print(f"BLOCKED: cannot read {path}: {exc.strerror}", file=sys.stderr)
            return 2
        if kind == "file":
            labels += [(ln.strip(), i, path) for i, ln in enumerate(raw.splitlines(), 1)
                       if ln.strip() and not ln.lstrip().startswith("#")]
        else:
            page = R.parse_page(raw)
            blocks = page["blocks"]
            brand = R.brand_from_title(page["title"])
            seen = set()
            for text, line, _ in page["ctas"]:
                if R.norm(text) not in seen:
                    seen.add(R.norm(text))
                    labels.append((text, line, path))
    if not labels:
        print("BLOCKED: no CTA labels given (pass labels, --file or a --page with buttons)", file=sys.stderr)
        return 2
    if not any(R.words(t) for t, _, _ in labels):
        print("BLOCKED: the labels contain no words", file=sys.stderr)
        return 2
    ctx = R.page_context(blocks, args.product, args.offer, brand) if blocks else \
        {"product": args.product, "offer": args.offer, "trial_days": "", "price": "", "metric": "", "brand": ""}
    results = analyse(labels, ctx)
    weak = [r for r in results if r["status"] == "WEAK"]
    verdict = "PASS" if not weak else f"FIX {len(weak)} weak CTA{'s' if len(weak) != 1 else ''}"
    report = {
        "verdict": verdict,
        "read": {"labels": len(results), "product": ctx["product"] or None, "offer": ctx["offer"] or None},
        "ctas": results,
        "next_actions": ([f"Replace '{w['cta']}' with '{w['rewrite']}'" for w in weak][:3]),
    }
    if not ctx["product"] and weak:
        report["note"] = "No product phrase given: rewrites use [your product]. Pass --product to fill it."
    if args.json or args.format == "json":
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        L = [verdict, f"Read {len(results)} label(s); product: {ctx['product'] or 'not given'}; "
                      f"offer: {ctx['offer'] or 'not given'}", ""]
        for r in results:
            where = f" ({r['source']} line {r['line']})" if r["line"] else ""
            L.append(f"[{r['status']}] \"{r['cta']}\"{where}")
            for why in r["reasons"]:
                L.append(f"   Why: {why}")
            if r.get("rewrite"):
                L.append(f"   Fix: \"{r['rewrite']}\"")
        if report.get("note"):
            L += ["", report["note"]]
        if weak:
            L += ["", "Next actions"] + [f"{i}. {a}" for i, a in enumerate(report["next_actions"], 1)]
        print("\n".join(L))
    return 1 if weak else 0


if __name__ == "__main__":
    sys.exit(main())
