#!/usr/bin/env python3
"""Credit Card Requirement Analyzer - decide whether a trial should ask for a card.

Reads your business metrics, weighs six factors (an internal heuristic, not a measured
model) and compares the result with your current setup. It also computes the break-even
trial-to-paid rate for switching, from YOUR numbers; it does not assume how many signups
a card gate removes, so it shows three illustrative volume changes.

Usage:
    python3 cc_requirement_analyzer.py business.json
    python3 cc_requirement_analyzer.py business.json --format json

Input (all required except support_cost_per_trial):
    {"metrics": {"current_model": "cc_free", "acv_monthly": 49,
     "monthly_trial_signups": 1200, "current_trial_to_paid_pct": 6,
     "product_complexity": "medium", "sales_motion": "product_led",
     "target_audience": "smb", "competitors_require_cc": false,
     "support_cost_per_trial": 2}}
current_model: cc_required | cc_free | zero_charge
product_complexity: simple | medium | complex
sales_motion: product_led | sales_assisted
target_audience: smb | mid_market | enterprise

Exit codes: 0 recommendation matches your current model, 1 it recommends a change, 2 unusable input.
"""

import argparse
import json
import sys

ENUMS = {
    "current_model": ("cc_required", "cc_free", "zero_charge"),
    "product_complexity": ("simple", "medium", "complex"),
    "sales_motion": ("product_led", "sales_assisted"),
    "target_audience": ("smb", "mid_market", "enterprise"),
}
VOLUME_SCENARIOS = (20, 40, 60)  # illustrative % of signups lost when a card is required


class BadInput(Exception):
    pass


def load(path):
    try:
        if path == "-":
            data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        else:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
    except FileNotFoundError:
        raise BadInput(f"file not found: {path}")
    except (OSError, UnicodeDecodeError) as exc:
        raise BadInput(f"cannot read {path}: {exc}")
    except json.JSONDecodeError as exc:
        raise BadInput(f"invalid JSON in {path}: {exc}")
    if not isinstance(data, dict) or not isinstance(data.get("metrics"), dict):
        raise BadInput('top level must be an object with a "metrics" object')
    return data["metrics"]


def num(m, key, positive=True, maximum=None):
    v = m.get(key)
    if v is None:
        raise BadInput(f'metrics.{key} is required')
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise BadInput(f"metrics.{key} must be a number (got {v!r})")
    if v < 0 or (positive and v == 0) or (maximum is not None and v > maximum):
        raise BadInput(f"metrics.{key} out of range (got {v})")
    return float(v)


def analyze(m):
    acv = num(m, "acv_monthly")
    signups = num(m, "monthly_trial_signups")
    rate = num(m, "current_trial_to_paid_pct", maximum=100)
    for k, allowed in ENUMS.items():
        if m.get(k) not in allowed:
            raise BadInput(f"metrics.{k} must be one of {', '.join(allowed)} (got {m.get(k)!r})")
    comp_cc = m.get("competitors_require_cc")
    if not isinstance(comp_cc, bool):
        raise BadInput("metrics.competitors_require_cc must be true or false")
    support = m.get("support_cost_per_trial")
    if support is not None:
        support = num(m, "support_cost_per_trial", positive=False)

    f, score = [], 0

    def add(factor, direction, weight, reason):
        nonlocal score
        f.append({"factor": factor, "direction": direction, "weight": weight, "reason": reason})
        score += weight if direction == "CC-required" else -weight if direction == "CC-free" else 0

    if acv >= 100:
        add(f"acv_monthly = ${acv:g}", "CC-required", 2, "at $100+/month buyers expect to commit a card")
    else:
        add(f"acv_monthly = ${acv:g}", "CC-free", 2, "under $100/month, card friction is large relative to price")
    c = m["product_complexity"]
    if c == "simple":
        add("product_complexity = simple", "CC-required", 1, "value shows before the trial ends")
    elif c == "complex":
        add("product_complexity = complex", "CC-free", 2, "users need time to explore; a card gate blocks that")
    else:
        add("product_complexity = medium", "Neutral", 0, "could go either way; test it")
    if m["sales_motion"] == "sales_assisted":
        add("sales_motion = sales_assisted", "CC-required", 1, "sales can work fewer, better-qualified leads")
    else:
        add("sales_motion = product_led", "CC-free", 2, "self-serve growth depends on signup volume")
    a = m["target_audience"]
    if a == "enterprise":
        add("target_audience = enterprise", "CC-required", 1, "card friction is small next to deal size")
    elif a == "smb":
        add("target_audience = smb", "CC-free", 2, "SMB visitors browse; a card gate loses more of them")
    else:
        add("target_audience = mid_market", "Neutral", 0, "no strong lean")
    if comp_cc:
        add("competitors_require_cc = true", "CC-required", 1, "a card is the market norm")
    else:
        add("competitors_require_cc = false", "CC-free", 2, "requiring a card puts you behind the market norm")
    if support is not None:
        if support > acv * 0.1:
            add(f"support_cost_per_trial = ${support:g}", "CC-required", 1,
                f"over 10% of monthly price (${acv * 0.1:g}); fewer trials means less support load")
        else:
            add(f"support_cost_per_trial = ${support:g}", "Neutral", 0, "under 10% of monthly price")

    rec = "cc_required" if score >= 3 else "cc_free" if score <= -3 else "zero_charge"
    conf = "high" if abs(score) >= 5 else "medium" if abs(score) >= 3 else "low (A/B test before switching)"

    cur = m["current_model"]
    scenarios = []
    for d in VOLUME_SCENARIOS:
        keep = 1 - d / 100
        if cur == "cc_free":
            need = rate / keep
            scenarios.append({"signup_change_pct": -d, "break_even_trial_to_paid_pct": round(need, 1),
                              "paying_customers_now": round(signups * rate / 100, 1),
                              "note": f"If a card removes {d}% of signups, trial-to-paid must reach "
                                      f"{need:.1f}% (from {rate:g}%) just to keep the same paying customers."
                                      if need <= 100 else
                                      f"If a card removes {d}% of signups, break-even needs more than 100% trial-to-paid: not achievable."})
        else:
            need = rate * keep
            scenarios.append({"signup_change_pct": round((1 / keep - 1) * 100, 1),
                              "break_even_trial_to_paid_pct": round(need, 1),
                              "paying_customers_now": round(signups * rate / 100, 1),
                              "note": f"If dropping the card raises signups by {(1 / keep - 1) * 100:.0f}% "
                                      f"(the inverse of a {d}% loss), you break even while trial-to-paid stays above {need:.1f}% (now {rate:g}%)."})
    paste = {
        "cc_required": ["You won't be charged until {trial_end_date}.", "Cancel anytime before {trial_end_date}.",
                        "We'll email you 3 days before your trial ends."],
        "cc_free": ["No credit card required.", "Start with email or SSO only.",
                    "Upgrade prompt after the activation event, not at signup."],
        "zero_charge": ["Card required, $0.00 due today.", "Your trial ends {trial_end_date}; cancel anytime before.",
                        "We'll email you 3 days before your first charge."],
    }[rec]
    actions = []
    if rec != cur:
        actions.append(f"Test {rec} against your current {cur} as an A/B split on new signups; judge on paying customers, not signups.")
    actions.append("Break-even check: compare the table above with the signup change your split test measures.")
    return {
        "current_model": cur, "recommendation": rec, "confidence": conf, "heuristic_score": score,
        "matches_current": rec == cur, "factors": f, "break_even": scenarios,
        "paste_ready_copy": paste, "next_actions": actions[:3],
        "basis": "factor weights are an internal heuristic; break-even rows are arithmetic on your inputs; "
                 "volume scenarios (20/40/60%) are illustrative, not benchmarks",
    }


def format_text(r):
    head = ("PASS: recommendation matches your current model (" + r["current_model"] + ")"
            if r["matches_current"] else
            f"CHANGE: recommend {r['recommendation']} (you run {r['current_model']})")
    out = [head, f"Confidence: {r['confidence']} (heuristic score {r['heuristic_score']:+d})", "", "Factors:"]
    for x in r["factors"]:
        out.append(f"  - {x['factor']} -> {x['direction']}: {x['reason']}")
    out += ["", "Break-even (arithmetic on your numbers; scenarios are illustrative):"]
    out += [f"  - {s['note']}" for s in r["break_even"]]
    out += ["", "Paste-ready trial copy:"] + [f"  {c}" for c in r["paste_ready_copy"]]
    out += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    out += ["", "Basis: " + r["basis"]]
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Recommend whether a trial signup should require a credit card.")
    p.add_argument("input_file", help="JSON file with a metrics object")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    try:
        r = analyze(load(a.input_file))
    except BadInput as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else format_text(r))
    return 0 if r["matches_current"] else 1


if __name__ == "__main__":
    sys.exit(main())
