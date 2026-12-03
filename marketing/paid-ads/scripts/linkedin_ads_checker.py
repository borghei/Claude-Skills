#!/usr/bin/env python3
"""
LinkedIn Ads Checker

Reads a LinkedIn campaign/ad export (JSON or CSV) and checks, per ad: text against LinkedIn's
published limits, audience size against the member minimum, objective/format fit, budget, and
performance against YOUR OWN baseline. Limits live in references/linkedin-ad-specs.json and can be
overridden with --limits. Missing data is reported as missing, never scored as zero.

Input JSON: one ad, a list, or {"ads": [...], "baseline": {...}}. An ad has any of:
  name, objective, format, intro_text, headline, description, cta, audience_size, daily_budget,
  spend, impressions, clicks, conversions, frequency, and optional baseline_ctr (%),
  baseline_cpc, baseline_cpa. CSV: same column names as the header row.

Usage:
    python3 linkedin_ads_checker.py assets/sample_linkedin_ads.json
    python3 linkedin_ads_checker.py export.csv --baseline-ctr 0.55 --baseline-cpa 140
    python3 linkedin_ads_checker.py assets/flawed_linkedin_ads.json --format json
    python3 linkedin_ads_checker.py --demo

Exit codes: 0 clean, 1 findings, 2 unusable input.
"""

import argparse
import csv
import io
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEC_PATH = HERE.parent / "references" / "linkedin-ad-specs.json"
NUM = ("audience_size", "daily_budget", "spend", "impressions", "clicks", "conversions", "frequency",
       "baseline_ctr", "baseline_cpc", "baseline_cpa")
TEXT = ("intro_text", "headline", "description", "cta")
BASELINE_KEYS = ("baseline_ctr", "baseline_cpc", "baseline_cpa")
SPEC_SRC = "LinkedIn Marketing Solutions ad specs, checked 2026-12-03; verify current specs"

DEMO = {"ads": [{"name": "DEMO DATA - whitepaper", "objective": "lead generation", "format": "single image",
                 "intro_text": "Close your books in 3 days, not 10. See how 40 finance teams did it.",
                 "headline": "Month-end close checklist", "cta": "Download", "audience_size": 82000,
                 "daily_budget": 80, "spend": 1200, "impressions": 30000, "clicks": 210, "conversions": 18,
                 "frequency": 2.1}],
        "baseline": {"baseline_ctr": 0.6, "baseline_cpa": 70}}


class InputError(Exception):
    pass


def merge(base, over):
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            merge(base[k], v)
        else:
            base[k] = v
    return base


def load_spec(limits):
    try:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise InputError(f"cannot read limits file {SPEC_PATH}")
    if limits:
        try:
            over = json.loads(Path(limits).read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise InputError(f"limits file not found: {limits}")
        except (ValueError, UnicodeDecodeError):
            raise InputError(f"{limits} is not valid JSON")
        if not isinstance(over, dict):
            raise InputError(f"{limits} must be a JSON object")
        merge(spec, over)
    try:
        for k in ("text_limits", "objective_formats", "format_aliases", "objective_aliases", "audience", "budget", "performance", "cta_buttons"):
            if not isinstance(spec[k], dict):
                raise TypeError(k)
        for fm, lim in spec["text_limits"].items():
            for fld, v in lim.items():
                float(v["max"]), float(v.get("recommended") or 0)
        for k in ("min_members", "recommended_min_members"):
            float(spec["audience"][k])
        float(spec["budget"]["min_daily"])
        for k in ("worse_than_baseline_pct", "frequency_ceiling", "min_clicks_to_judge", "min_impressions_to_judge"):
            float(spec["performance"][k])
        list(spec["cta_buttons"]["values"])
    except (TypeError, KeyError, ValueError, AttributeError):
        raise InputError("limits have the wrong shape; compare with references/linkedin-ad-specs.json")
    return spec


def to_num(v, name, label):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, bool):
        raise InputError(f"{label}: '{name}' must be a number, got {v!r}")
    try:
        n = float(str(v).replace(",", "").replace("$", "").replace("%", "").strip())
    except ValueError:
        raise InputError(f"{label}: '{name}' must be a number, got {v!r}")
    if n != n or n in (float("inf"), float("-inf")) or n < 0:
        raise InputError(f"{label}: '{name}' must be a non-negative number, got {v!r}")
    return n


def parse_rows(text, path):
    s = text.strip()
    if not s:
        raise InputError(f"{path} is empty")
    if s[0] in "{[":
        try:
            data = json.loads(s)
        except ValueError:
            raise InputError(f"{path} is not valid JSON")
        base = {}
        if isinstance(data, dict):
            if isinstance(data.get("baseline"), dict):
                base = data["baseline"]
            rows = data["ads"] if "ads" in data else [data]
        else:
            rows = data
        if not isinstance(rows, list):
            raise InputError("'ads' must be a list")
        return rows, base
    try:
        rows = list(csv.DictReader(io.StringIO(s)))
    except csv.Error:
        raise InputError(f"{path} is neither JSON nor CSV")
    if not rows or not rows[0] or len(rows[0]) < 2 or None in rows[0]:
        raise InputError(f"{path} is neither JSON nor CSV with a header row")
    return [{(k or "").strip().lower().replace(" ", "_"): v for k, v in r.items()} for r in rows], {}


def clean(r, i, base):
    if not isinstance(r, dict):
        raise InputError(f"ad #{i} must be an object")
    name = str(r.get("name") or f"ad {i}")
    out = {"name": name}
    known = False
    for k in NUM:
        out[k] = to_num(r.get(k), k, name)
        known = known or r.get(k) not in (None, "")
    for k in TEXT + ("objective", "format"):
        v = r.get(k)
        out[k] = str(v).strip() if v is not None and str(v).strip() else None
        known = known or out[k] is not None
    if not known:
        raise InputError(f"{name}: no recognised LinkedIn ad fields (expected intro_text, headline, objective, format, audience_size, spend ...)")
    for k in BASELINE_KEYS:
        if out[k] is None and base.get(k) not in (None, ""):
            out[k] = to_num(base[k], k, "baseline")
    if (out["clicks"] is not None and out["impressions"] is not None and out["clicks"] > out["impressions"]):
        raise InputError(f"{name}: clicks ({out['clicks']:g}) exceed impressions ({out['impressions']:g})")
    return out


def norm(v, aliases):
    if not v:
        return None
    k = v.strip().lower().replace("-", " ").replace("_", " ")
    return aliases.get(k) or k.replace(" ", "_")


def check(ad, spec):
    f = []
    n = ad["name"]

    def add(rule, found, why, fix, src="internal heuristic"):
        f.append({"ad": n, "rule": rule, "found": found, "why": why, "fix": fix, "source": src})

    fmt = norm(ad["format"], spec["format_aliases"])
    obj = norm(ad["objective"], spec["objective_aliases"])
    limits = spec["text_limits"].get(fmt) if fmt else None
    nc = []
    known_fmts = set(spec["text_limits"]) | {x for v in spec["objective_formats"].values() if isinstance(v, list) for x in v}
    if fmt and fmt not in known_fmts:
        nc.append(f'format "{ad["format"]}" is not in the spec file: text length and objective fit not checked')
    elif not fmt and any(ad[x] for x in ("intro_text", "headline", "description")):
        nc.append("no format given: text length not checked")
    for field in ("intro_text", "headline", "description"):
        txt = ad[field]
        if not txt or not limits or field not in limits:
            if txt and limits is not None and field not in limits:
                add("field-not-used", f'{field}: "{txt[:60]}"', f"{fmt} ads have no {field.replace('_', ' ')} field in the spec file.",
                    f"Remove it or move the message into a field the {fmt} format has.", SPEC_SRC)
            continue
        m, rec = limits[field]["max"], limits[field].get("recommended")
        if len(txt) > m:
            add("text-over-limit", f'{field} {len(txt)} chars: "{txt[:60]}..."', f"{fmt} {field.replace('_', ' ')} allows {m} characters.",
                f"Cut {len(txt) - m} characters; keep the claim and the number, drop the lead-in.", SPEC_SRC)
        elif rec and rec < m and len(txt) > rec:
            add("text-truncates", f'{field} {len(txt)} chars: "{txt[:60]}..."', f"Past about {rec} characters the {field.replace('_', ' ')} may be cut off in the feed (recommended length, not a hard limit).",
                f"Put the hook and the offer in the first {rec} characters.", SPEC_SRC)
    if ad["cta"]:
        ctas = [c.lower() for c in spec["cta_buttons"]["values"]]
        if ad["cta"].lower() not in ctas:
            add("cta-not-a-button", f'cta "{ad["cta"]}"', "Not in the CTA button list in the spec file (the list varies by objective).",
                f"Pick one of: {', '.join(spec['cta_buttons']['values'][:6])} ...", SPEC_SRC)
    # audience
    a = spec["audience"]
    sz = ad["audience_size"]
    if sz is not None:
        if sz < a["min_members"]:
            add("audience-below-minimum", f"audience {sz:,.0f}", f"LinkedIn needs at least {a['min_members']:,} members.",
                f"Widen targeting until the audience estimate is above {a['min_members']:,}; drop the narrowest filter first.", a["min_members_source"])
        elif sz < a["recommended_min_members"]:
            add("audience-narrow", f"audience {sz:,.0f}", f"Below {a['recommended_min_members']:,} (LinkedIn's suggested minimum audience; configurable).",
                f"Broaden seniority or industry filters toward {a['recommended_min_members']:,}, or expect high frequency.")
    # budget
    b = spec["budget"]
    if ad["daily_budget"] is not None and ad["daily_budget"] < b["min_daily"]:
        add("budget-below-minimum", f"daily budget {ad['daily_budget']:g}", f"Minimum daily budget is {b['min_daily']:g}.",
            f"Raise the daily budget to at least {b['min_daily']:g} or shorten the flight on a lifetime budget.", b["min_daily_source"])
    # objective / format
    allowed = spec["objective_formats"]
    if obj and fmt and fmt in known_fmts and obj in allowed and not obj.startswith("_"):
        if fmt not in allowed[obj]:
            add("objective-format-mismatch", f'objective "{ad["objective"]}" with format "{ad["format"]}"',
                f"The spec file does not list {fmt} as available for {obj} (check Campaign Manager; availability changes).",
                f"Use one of: {', '.join(allowed[obj])}, or change the objective.", SPEC_SRC)
    # performance
    p = spec["performance"]
    pct = p["worse_than_baseline_pct"] / 100.0
    imp, clk, cv, sp = ad["impressions"], ad["clicks"], ad["conversions"], ad["spend"]
    enough = imp is not None and imp >= p["min_impressions_to_judge"]
    ctr = clk / imp * 100 if imp and clk is not None else None
    cpc = sp / clk if sp is not None and clk else None
    cpa = sp / cv if sp is not None and cv else None
    if ctr is not None and ad["baseline_ctr"] and enough and ctr < ad["baseline_ctr"] * (1 - pct):
        add("ctr-below-baseline", f"CTR {ctr:.2f}% vs your baseline {ad['baseline_ctr']:.2f}%", f"More than {p['worse_than_baseline_pct']:g}% under your own baseline (internal heuristic).",
            f"Rewrite the intro text hook or swap the image; CTR must reach {ad['baseline_ctr'] * (1 - pct):.2f}% to be within tolerance.")
    if cpc is not None and ad["baseline_cpc"] and clk >= p["min_clicks_to_judge"] and cpc > ad["baseline_cpc"] * (1 + pct):
        add("cpc-above-baseline", f"CPC {cpc:.2f} vs your baseline {ad['baseline_cpc']:.2f}", f"More than {p['worse_than_baseline_pct']:g}% over your own baseline (internal heuristic).",
            "Check the audience overlap and bid type; test a wider audience or a higher-CTR creative to bring CPC down.")
    if cpa is not None and ad["baseline_cpa"] and clk is not None and clk >= p["min_clicks_to_judge"] and cpa > ad["baseline_cpa"] * (1 + pct):
        add("cpa-above-baseline", f"CPA {cpa:.2f} vs your baseline {ad['baseline_cpa']:.2f}", f"More than {p['worse_than_baseline_pct']:g}% over your own baseline (internal heuristic).",
            f"Audit the landing page or lead form; a CPA of {ad['baseline_cpa']:.2f} at this CPC needs a CVR of {ad['spend'] / clk / ad['baseline_cpa'] * 100:.2f}%.")
    if ad["baseline_cpa"] and cv == 0 and sp is not None and sp >= 3 * ad["baseline_cpa"]:
        add("no-conversions", f"spend {sp:,.2f}, 0 conversions", f"Spent over 3x your baseline CPA ({ad['baseline_cpa']:.2f}) with no conversion (internal heuristic).",
            "Verify the Insight Tag and conversion event fire, then pause or change the offer.")
    if ad["frequency"] is not None and ad["frequency"] > p["frequency_ceiling"]:
        add("frequency-high", f"frequency {ad['frequency']:g}", f"Above {p['frequency_ceiling']:g} impressions per member (internal heuristic): creative fatigue risk.",
            "Add 2-3 new creatives, widen the audience or cut the daily budget.")
    return f, {"ctr_pct": ctr, "cpc": cpc, "cpa": cpa, "format": fmt, "objective": obj, "not_computed": [k for k in ("impressions", "clicks", "spend") if ad[k] is None], "not_checked": nc}


def render(res):
    lines = []
    fs = res["findings"]
    lines.append("PASS" if not fs else f"FIX {len(fs)} issue{'s' if len(fs) != 1 else ''}")
    lines.append("")
    lines.append(f"Read: {res['read']}")
    for m in res["metrics"]:
        parts = [f"{k}={'%.2f' % m[k] if m[k] is not None else 'not computed'}" for k in ("ctr_pct", "cpc", "cpa")]
        lines.append(f"  {m['ad']}: " + ", ".join(parts) + (f"; missing: {', '.join(m['not_computed'])}" if m["not_computed"] else ""))
        lines += [f"    not checked: {x}" for x in m["not_checked"]]
    if fs:
        lines.append("")
        lines.append("Findings:")
        for i, x in enumerate(fs, 1):
            lines.append(f"  {i}. [{x['rule']}] {x['ad']}: {x['found']}")
            lines.append(f"     Rule: {x['why']} Source: {x['source']}.")
            lines.append(f"     Fix: {x['fix']}")
        lines.append("")
        lines.append("Next actions:")
        for i, x in enumerate(res["next_actions"], 1):
            lines.append(f"  {i}. {x}")
    return "\n".join(lines)


PRIORITY = ["audience-below-minimum", "text-over-limit", "objective-format-mismatch", "budget-below-minimum", "no-conversions",
            "cpa-above-baseline", "ctr-below-baseline", "cpc-above-baseline", "frequency-high", "cta-not-a-button", "audience-narrow",
            "text-truncates", "field-not-used"]


def main():
    p = argparse.ArgumentParser(description="Check LinkedIn ad exports against published limits and your own baseline.")
    p.add_argument("input", nargs="?", help="JSON or CSV export")
    p.add_argument("--input", dest="input_flag")
    p.add_argument("--limits", help="JSON file overriding references/linkedin-ad-specs.json (partial allowed)")
    p.add_argument("--baseline-ctr", type=float, help="Your baseline CTR in percent")
    p.add_argument("--baseline-cpc", type=float)
    p.add_argument("--baseline-cpa", type=float)
    p.add_argument("--demo", action="store_true", help="Run on built-in DEMO DATA")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="Alias for --format json")
    a = p.parse_args()
    fmt = "json" if a.json else a.format
    try:
        spec = load_spec(a.limits)
        path = a.input or a.input_flag
        if a.demo:
            rows, base, path = DEMO["ads"], DEMO["baseline"], "DEMO DATA"
        elif path:
            try:
                text = Path(path).read_text(encoding="utf-8-sig")
            except FileNotFoundError:
                raise InputError(f"file not found: {path}")
            except (OSError, UnicodeDecodeError):
                raise InputError(f"cannot read {path}")
            rows, base = parse_rows(text, path)
        else:
            raise InputError("no input: pass a JSON/CSV file or --demo")
        base = dict(base)
        for k, v in (("baseline_ctr", a.baseline_ctr), ("baseline_cpc", a.baseline_cpc), ("baseline_cpa", a.baseline_cpa)):
            if v is not None:
                if v < 0:
                    raise InputError(f"--{k.replace('_', '-')} must be non-negative")
                base[k] = v
        if not rows:
            raise InputError(f"{path} has no ads")
        ads = [clean(r, i, base) for i, r in enumerate(rows, 1)]
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    findings, metrics = [], []
    for ad in ads:
        f, m = check(ad, spec)
        findings += f
        m["ad"] = ad["name"]
        metrics.append(m)
    seen, actions = set(), []
    for rule in PRIORITY:
        for x in findings:
            if x["rule"] == rule and rule not in seen and len(actions) < 3:
                seen.add(rule)
                actions.append(f"{x['ad']}: {x['fix']}")
    res = {"verdict": "PASS" if not findings else f"FIX {len(findings)} issue(s)", "read": f"{len(ads)} ad(s) from {path}; limits from {a.limits or SPEC_PATH.name}",
           "metrics": metrics, "findings": findings, "next_actions": actions}
    print(json.dumps(res, indent=2) if fmt == "json" else render(res))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
