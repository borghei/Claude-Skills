#!/usr/bin/env python3
"""Proposal Cost Estimator.

Price a project from YOUR rate and hours: markup, phase split, payment schedule, timeline and
contingency. Inputs come from flags or an --input JSON file; the phase split, productive hours per
week and contingency are heuristics you can override, and the output lists them as assumptions.

Exit codes: 0 estimate fits the checks you supplied, 1 a check fails (over budget, below your
minimum effective rate), 2 unusable input.
"""
import argparse
import json
import math
import sys

PHASES = ["Discovery & Planning", "Development", "Testing & QA", "Launch & Handoff", "Post-Launch Support"]
WEIGHTS = [0.10, 0.50, 0.20, 0.15, 0.05]  # heuristic split, override with --weights


class OneLineParser(argparse.ArgumentParser):
    def error(self, message):
        print("ERROR: %s" % message, file=sys.stderr)
        sys.exit(2)


class InputError(Exception):
    pass


def finite(text):
    v = float(text)
    if not math.isfinite(v):
        raise argparse.ArgumentTypeError("%r is not a finite number" % text)
    return v


def estimate(rate, hours, n, markup, cur, hpw, buffer_pct, weights, budget, min_rate):
    base = rate * hours
    total = base * (1 + markup / 100.0)
    w = weights[:n]
    s = sum(w)
    w = [x / s for x in w]
    phases, acc_h, acc_c = [], 0.0, 0.0
    for i, (name, x) in enumerate(zip(PHASES[:n], w)):
        last = i == n - 1
        ph = round(hours - acc_h, 1) if last else round(hours * x, 1)
        pc = round(total - acc_c, 2) if last else round(total * x, 2)
        acc_h += ph
        acc_c += pc
        phases.append({"phase": i + 1, "name": name, "weight_pct": round(x * 100, 1), "hours": ph, "cost": pc})
    if n >= 3:
        sched = [("Contract signing (50%)", 0.5), ("Beta delivery (25%)", 0.25), ("Final acceptance (25%)", 0.25)]
    else:
        sched = [("Contract signing (50%)", 0.5), ("Final delivery (50%)", 0.5)]
    pay = [{"event": e, "amount": round(total * f, 2)} for e, f in sched]
    pay[-1]["amount"] = round(total - sum(p["amount"] for p in pay[:-1]), 2)
    buf_h = round(hours * buffer_pct / 100.0, 1)
    buf_c = round(buf_h * rate * (1 + markup / 100.0), 2)
    eff = total / hours
    findings = []
    if budget is not None and total > budget:
        cut = max(0.0, (total - budget) / (rate * (1 + markup / 100.0)))
        findings.append({"check": "budget", "quote": "total %s %.2f vs budget %s %.2f" % (cur, total, cur, budget),
                         "rule": "total exceeds the --budget you gave",
                         "fix": "Cut about %.0f hours of scope (to %.0f h) or raise the budget to %.2f; list the cut items as out of scope." % (
                             cut, hours - cut, total)})
    elif budget is not None and total + buf_c > budget:
        findings.append({"check": "budget_with_contingency", "quote": "total with %.0f%% contingency %s %.2f vs budget %s %.2f" % (
            buffer_pct, cur, total + buf_c, cur, budget),
            "rule": "total fits the budget but total plus contingency does not",
            "fix": "Quote a fixed price of %.2f only if you absorb overruns, otherwise agree a change-order clause for work beyond %.0f hours." % (total, hours)})
    if min_rate is not None and eff < min_rate:
        need = min_rate / rate * 100 - 100
        findings.append({"check": "min_effective_rate", "quote": "effective rate %.2f/h vs minimum %.2f/h" % (eff, min_rate),
                         "rule": "effective hourly rate (rate x markup) is below the minimum you set",
                         "fix": "Raise the markup to at least %.1f%% or the hourly rate to %.2f." % (need, min_rate / (1 + markup / 100.0))})
    acts = [f["fix"] for f in findings][:3]
    return {"inputs": {"hourly_rate": rate, "hours": hours, "phases": n, "markup_pct": markup, "currency": cur},
            "cost": {"base": round(base, 2), "markup": round(total - base, 2), "total": round(total, 2),
                     "effective_hourly_rate": round(eff, 2),
                     "true_margin_pct_of_price": round((total - base) / total * 100, 1)},
            "phases": phases, "payment_schedule": pay,
            "timeline": {"weeks": math.ceil(hours / hpw), "productive_hours_per_week": hpw},
            "contingency": {"pct": buffer_pct, "hours": buf_h, "cost": buf_c, "total_with_contingency": round(total + buf_c, 2)},
            "assumptions": ["Phase split %s is a heuristic (override with --weights)." % "/".join(str(round(x * 100)) for x in w),
                            "%g productive hours per week and %g%% contingency are heuristics (--hours-per-week, --contingency)." % (hpw, buffer_pct),
                            "Payment schedule 50/25/25 is a common convention, not a rule; adapt it to the client's terms.",
                            "Markup is a percentage on cost: %g%% markup is a %.1f%% margin on price." % (markup, (total - base) / total * 100)],
            "findings": findings, "next_actions": acts,
            "verdict": "PASS" if not findings else "FIX %d issue%s" % (len(findings), "" if len(findings) == 1 else "s")}


def text_out(r):
    c = r["inputs"]["currency"]
    k = r["cost"]
    L = ["Proposal cost estimate (%s)" % c,
         "Read: rate %.2f, %.1f hours, %d phases, markup %g%%" % (r["inputs"]["hourly_rate"], r["inputs"]["hours"],
                                                              r["inputs"]["phases"], r["inputs"]["markup_pct"]),
         "Base %s %s | Markup %s %s | Total %s %s | Effective rate %s %s/h" % (
             c, format(k["base"], ",.2f"), c, format(k["markup"], ",.2f"), c, format(k["total"], ",.2f"),
             c, format(k["effective_hourly_rate"], ",.2f")), "", "Phases:"]
    for p in r["phases"]:
        L.append("  %d. %-22s %7.1f h  %s %12s  (%.1f%%)" % (p["phase"], p["name"], p["hours"], c, format(p["cost"], ",.2f"), p["weight_pct"]))
    L.append("Payment schedule:")
    for p in r["payment_schedule"]:
        L.append("  %-26s %s %s" % (p["event"], c, format(p["amount"], ",.2f")))
    t, g = r["timeline"], r["contingency"]
    L.append("Timeline: about %d weeks at %g productive h/week" % (t["weeks"], t["productive_hours_per_week"]))
    L.append("Contingency %g%%: %.1f h, %s %s; total with contingency %s %s" % (
        g["pct"], g["hours"], c, format(g["cost"], ",.2f"), c, format(g["total_with_contingency"], ",.2f")))
    L.append("\nAssumptions (heuristics, not benchmarks):")
    L += ["  - " + a for a in r["assumptions"]]
    for f in r["findings"]:
        L += ["\n[%s] %s" % (f["check"].upper(), f["quote"]), "  Rule: " + f["rule"], "  Fix: " + f["fix"]]
    if r["next_actions"]:
        L.append("\nNext actions:")
        L += ["  %d. %s" % (i, x) for i, x in enumerate(r["next_actions"], 1)]
    L.append("\n" + r["verdict"])
    return "\n".join(L)


def num(d, key, default=None):
    v = d.get(key)
    if v is None:
        v = default
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise InputError("%s must be a number, got %r" % (key, v))
    if not math.isfinite(float(v)):
        raise InputError("%s must be a finite number, got %r" % (key, v))
    return float(v)


def main(argv=None):
    p = OneLineParser(description="Price a project from your rate and hours; check it against a budget and a minimum rate.")
    p.add_argument("--input", help='JSON file with the same fields as the flags, e.g. {"hourly_rate":150,"hours":200}')
    p.add_argument("--hourly-rate", type=finite, help="hourly rate")
    p.add_argument("--hours", type=finite, help="estimated total hours")
    p.add_argument("--phases", type=int, help="number of phases, 1-5 (default 3)")
    p.add_argument("--markup", "--margin", dest="markup", type=finite, help="markup %% on cost (default 20; --margin is a legacy alias, it is a markup)")
    p.add_argument("--currency", help="currency code (default USD)")
    p.add_argument("--hours-per-week", type=finite, help="productive hours per week (default 30, heuristic)")
    p.add_argument("--contingency", type=finite, help="contingency %% of hours (default 15, heuristic)")
    p.add_argument("--weights", help="comma-separated phase weights, one per phase (default 10,50,20,15,5)")
    p.add_argument("--budget", type=finite, help="client budget; exit 1 if the quote exceeds it")
    p.add_argument("--min-rate", type=finite, help="minimum effective hourly rate; exit 1 if below")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args(argv)
    try:
        d = {}
        if a.input:
            try:
                with open(a.input, encoding="utf-8") as fh:
                    d = json.load(fh)
            except OSError as e:
                raise InputError("cannot read %s: %s" % (a.input, e.strerror))
            except ValueError as e:
                raise InputError("invalid JSON in %s: %s" % (a.input, e))
            if not isinstance(d, dict):
                raise InputError("%s must hold a JSON object" % a.input)
        known = {"hourly_rate", "hours", "phases", "markup", "margin", "currency", "hours_per_week", "contingency",
                 "budget", "min_rate", "weights"}
        ignored = sorted(k for k in d if k not in known)
        pick = lambda flag, key: flag if flag is not None else d.get(key)
        d2 = {"hourly_rate": pick(a.hourly_rate, "hourly_rate"), "hours": pick(a.hours, "hours"),
              "phases": pick(a.phases, "phases"), "markup": pick(a.markup, "markup"),
              "hours_per_week": pick(a.hours_per_week, "hours_per_week"), "contingency": pick(a.contingency, "contingency"),
              "budget": pick(a.budget, "budget"), "min_rate": pick(a.min_rate, "min_rate")}
        rate, hours = num(d2, "hourly_rate"), num(d2, "hours")
        if rate is None or hours is None:
            raise InputError("hourly rate and hours are required (--hourly-rate/--hours or --input file)")
        if rate <= 0 or hours <= 0:
            raise InputError("hourly rate and hours must be positive")
        n = int(num(d2, "phases", 3))
        if not 1 <= n <= 5:
            raise InputError("phases must be between 1 and 5, got %d" % n)
        markup, hpw, cont = num(d2, "markup", 20), num(d2, "hours_per_week", 30), num(d2, "contingency", 15)
        if markup < 0:
            raise InputError("markup must be 0 or more, got %g (a negative markup prices the work below cost)" % markup)
        if hpw <= 0 or cont < 0:
            raise InputError("hours-per-week must be positive and contingency not negative")
        weights = WEIGHTS
        if a.weights:
            try:
                weights = [float(x) / 100.0 for x in a.weights.split(",")]
            except ValueError:
                raise InputError("--weights must be comma-separated numbers")
            if len(weights) < n or any(x <= 0 for x in weights[:n]):
                raise InputError("--weights needs %d positive numbers" % n)
        cur = a.currency or d.get("currency") or "USD"
        r = estimate(rate, hours, n, markup, str(cur), hpw, cont, weights, num(d2, "budget"), num(d2, "min_rate"))
    except InputError as e:
        print("ERROR: %s" % e, file=sys.stderr)
        return 2
    r["ignored_keys"] = ignored
    if ignored:
        r["assumptions"].append("Ignored unknown input keys: %s." % ", ".join(ignored))
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else text_out(r))
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
