#!/usr/bin/env python3
"""A/B experiment planner: checks a hypothesis and builds a plan from your numbers.

Requires --hypothesis, --baseline and --mde (no invented defaults). Checks the hypothesis for
a rationale, a measurable metric, an audience, a direction and agreement with --mde, then
emits sample size, timeline, metrics and a paste-ready experiment doc.

Exit codes: 0 plan is sound, 1 findings on the hypothesis or design, 2 unusable input.

Usage:
    python3 scripts/experiment_planner.py --hypothesis "Because 40% of mobile users drop at the form, a 3-field form will raise mobile signup rate by 15%" --baseline 0.08 --mde 0.15 --daily-traffic 3000
"""
import argparse
import json
import math
import re
import sys
from datetime import date, datetime, timedelta
from statistics import NormalDist

ND = NormalDist()
MIN_DAYS, MAX_DAYS = 14, 42  # heuristics: two weekly cycles; contamination risk beyond six weeks

METRICS = [  # (regex, metric); first match wins, word-boundary matched
    (r"sign-?ups?|registration|register", "signup_rate"), (r"purchase|buy|checkout completion|orders?", "purchase_rate"),
    (r"conversion|convert", "conversion_rate"), (r"revenue|arpu|aov", "revenue_per_user"),
    (r"click-?through|ctr|clicks?", "click_through_rate"), (r"retention|retain", "retention_rate"),
    (r"churn", "churn_rate"), (r"activation|activate", "activation_rate"), (r"engagement", "engagement_rate"),
]
GUARDRAILS = {
    "signup_rate": ["page_load_time", "error_rate", "bounce_rate"],
    "conversion_rate": ["average_order_value", "return_rate", "support_tickets"],
    "purchase_rate": ["cart_abandonment_rate", "refund_rate", "customer_satisfaction"],
    "revenue_per_user": ["conversion_rate", "refund_rate", "churn_rate"],
    "click_through_rate": ["bounce_rate", "time_on_page", "scroll_depth"],
    "retention_rate": ["feature_adoption", "support_tickets", "nps"],
    "churn_rate": ["support_tickets", "nps", "revenue_per_user"],
    "engagement_rate": ["session_duration", "error_rate", "churn_rate"],
    "activation_rate": ["time_to_value", "support_tickets", "drop_off_rate"],
}
CATEGORIES = [(r"pric(e|ing)", "pricing"), (r"button|cta|headline|copy|wording", "copy-or-ui"),
              (r"onboarding|checkout|form|flow", "flow"), (r"layout|page|image|colou?r", "layout-or-visual")]
DIRECTION = r"\b(increase|raise|boost|improve|lift|reduce|decrease|lower|cut|drive|grow)\w*"


class InputError(Exception):
    pass


def sample_size(baseline, mde, alpha, power=0.80):
    p1, p2 = baseline, baseline * (1 + mde)
    if p2 >= 1:
        raise InputError(f"baseline {baseline} with relative lift {mde} gives a rate of {p2:.3f} >= 1; lower --mde")
    za, zb = ND.inv_cdf(1 - alpha / 2), ND.inv_cdf(power)
    pb = (p1 + p2) / 2
    num = (za * math.sqrt(2 * pb * (1 - pb)) + zb * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2
    return math.ceil(num / (p2 - p1) ** 2)


def first(patterns, text):
    for rx, val in patterns:
        if re.search(r"\b(" + rx + r")\b", text):
            return val
    return None


def check_hypothesis(h, mde):
    t = h.lower()
    f = []

    def add(rule, msg, fix):
        f.append({"rule": rule, "input": h, "message": msg, "fix": fix})
    if not re.search(r"\b(because|since|based on|data shows?|we (saw|observed))\b", t):
        add("rationale", "no observation or data point behind the idea",
            'Start with the evidence: "Because <observation>, we believe <change> will <outcome> for <audience>".')
    if not re.search(DIRECTION, t):
        add("direction", "no expected direction of change (increase / reduce ...)",
            "State the direction and size, e.g. 'will raise <metric> by 15%'.")
    metric = first(METRICS, t)
    if metric is None:
        add("metric", "no measurable primary metric recognised in the text",
            "Name one primary metric (signup rate, purchase rate, click-through rate, retention ...).")
    if not re.search(r"\b(users?|visitors?|customers?|shoppers?|mobile|desktop|new|returning|trial|free|paid|segment)\b", t):
        add("audience", "no audience named", "Say who sees the change, e.g. 'for new mobile visitors'.")
    pcts = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*%", h)]
    if pcts and all(abs(x - mde * 100) > 1e-9 for x in pcts):
        add("mde-mismatch", f"hypothesis claims {', '.join(f'{x:g}%' for x in pcts)} but --mde is {mde * 100:g}%",
            f"Make them agree: use --mde {pcts[0] / 100:g} or rewrite the claim as {mde * 100:g}%.")
    if len(re.findall(r"\band\b", t)) >= 3 and len(re.findall(DIRECTION, t)) >= 2:
        add("multiple-changes", "hypothesis bundles several changes or outcomes",
            "Split into one change and one primary metric per experiment.")
    return f, metric


def build(a):
    h = a.hypothesis.strip()
    findings, metric = check_hypothesis(h, a.mde)
    t = h.lower()
    category = first(CATEGORIES, t) or "unclassified"
    adj = a.alpha / (a.variants - 1) if a.variants > 2 else a.alpha
    n = sample_size(a.baseline, a.mde, adj)
    total = n * a.variants
    days = max(MIN_DAYS, math.ceil(total / a.daily_traffic)) if a.daily_traffic > 0 else None
    raw_days = math.ceil(total / a.daily_traffic) if a.daily_traffic > 0 else None
    start = a.start_date or (date.today() + timedelta(days=3))
    end = start + timedelta(days=days) if days else None
    risks = []
    if raw_days and raw_days > MAX_DAYS:
        findings.append({"rule": "duration", "input": f"--daily-traffic {a.daily_traffic} --baseline {a.baseline} --mde {a.mde}",
                         "message": f"needs {raw_days} days; limit is {MAX_DAYS} (heuristic)",
                         "fix": "Raise --mde (bolder change), widen the eligible audience, or validate qualitatively first. "
                                "Check feasibility with: python3 scripts/sample_size_calculator.py --baseline "
                                f"{a.baseline} --mde {a.mde} --daily-traffic {a.daily_traffic}"})
    if category == "pricing":
        risks.append("Pricing tests change price perception; use a conservative split and add revenue guardrails.")
    if a.baseline < 0.02:
        risks.append(f"Baseline {a.baseline:.2%} is low (heuristic cutoff 2%), so samples are large; consider a higher-funnel metric.")
    guard = GUARDRAILS.get(metric, [])
    plan = {
        "hypothesis": h, "category": category,
        "design": {"variants": a.variants, "split": "equal", "assignment": "sticky user-id hash"},
        "metrics": {"primary": metric or "UNDEFINED", "guardrails": guard},
        "sample_size": {"per_variant": n, "total": total, "baseline_rate": a.baseline, "mde_relative": a.mde,
                        "mde_absolute": round(a.baseline * a.mde, 6), "alpha": a.alpha, "adjusted_alpha": round(adj, 6), "power": 0.80},
        "timeline": {"start": str(start), "run_days": days, "end": str(end) if end else None},
        "risks": risks,
    }
    return plan, findings


def render(plan, findings):
    s, t, m = plan["sample_size"], plan["timeline"], plan["metrics"]
    L = [f"Experiment plan ({plan['category']}, {plan['design']['variants']} variants)",
         f"  Primary metric: {m['primary']}   Guardrails: {', '.join(m['guardrails']) or 'none suggested; choose your own'}",
         f"  Sample: {s['per_variant']:,} per variant, {s['total']:,} total (baseline {s['baseline_rate']:.2%}, "
         f"MDE {s['mde_relative']:.0%} relative = {s['mde_absolute']:.4f} absolute, alpha {s['adjusted_alpha']}, power {s['power']})"]
    L.append(f"  Timeline: {t['start']} to {t['end']} ({t['run_days']} days)" if t["run_days"]
             else "  Timeline: not estimated (pass --daily-traffic)")
    L += [f"  Risk: {r}" for r in plan["risks"]]
    for f in findings:
        L += ["", f"FINDING [{f['rule']}] {f['input']!r}: {f['message']}", f"  Fix: {f['fix']}"]
    L += ["", "EXPERIMENT DOC (paste-ready)", "",
          f"## Experiment: {plan['hypothesis']}", "",
          f"- Dates: {t['start']} to {t['end'] or 'TBD'}", "- Owner: <name>",
          f"- Primary metric: {m['primary']} (baseline {s['baseline_rate']:.2%}, MDE {s['mde_relative']:.0%})",
          f"- Guardrails: {', '.join(m['guardrails']) or '<choose>'}",
          f"- Planned sample: {s['total']:,} ({s['per_variant']:,} per variant)",
          "- Control: <describe current experience>", "- Variant: <describe the change>",
          "- Result: control <X>% vs variant <Y>% (p=<Z>), guardrails <clear/violated>",
          "- Decision: <ship / keep control / iterate>", "",
          "PRE-LAUNCH: tracking verified in both arms; no overlapping test on the surface; no peeking before the planned sample."]
    L += ["", f"FIX {len(findings)} issue(s)" if findings else "PASS: hypothesis and design are sound"]
    return "\n".join(L)


def main(argv=None):
    p = argparse.ArgumentParser(description="Check an A/B hypothesis and generate an experiment plan.",
                                epilog="Exit codes: 0 sound, 1 findings, 2 unusable input.")
    p.add_argument("--hypothesis", "-H", required=True, help="hypothesis text")
    p.add_argument("--baseline", "-b", type=float, required=True, help="baseline conversion rate, 0-1 exclusive")
    p.add_argument("--mde", "-m", type=float, required=True, help="minimum detectable effect, relative lift (0.15 = +15%%)")
    p.add_argument("--alpha", "-a", type=float, default=0.05, help="significance level (default 0.05)")
    p.add_argument("--daily-traffic", "-d", type=int, default=0, help="daily eligible visitors")
    p.add_argument("--variants", "-v", type=int, default=2, help="variants including control (default 2)")
    p.add_argument("--start-date", type=lambda s: datetime.strptime(s, "%Y-%m-%d").date(), help="YYYY-MM-DD (default: today + 3 days)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args(argv)
    fmt = "json" if a.json else a.format
    try:
        if len(a.hypothesis.strip()) < 10:
            raise InputError("--hypothesis is empty or too short to evaluate")
        if not 0 < a.baseline < 1:
            raise InputError(f"--baseline must be between 0 and 1 exclusive, got {a.baseline}")
        if a.mde <= 0:
            raise InputError(f"--mde must be positive, got {a.mde}")
        if not 0 < a.alpha < 1:
            raise InputError("--alpha must be between 0 and 1 exclusive")
        if a.variants < 2 or a.daily_traffic < 0:
            raise InputError("--variants must be >= 2 and --daily-traffic >= 0")
        plan, findings = build(a)
    except InputError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    if fmt == "json":
        print(json.dumps({"verdict": "FIX" if findings else "PASS", "plan": plan, "findings": findings,
                          "next_actions": [f["fix"] for f in findings][:3]}, indent=2))
    else:
        print(render(plan, findings))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
