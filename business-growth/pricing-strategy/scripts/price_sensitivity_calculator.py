#!/usr/bin/env python3
"""Price Sensitivity Calculator - Van Westendorp Price Sensitivity Meter.

Reads survey responses (too_cheap, bargain, expensive, too_expensive per respondent)
and computes the four standard intersections:
    OPP  optimal price point        too cheap x too expensive
    IDP  indifference price point   cheap (bargain) x expensive
    PMC  point of marginal cheapness   too cheap x not cheap
    PME  point of marginal expensiveness  too expensive x not expensive
The range PMC..PME is the acceptable range.

Usage:
    python3 price_sensitivity_calculator.py survey.json
    python3 price_sensitivity_calculator.py survey.json --format json

Input (JSON): {"responses": [{"too_cheap": 5, "bargain": 12, "expensive": 25, "too_expensive": 40}, ...],
               "planned_price": 29}     # planned_price optional; checked against the range
Exit codes: 0 clean, 1 findings, 2 unusable input (fewer than 10 usable responses, bad JSON, ...).
"""

import argparse
import json
import statistics
import sys

from pricing_io import InputError, finding, is_num, load_json_object, render_findings

KEYS = ("too_cheap", "bargain", "expensive", "too_expensive")
MIN_RESPONSES = 10   # below this the curves are meaningless
RECOMMENDED = 30     # sample-size rule of thumb used in this skill's SKILL.md (heuristic)
MAX_BAD_ORDER = 0.20  # heuristic


def curve(values, grid, descending):
    n = len(values)
    if descending:  # share whose answer is >= price
        return [100.0 * sum(1 for v in values if v >= p) / n for p in grid]
    return [100.0 * sum(1 for v in values if v <= p) / n for p in grid]


def cross(xs, a, b):
    """x where curve a crosses curve b (first sign change; midpoint of a tie plateau)."""
    for i in range(len(xs) - 1):
        d1, d2 = a[i] - b[i], a[i + 1] - b[i + 1]
        if d1 == 0 and d2 == 0:
            continue
        if d1 == 0:
            j = i
            while j + 1 < len(xs) and a[j + 1] - b[j + 1] == 0:
                j += 1
            return (xs[i] + xs[j]) / 2
        if d1 * d2 < 0:
            t = d1 / (d1 - d2)
            return xs[i] + t * (xs[i + 1] - xs[i])
    return None


def analyze(data):
    raw = data.get("responses")
    if not isinstance(raw, list):
        raise InputError("input needs a 'responses' list")
    usable, skipped, bad_order = [], [], []
    for i, r in enumerate(raw, 1):
        if not isinstance(r, dict) or not all(k in r and is_num(r[k]) and r[k] >= 0 for k in KEYS):
            skipped.append(i)
            continue
        usable.append((i, r))
        if not (r["too_cheap"] <= r["bargain"] <= r["expensive"] <= r["too_expensive"]):
            bad_order.append((i, r))
    if len(usable) < MIN_RESPONSES:
        raise InputError(f"only {len(usable)} usable responses of {len(raw)} (need at least {MIN_RESPONSES}; "
                         f"each needs numeric non-negative {', '.join(KEYS)})")
    planned = data.get("planned_price")
    if planned is not None and (not is_num(planned) or planned <= 0):
        raise InputError("planned_price must be a positive number")

    cols = {k: [r[k] for _, r in usable] for k in KEYS}
    allv = [v for c in cols.values() for v in c]
    lo, hi = min(allv), max(allv)
    if hi == lo:
        raise InputError("all answers are the same price; no curves can be drawn")
    N = 400
    grid = [lo + (hi - lo) * i / N for i in range(N + 1)]
    too_cheap = curve(cols["too_cheap"], grid, True)
    cheap = curve(cols["bargain"], grid, True)
    not_cheap = [100 - x for x in cheap]
    expensive = curve(cols["expensive"], grid, False)
    not_exp = [100 - x for x in expensive]
    too_exp = curve(cols["too_expensive"], grid, False)

    pts = {"OPP": cross(grid, too_cheap, too_exp), "IDP": cross(grid, cheap, expensive),
           "PMC": cross(grid, too_cheap, not_cheap), "PME": cross(grid, too_exp, not_exp)}
    pts = {k: (round(v, 2) if v is not None else None) for k, v in pts.items()}

    findings = []
    n = len(usable)
    if n < RECOMMENDED:
        findings.append(finding(
            "small-sample", f"{n} usable respondents", f"{RECOMMENDED}+ recommended (rule of thumb used in this skill)",
            f"Collect {RECOMMENDED - n} more responses before setting a price; treat the numbers below as directional."))
    if bad_order:
        r0 = bad_order[0][1]
        share = len(bad_order) / n
        sev = share > MAX_BAD_ORDER
        findings.append(finding(
            "answers-out-of-order",
            f"{len(bad_order)} of {n} responses break too_cheap <= bargain <= expensive <= too_expensive; "
            f"e.g. response {bad_order[0][0]}: {json.dumps({k: r0[k] for k in KEYS})}",
            f"more than {int(MAX_BAD_ORDER * 100)}% inverted means the survey was misread" if sev else "any inverted answer should be dropped or re-asked",
            "Drop or re-ask these respondents; re-run on the cleaned file." + (" Check the question wording." if sev else ""),
            "Van Westendorp method requires the four answers to ascend"))
    for k, v in pts.items():
        if v is None:
            findings.append(finding(
                f"no-{k.lower()}", f"{k} curves never cross in the {lo:g}-{hi:g} answer range", "intersection required",
                "Widen the survey price range or collect more responses.", "Van Westendorp method"))
    if pts["PMC"] is not None and pts["PME"] is not None and pts["PMC"] > pts["PME"]:
        findings.append(finding(
            "range-inverted", f"PMC {pts['PMC']} > PME {pts['PME']}", "PMC must not exceed PME",
            "Responses are too noisy or mixed across segments; analyse segments separately.", "Van Westendorp method"))
    if planned is not None and pts["PMC"] is not None and pts["PME"] is not None:
        mid = pts["IDP"] if pts["IDP"] is not None else pts["OPP"]
        if planned < pts["PMC"]:
            findings.append(finding("below-range", f"planned_price {planned:g} < PMC {pts['PMC']}",
                                    "price should be inside PMC..PME",
                                    f"Raise to about {mid if mid is not None else pts['PMC']}; this price signals low quality to this sample.",
                                    "Van Westendorp method"))
        elif planned > pts["PME"]:
            findings.append(finding("above-range", f"planned_price {planned:g} > PME {pts['PME']}",
                                    "price should be inside PMC..PME",
                                    f"Lower to {pts['PME']} or below (about {mid if mid is not None else pts['PME']} is the indifference point), or prove extra value to this segment.",
                                    "Van Westendorp method"))

    med = {k + "_median": round(statistics.median(cols[k]), 2) for k in KEYS}
    verdict = f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}" if findings else "PASS"
    if not findings:
        verdict += f": acceptable range ${pts['PMC']:.2f} to ${pts['PME']:.2f}, optimal ${pts['OPP']:.2f}"
    nxt = []
    if n < RECOMMENDED:
        nxt.append(f"Get to {RECOMMENDED}+ respondents.")
    if pts["PMC"] is not None and pts["PME"] is not None:
        nxt.append(f"Test price points inside ${pts['PMC']:.2f}-${pts['PME']:.2f}, starting near IDP/OPP, in an A/B or pilot.")
    nxt.append("Re-run per segment (SMB vs enterprise) if answers are spread widely.")
    art = None
    if all(v is not None for v in pts.values()):
        art = (f"| Point | Price |\n|---|---|\n| PMC (marginal cheapness) | ${pts['PMC']:.2f} |\n"
               f"| OPP (optimal) | ${pts['OPP']:.2f} |\n| IDP (indifference) | ${pts['IDP']:.2f} |\n"
               f"| PME (marginal expensiveness) | ${pts['PME']:.2f} |")
    return {"verdict": verdict,
            "read": {"responses_total": len(raw), "responses_used": n, "skipped_unparseable": skipped[:10],
                     "skipped_count": len(skipped), "out_of_order_count": len(bad_order), **med},
            "key_price_points": pts, "findings": findings, "next_actions": nxt[:3], "artifact_markdown": art}


def to_text(r):
    rd = r["read"]
    out = [r["verdict"], "",
           f"Read: {rd['responses_used']} of {rd['responses_total']} responses used; {rd['skipped_count']} unparseable; "
           f"{rd['out_of_order_count']} out of order",
           "Medians: " + ", ".join(f"{k[:-7]} {rd[k]:g}" for k in rd if k.endswith("_median")), ""]
    if r["artifact_markdown"]:
        out += [r["artifact_markdown"], ""]
    else:
        out += ["Price points: " + ", ".join(f"{k}={v}" for k, v in r["key_price_points"].items()), ""]
    if r["findings"]:
        out.append("Findings:")
        out += render_findings(r["findings"])
        out.append("")
    out.append("Next actions:")
    out += [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Van Westendorp Price Sensitivity Meter calculator.")
    p.add_argument("input", nargs="?", help="JSON file, or - for stdin")
    p.add_argument("--input", dest="input_opt", help="same as the positional argument")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.input_opt or a.input
    try:
        if not path:
            raise InputError("no input file given (pass a JSON file or - for stdin)")
        res = analyze(load_json_object(path))
    except InputError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if (a.json or a.format == "json") else to_text(res))
    return 1 if res["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
