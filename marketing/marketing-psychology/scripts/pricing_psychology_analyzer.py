#!/usr/bin/env python3
"""Pricing psychology analyzer: checks a tier structure from JSON.

Usage:
    python3 pricing_psychology_analyzer.py pricing.json
    python3 pricing_psychology_analyzer.py pricing.json --format json
    python3 pricing_psychology_analyzer.py --demo        # labelled DEMO DATA

Input JSON:
    {"tiers": [{"name": "Pro", "price": 49, "features": 20, "highlighted": true}, ...],
     "annual_discount_pct": 20, "has_free_tier": false}
Required per tier: name, numeric price > 0 (monthly), numeric features >= 0.
Optional: highlighted, annual_discount_pct, has_free_tier (missing is reported as unknown).

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""
import argparse
import json
import math
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))
from psy_common import add_format_args, die, emit, finding, render_findings  # noqa: E402

DEMO = {"tiers": [{"name": "Starter", "price": 20, "features": 5}, {"name": "Pro", "price": 50, "features": 6},
                  {"name": "Team", "price": 60, "features": 40}], "annual_discount_pct": 5}
H = "internal heuristic (not a published benchmark); test it on your own traffic"


def validate(data):
    if not isinstance(data, dict) or not isinstance(data.get("tiers"), list) or not data["tiers"]:
        die('input must be a JSON object with a non-empty "tiers" list')
    for i, t in enumerate(data["tiers"]):
        if not isinstance(t, dict) or not t.get("name"):
            die(f"tier {i} needs a name")
        for k, lo in (("price", 0.000001), ("features", 0)):
            v = t.get(k)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < lo:
                die(f'tier "{t["name"]}" needs a numeric {k}' + (" > 0" if k == "price" else " >= 0"))
    d = data.get("annual_discount_pct")
    if d is not None and (isinstance(d, bool) or not isinstance(d, (int, float)) or not math.isfinite(d) or not 0 <= d <= 100):
        die("annual_discount_pct must be a number between 0 and 100")


def is_charm(p):
    return round(p) % 10 == 9 or (p % 1 and round(p % 1, 2) in (0.99, 0.95, 0.97))


def analyze(data):
    validate(data)
    tiers = sorted(data["tiers"], key=lambda t: t["price"])
    n = len(tiers)
    f = []
    names = ", ".join(f'{t["name"]} ${t["price"]:g}' for t in tiers)
    if n == 1:
        f.append(finding("tier-count", names, "One tier gives no comparison, so there is no anchor.", "Add a higher and a lower tier around the target plan.", H))
    elif n == 2:
        f.append(finding("tier-count", names, "Two tiers: no middle option to steer toward.", f'Add a third tier priced above {tiers[-1]["name"]} so it becomes the middle choice.', H))
    elif n > 4:
        f.append(finding("tier-count", names, f"{n} tiers invite choice overload.", "Merge to 3-4 tiers; move niche options to a 'Contact sales' row.", "Iyengar & Lepper 2000 (jam study) showed overload in one setting; replication is mixed (Scheibehenne 2010)"))
    hl = [t for t in tiers if t.get("highlighted")]
    if not hl:
        f.append(finding("no-recommended-plan", names, "No tier is marked as recommended.", f'Set "highlighted": true on the tier you want chosen (usually {tiers[n // 2]["name"]}) and label it "Recommended".', "Default/recommendation effect; " + H))
    elif len(hl) > 1:
        f.append(finding("multiple-highlighted", ", ".join(t["name"] for t in hl), "More than one tier is highlighted, which cancels the cue.", "Highlight exactly one tier.", H))
    if n >= 2:
        ratio = tiers[-1]["price"] / tiers[0]["price"]
        if ratio < 2:
            f.append(finding("weak-anchor", f'{tiers[0]["name"]} ${tiers[0]["price"]:g} vs {tiers[-1]["name"]} ${tiers[-1]["price"]:g} ({ratio:.1f}x)',
                             "Top tier is under 2x the cheapest, so it anchors little.", f'Raise {tiers[-1]["name"]} to at least ${tiers[0]["price"] * 2:g} with features that justify it.', H))
    charm = [t for t in tiers if is_charm(t["price"])]
    if charm and len(charm) < n:
        f.append(finding("mixed-price-endings", names, "Some prices end in 9 and some do not, which reads as inconsistent.",
                         "Use one style: all charm (" + ", ".join(f"${round(t['price']) - 1 if round(t['price']) % 10 == 0 else round(t['price'])}" for t in tiers) + ") or all round.", "Left-digit effect (Thomas & Morwitz 2005); " + H))
    for lo, hi in zip(tiers, tiers[1:]):
        if hi["features"] <= lo["features"]:
            f.append(finding("no-upgrade-value", f'{lo["name"]} ${lo["price"]:g}/{lo["features"]} features vs {hi["name"]} ${hi["price"]:g}/{hi["features"]}',
                             f'{hi["name"]} costs more but has no more features than {lo["name"]}.',
                             f'Add at least one feature to {hi["name"]} or lower its price below ${lo["price"]:g}.', H))
    if n >= 3:
        lo, mid = tiers[0], tiers[n // 2] if n == 3 else tiers[1]
        v_lo, v_mid = lo["features"] / lo["price"], mid["features"] / mid["price"]
        if v_mid <= v_lo:
            need = int(v_lo * mid["price"]) + 1
            f.append(finding("middle-not-best-value", f'{lo["name"]} {v_lo:.2f} features/$ vs {mid["name"]} {v_mid:.2f} features/$',
                             f'{mid["name"]} gives no more features per dollar than {lo["name"]}, so the cheap tier wins on value.',
                             f'Give {mid["name"]} at least {need} features at ${mid["price"]:g}, or raise {lo["name"]} price.', "Decoy/asymmetric dominance (Huber, Payne & Puto 1982); " + H))
    d = data.get("annual_discount_pct")
    if d is None:
        f.append(finding("annual-discount-unknown", "annual_discount_pct missing", "No annual discount supplied, so annual billing cannot be assessed.", 'Add "annual_discount_pct" (0 if none).', H))
    elif d == 0:
        f.append(finding("no-annual-discount", "annual_discount_pct: 0", "No annual incentive.", "Offer an annual plan; typical SaaS offers are about 15-20% (heuristic).", H))
    elif d > 30:
        f.append(finding("annual-discount-high", f"annual_discount_pct: {d}", "Over 30% suggests the monthly price is inflated.", "Lower the discount toward 15-25% or lower the monthly price.", H))
    low = tiers[0]["price"]
    return {
        "read": f"{n} tiers; free tier: {data.get('has_free_tier', 'unknown')}; annual discount: {d if d is not None else 'unknown'}",
        "tiers": [{"name": t["name"], "price": t["price"], "features": t["features"], "highlighted": bool(t.get("highlighted"))} for t in tiers],
        "findings": f,
        "paste_ready": f"Per-day framing for the lowest tier: \"${low:g}/month, about ${low / 30:.2f} a day\"",
        "next_actions": [x["fix"] for x in f[:3]],
    }


def text_out(r):
    out = render_findings(r, "Pricing psychology check", [f'Tiers: {"; ".join(t["name"] + " $" + format(t["price"], "g") for t in r["tiers"])}'])
    return out + "\nPaste-ready: " + r["paste_ready"]


def main():
    ap = argparse.ArgumentParser(description="Check a pricing tier structure. Exit 0 clean, 1 findings, 2 unusable input.")
    ap.add_argument("file", nargs="?", help="pricing JSON file")
    ap.add_argument("--demo", action="store_true", help="run on built-in DEMO DATA")
    add_format_args(ap)
    a = ap.parse_args()
    if a.demo:
        data = DEMO
        if a.format == "text":
            print("DEMO DATA (not your pricing)")
    elif a.file:
        try:
            data = json.loads(Path(a.file).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            die(f"{a.file} is not readable JSON ({type(e).__name__})")
    else:
        die("give a pricing JSON file, or --demo")
    emit(analyze(data), a.format, text_out)


if __name__ == "__main__":
    main()
