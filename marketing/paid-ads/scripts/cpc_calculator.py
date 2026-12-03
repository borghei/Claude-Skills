#!/usr/bin/env python3
"""
CPC / CPA / ROAS Calculator

Computes paid-ads metrics from your campaign numbers and judges them against YOUR targets
(target CPA, target ROAS, gross margin). It ships no industry benchmark table: a metric is only
judged when you give the target to judge it by. A metric whose inputs are missing is reported
as "not computed", never as 0.

Input JSON (positional file or --input): one campaign object, a list, or {"campaigns": [...]}.
{
  "name": "Brand search - UK",
  "platform": "google",
  "spend": 4200, "impressions": 61000, "clicks": 2440, "conversions": 61, "revenue": 18300,
  "target_cpa": 80, "target_roas": 3.0, "gross_margin_pct": 60
}

Usage:
    python3 cpc_calculator.py assets/sample_campaigns.json
    python3 cpc_calculator.py --spend 5000 --clicks 1200 --conversions 45 --revenue 12000 --target-cpa 90
    python3 cpc_calculator.py assets/flawed_campaigns.json --format json

Exit codes: 0 every judged metric meets its target, 1 findings, 2 unusable input.
"""

import argparse
import json
import math
import sys
from pathlib import Path

NUMERIC = ("spend", "impressions", "clicks", "conversions", "revenue", "leads",
           "target_cpa", "target_roas", "gross_margin_pct")

# Heuristic, not a platform rule: a campaign that has spent 3x its target CPA with no
# conversion is unlikely to reach the target without a change.
NO_CONVERSION_MULTIPLE = 3.0


class InputError(Exception):
    pass


def money(n):
    return f"${n:,.2f}"


def clean(c: dict, idx: int) -> dict:
    if not isinstance(c, dict):
        raise InputError(f"campaign #{idx} must be an object")
    out = {"name": str(c.get("name") or f"campaign {idx}"), "platform": str(c.get("platform") or "unspecified")}
    for k in NUMERIC:
        v = c.get(k)
        if v is None or v == "":
            out[k] = None
            continue
        if isinstance(v, bool):
            raise InputError(f"{out['name']}: '{k}' must be a number, got {v!r}")
        try:
            v = float(str(v).replace(",", "").replace("$", ""))
        except ValueError:
            raise InputError(f"{out['name']}: '{k}' must be a number, got {v!r}")
        if math.isnan(v) or v < 0:
            raise InputError(f"{out['name']}: '{k}' cannot be negative, got {v!r}")
        out[k] = v
    if out["spend"] is None:
        raise InputError(f"{out['name']}: 'spend' is required")
    if out["impressions"] is not None and out["clicks"] is not None and out["clicks"] > out["impressions"]:
        raise InputError(f"{out['name']}: clicks ({out['clicks']:g}) exceed impressions ({out['impressions']:g}) - check the export columns")
    if out["gross_margin_pct"] is not None and not 0 < out["gross_margin_pct"] <= 100:
        raise InputError(f"{out['name']}: 'gross_margin_pct' must be between 0 and 100")
    return out


def ratio(a, b, scale=1.0):
    if a is None or b is None or b == 0:
        return None
    return a / b * scale


def analyze_one(c: dict) -> dict:
    s, im, cl, cv, rev, leads = (c[k] for k in ("spend", "impressions", "clicks", "conversions", "revenue", "leads"))
    m = {
        "cpm": ratio(s, im, 1000), "ctr_pct": ratio(cl, im, 100), "cpc": ratio(s, cl),
        "cvr_pct": ratio(cv, cl, 100), "cpa": ratio(s, cv), "cpl": ratio(s, leads), "roas": ratio(rev, s),
    }
    needs = {"cpm": "impressions", "ctr_pct": "impressions and clicks", "cpc": "clicks", "cvr_pct": "clicks and conversions (>0 clicks)",
             "cpa": "conversions (>0)", "cpl": "leads (>0)", "roas": "revenue"}
    not_computed = [f"{k}: needs {needs[k]}" for k, v in m.items() if v is None]
    math_lines = []
    if m["cpc"] is not None:
        math_lines.append(f"CPC = {money(s)} / {cl:,.0f} clicks = {money(m['cpc'])}")
    if m["cvr_pct"] is not None:
        math_lines.append(f"CVR = {cv:,.0f} / {cl:,.0f} = {m['cvr_pct']:.2f}%")
    if m["cpa"] is not None:
        math_lines.append(f"CPA = {money(s)} / {cv:,.0f} conversions = {money(m['cpa'])}")
    if m["roas"] is not None:
        math_lines.append(f"ROAS = {money(rev)} / {money(s)} = {m['roas']:.2f}x")

    findings = []
    tcpa, troas, margin = c["target_cpa"], c["target_roas"], c["gross_margin_pct"]

    if tcpa and m["cpa"] is not None and m["cpa"] > tcpa:
        fix = []
        if m["cpc"] is not None and m["cvr_pct"]:
            need_cvr = m["cpc"] / tcpa * 100
            need_cpc = tcpa * m["cvr_pct"] / 100
            fix.append(f"at your CPC {money(m['cpc'])} you need CVR >= {need_cvr:.2f}% (now {m['cvr_pct']:.2f}%)")
            fix.append(f"or at your CVR {m['cvr_pct']:.2f}% you need CPC <= {money(need_cpc)} (now {money(m['cpc'])}); set a max CPC / tCPA bid of {money(need_cpc)}")
        findings.append({"rule": "cpa-above-target", "quote": f"CPA {money(m['cpa'])} vs target {money(tcpa)}",
                         "message": f"CPA is {m['cpa'] / tcpa:.2f}x your target.",
                         "fix": "; ".join(fix) or f"Lower spend per conversion to {money(tcpa)}."})

    if cv == 0 and tcpa and s >= NO_CONVERSION_MULTIPLE * tcpa:
        findings.append({"rule": "spend-without-conversion", "quote": f"{money(s)} spent, 0 conversions",
                         "message": f"Spend is {s / tcpa:.1f}x your target CPA with no conversion (heuristic stop line {NO_CONVERSION_MULTIPLE:g}x).",
                         "fix": f"Pause or cap at {money(NO_CONVERSION_MULTIPLE * tcpa)} and test the conversion tag with one real conversion before more spend."})
    elif cv == 0 and s > 0 and not tcpa:
        findings.append({"rule": "spend-without-conversion", "quote": f"{money(s)} spent, 0 conversions",
                         "message": "No conversions recorded. Either tracking is broken or the campaign does not convert.",
                         "fix": "Fire a test conversion and confirm it appears in the platform; then add --target-cpa so spend can be judged."})

    breakeven = (100 / margin) if margin else None
    if m["roas"] is not None and breakeven:
        math_lines.append(f"break-even ROAS = 1 / {margin:g}% margin = {breakeven:.2f}x")
        if m["roas"] < breakeven:
            need_rev = s * breakeven
            findings.append({"rule": "roas-below-break-even", "quote": f"ROAS {m['roas']:.2f}x vs break-even {breakeven:.2f}x",
                             "message": f"At {margin:g}% gross margin this campaign loses {money(s - rev * margin / 100)} on {money(s)} spend.",
                             "fix": f"Revenue must reach {money(need_rev)} at this spend, or cut spend to {money(rev / breakeven)} at this revenue."})
    elif m["roas"] is not None and m["roas"] < 1:
        findings.append({"rule": "roas-below-1", "quote": f"ROAS {m['roas']:.2f}x",
                         "message": "Revenue is below ad spend even before product costs.",
                         "fix": f"Revenue must reach {money(s)} to cover spend; add gross_margin_pct to get the true break-even."})

    if troas and m["roas"] is not None and m["roas"] < troas:
        findings.append({"rule": "roas-below-target", "quote": f"ROAS {m['roas']:.2f}x vs target {troas:.2f}x",
                         "message": f"ROAS is {m['roas'] / troas:.0%} of your target.",
                         "fix": f"Revenue must reach {money(s * troas)} at this spend, or cut spend to {money(rev / troas)} at this revenue."})

    judged = [k for k, v in (("cpa", tcpa), ("roas", troas or margin)) if v]
    return {"name": c["name"], "platform": c["platform"],
            "inputs": {k: c[k] for k in NUMERIC if c[k] is not None},
            "metrics": {k: (round(v, 2) if v is not None else None) for k, v in m.items()},
            "arithmetic": math_lines, "not_computed": not_computed,
            "judged_against_your_targets": judged or "none - give target_cpa, target_roas or gross_margin_pct",
            "findings": findings}


def render(res: dict) -> str:
    out = [res["verdict"], "", f"Read: {res['read']['campaigns']} campaign(s)"]
    for c in res["campaigns"]:
        out.append("")
        out.append(f"== {c['name']} ({c['platform']})")
        mt = c["metrics"]
        parts = []
        for k, label, f in (("cpc", "CPC", money), ("cpm", "CPM", money), ("ctr_pct", "CTR", lambda v: f"{v:.2f}%"),
                            ("cvr_pct", "CVR", lambda v: f"{v:.2f}%"), ("cpa", "CPA", money), ("cpl", "CPL", money),
                            ("roas", "ROAS", lambda v: f"{v:.2f}x")):
            if mt[k] is not None:
                parts.append(f"{label} {f(mt[k])}")
        out.append("  " + " | ".join(parts) if parts else "  no metric computable")
        for line in c["arithmetic"]:
            out.append(f"  {line}")
        if c["not_computed"]:
            out.append("  Not computed: " + "; ".join(c["not_computed"]))
        j = c["judged_against_your_targets"]
        out.append(f"  Judged against: {', '.join(j) if isinstance(j, list) else j}")
        for i, f in enumerate(c["findings"], 1):
            out.append(f"  {i}. [{f['rule']}] \"{f['quote']}\" - {f['message']}")
            out.append(f"     Fix: {f['fix']}")
    if res["next_actions"]:
        out.append("")
        out.append("Next actions:")
        out += [f"  - {a}" for a in res["next_actions"]]
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Compute CPC/CPA/ROAS from your numbers and judge them against your targets.")
    p.add_argument("input", nargs="?", help="JSON file: a campaign, a list, or {\"campaigns\": [...]}")
    p.add_argument("--input", "--file", "-f", dest="input_flag", help="Same as the positional input (--file kept as an alias)")
    p.add_argument("--name")
    p.add_argument("--platform")
    for k in NUMERIC:
        p.add_argument("--" + k.replace("_", "-"), dest=k, type=float)
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="Alias for --format json")
    a = p.parse_args()
    path = a.input or a.input_flag
    try:
        if path:
            try:
                data = json.loads(Path(path).read_text(encoding="utf-8"))
            except FileNotFoundError:
                raise InputError(f"file not found: {path}")
            except (json.JSONDecodeError, UnicodeDecodeError) as e:
                raise InputError(f"{path} is not valid JSON ({e.__class__.__name__})")
            if isinstance(data, dict) and "campaigns" in data:
                data = data["campaigns"]
            rows = data if isinstance(data, list) else [data]
            if not rows:
                raise InputError(f"{path} holds no campaigns")
        else:
            row = {k: getattr(a, k) for k in NUMERIC}
            row.update(name=a.name, platform=a.platform)
            if row["spend"] is None:
                raise InputError("no input: give a JSON file or at least --spend (see --help)")
            rows = [row]
        campaigns = [analyze_one(clean(r, i + 1)) for i, r in enumerate(rows)]
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)

    order = ["roas-below-break-even", "roas-below-1", "spend-without-conversion", "cpa-above-target", "roas-below-target"]
    all_f = sorted(((c["name"], f) for c in campaigns for f in c["findings"]), key=lambda x: order.index(x[1]["rule"]))
    res = {"verdict": "PASS" if not all_f else f"FIX {len(all_f)} issue{'s' if len(all_f) != 1 else ''}",
           "read": {"campaigns": len(campaigns)}, "campaigns": campaigns,
           "next_actions": [f"{n}: {f['fix']}" for n, f in all_f[:3]]}
    print(json.dumps(res, indent=2) if (a.json or a.format == "json") else render(res))
    sys.exit(1 if all_f else 0)


if __name__ == "__main__":
    main()
