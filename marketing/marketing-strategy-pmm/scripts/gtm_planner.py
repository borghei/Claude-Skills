#!/usr/bin/env python3
"""GTM Planner - size a go-to-market plan from the user's own numbers.

Reads a JSON config (product, market, ACV, target ARR, funnel rates, launch date),
picks or checks the GTM motion, sizes the funnel, and flags inputs that are missing
or contradict the chosen motion. Nothing is filled in with invented funnel rates.

Usage:
    python gtm_planner.py config.json
    python gtm_planner.py config.json --format json
    python gtm_planner.py --demo            (labelled DEMO DATA)

Exit codes: 0 plan is complete and consistent, 1 findings to act on, 2 unusable input.
"""

import argparse
import json
import math
import sys
from datetime import datetime, timedelta

MOTIONS = {
    "product_led": ["free_tier", "content_seo", "community", "product_virality", "partnerships"],
    "sales_led": ["outbound_sales", "account_based", "events", "partnerships", "paid_ads"],
    "marketing_led": ["content_seo", "paid_ads", "email_nurture", "webinars", "social"],
    "community_led": ["community", "content_seo", "events", "open_source", "developer_relations"],
}
SALES_MODEL = {
    "product_led": "self-serve with sales assist",
    "sales_led": "direct sales",
    "marketing_led": "inbound with SDR qualification",
    "community_led": "community-assisted sales",
}
# Heuristic starting split of effort per channel (percent). Internal rule of thumb, not a benchmark.
SHARES = {
    "product_led": {"free_tier": 0, "content_seo": 30, "community": 15, "product_virality": 5, "partnerships": 20},
    "sales_led": {"outbound_sales": 35, "account_based": 25, "events": 20, "partnerships": 10, "paid_ads": 10},
    "marketing_led": {"content_seo": 25, "paid_ads": 30, "email_nurture": 10, "webinars": 15, "social": 20},
    "community_led": {"community": 25, "content_seo": 25, "events": 20, "open_source": 15, "developer_relations": 15},
}
FUNNEL_FIELDS = {
    "win_rate_pct": "opportunity-to-won rate from your CRM (last 4 quarters)",
    "mql_to_opp_pct": "MQL-to-opportunity rate from your CRM (last 4 quarters)",
    "cost_per_mql": "blended cost per MQL in your currency (spend / MQLs, last 2 quarters)",
}


class InputError(Exception):
    pass


def load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = f.read()
    except OSError as e:
        raise InputError(f"cannot read {path}: {e.strerror}")
    if not raw.strip():
        raise InputError(f"{path} is empty")
    try:
        return json.loads(raw)
    except ValueError as e:
        raise InputError(f"{path} is not valid JSON ({e})")


def num(cfg, key, required=False, lo=None, hi=None):
    v = cfg.get(key)
    if v is None or v == "":
        if required:
            raise InputError(f"missing required field '{key}'")
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise InputError(f"'{key}' must be a number, got {v!r}")
    if lo is not None and v <= lo:
        raise InputError(f"'{key}' must be greater than {lo}, got {v}")
    if hi is not None and v > hi:
        raise InputError(f"'{key}' must be at most {hi}, got {v}")
    return v


def derive_motion(cfg, acv):
    """Heuristic rule (internal, not a benchmark): ACV and complexity decide the default motion."""
    if cfg.get("has_free_tier") and acv < 5000:
        return "product_led"
    if acv > 25000 or cfg.get("product_complexity") == "high":
        return "sales_led"
    if cfg.get("buyer_type") == "technical" and cfg.get("has_community"):
        return "community_led"
    return "marketing_led"


def build_plan(cfg):
    if not isinstance(cfg, dict) or not cfg:
        raise InputError("config must be a non-empty JSON object")
    for key in ("product", "market"):
        if not isinstance(cfg.get(key), str) or not cfg[key].strip():
            raise InputError(f"missing required field '{key}'")
    acv = num(cfg, "average_contract_value", required=True, lo=0)
    arr = num(cfg, "target_arr", required=True, lo=0)
    win = num(cfg, "win_rate_pct", lo=0, hi=100)
    mql_opp = num(cfg, "mql_to_opp_pct", lo=0, hi=100)
    cpm = num(cfg, "cost_per_mql", lo=-1)
    if cfg.get("motion") is not None and cfg["motion"] not in MOTIONS:
        raise InputError(f"'motion' must be one of {', '.join(MOTIONS)}; got {cfg['motion']!r}")
    start = None
    if cfg.get("launch_date"):
        try:
            start = datetime.strptime(str(cfg["launch_date"]), "%Y-%m-%d")
        except ValueError:
            raise InputError(f"'launch_date' must be YYYY-MM-DD, got {cfg['launch_date']!r}")

    derived = derive_motion(cfg, acv)
    motion = cfg.get("motion") or derived
    deals = math.ceil(arr / acv)
    targets = {"target_arr": arr, "average_contract_value": acv, "deals_needed": deals}
    if win:
        opps = math.ceil(deals / (win / 100))
        targets["opportunities_needed"] = opps
        targets["pipeline_value_needed"] = round(opps * acv)
        if mql_opp:
            mqls = math.ceil(opps / (mql_opp / 100))
            targets["mqls_needed"] = mqls
            targets["mqls_per_month_if_even"] = math.ceil(mqls / 12)
            if cpm is not None and cpm >= 0:
                targets["estimated_lead_budget"] = round(mqls * cpm)

    channels = [{"channel": c, "priority": "primary" if i < 3 else "secondary",
                 "starting_share_pct": SHARES[motion].get(c, 10)}
                for i, c in enumerate(MOTIONS[motion])]

    timeline = []
    if start:
        gates = [
            ("Foundation", 0, "ICP, positioning and funnel tracking in place; baseline conversion rates measured"),
            ("Launch", 60, "all primary channels live; first MQL, opportunity and deal logged"),
            ("Scale", 120, "channels ranked by cost per opportunity; bottom channel cut or fixed"),
            ("Optimize", 240, "attribution reviewed against the funnel rates in this plan; next-year budget set"),
        ]
        for name, off, gate in gates:
            timeline.append({"phase": name, "start": (start + timedelta(days=off)).strftime("%Y-%m-%d"), "exit_gate": gate})

    # Findings
    findings = []

    def add(rule, quote, fix):
        findings.append({"rule": rule, "input": quote, "fix": fix})

    for key, how in FUNNEL_FIELDS.items():
        if cfg.get(key) is None:
            add(f"missing {key}", "(not supplied)",
                f'Add "{key}" to the config: {how}. Without it the funnel is not sized and no guess is made.')
    if start is None:
        add("missing launch_date", "(not supplied)", 'Add "launch_date": "YYYY-MM-DD" so phase dates can be set.')
    if deals < 1 or arr < acv:
        add("target below one deal", f"target_arr={arr}, average_contract_value={acv}",
            "Raise target_arr to at least one ACV or correct the ACV.")
    if cfg.get("motion"):
        m = cfg["motion"]
        if m == "product_led" and not cfg.get("has_free_tier"):
            add("motion conflicts with inputs", f'motion="product_led", has_free_tier={cfg.get("has_free_tier", False)}',
                'Set "has_free_tier": true if a free tier or trial exists, otherwise choose marketing_led or sales_led.')
        if m == "product_led" and acv >= 25000:
            add("motion conflicts with inputs", f'motion="product_led", ACV={acv:,.0f}',
                f'Heuristic: ACV above 25,000 rarely closes self-serve; consider "{derived}".')
        if m == "sales_led" and acv < 5000:
            add("motion conflicts with inputs", f'motion="sales_led", ACV={acv:,.0f}',
                f'Heuristic: direct sales below 5,000 ACV rarely pays back; consider "{derived}".')
        if m == "community_led" and not cfg.get("has_community"):
            add("motion conflicts with inputs", 'motion="community_led", has_community=false',
                'Set "has_community": true if one exists, otherwise choose another motion.')

    plan = {
        "product": cfg["product"], "market": cfg["market"], "motion": motion,
        "motion_source": "config" if cfg.get("motion") else "heuristic (ACV, complexity, free tier, community)",
        "sales_model": SALES_MODEL[motion], "targets": targets,
        "channels": channels, "timeline": timeline,
        "read": {"fields_used": sorted(k for k in cfg if cfg[k] not in (None, ""))},
        "findings": findings,
    }
    plan["verdict"] = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    plan["next_actions"] = [f["fix"] for f in findings[:3]]
    plan["artifact_markdown"] = to_markdown(plan)
    return plan


def to_markdown(p):
    t = p["targets"]
    L = [f"# GTM plan: {p['product']}", "", f"- Market: {p['market']}",
         f"- Motion: {p['motion'].replace('_', '-')} ({p['motion_source']}); {p['sales_model']}", "",
         "## Targets", "", "| Item | Value |", "|---|---|",
         f"| Target ARR | {t['target_arr']:,.0f} |", f"| ACV | {t['average_contract_value']:,.0f} |",
         f"| Deals needed | {t['deals_needed']:,} |"]
    if "opportunities_needed" in t:
        L += [f"| Opportunities needed | {t['opportunities_needed']:,} |",
              f"| Pipeline value needed | {t['pipeline_value_needed']:,} |"]
    if "mqls_needed" in t:
        L += [f"| MQLs needed | {t['mqls_needed']:,} ({t['mqls_per_month_if_even']:,}/month if spread evenly) |"]
    if "estimated_lead_budget" in t:
        L += [f"| Lead budget (MQLs x cost per MQL) | {t['estimated_lead_budget']:,} |"]
    L += ["", "## Channels (starting split is a heuristic, replace with your own data)", "",
          "| Channel | Priority | Share % |", "|---|---|---|"]
    L += [f"| {c['channel']} | {c['priority']} | {c['starting_share_pct']} |" for c in p["channels"]]
    if p["timeline"]:
        L += ["", "## Timeline", "", "| Phase | Start | Exit gate |", "|---|---|---|"]
        L += [f"| {x['phase']} | {x['start']} | {x['exit_gate']} |" for x in p["timeline"]]
    return "\n".join(L)


def render_text(p, demo):
    out = []
    if demo:
        out.append("DEMO DATA - not your numbers")
    out.append(p["artifact_markdown"])
    out.append("")
    out.append(f"Read: {len(p['read']['fields_used'])} config fields used.")
    if p["findings"]:
        out.append("")
        out.append("## Findings")
        for i, f in enumerate(p["findings"], 1):
            out.append(f"{i}. {f['rule']}: {f['input']}\n   Fix: {f['fix']}")
        out.append("")
        out.append("## Next actions")
        for i, a in enumerate(p["next_actions"], 1):
            out.append(f"{i}. {a}")
    out.append("")
    out.append(p["verdict"])
    return "\n".join(out)


def demo_config():
    return {"product": "DataFlow Analytics", "market": "Mid-market SaaS product teams",
            "average_contract_value": 12000, "target_arr": 2000000, "has_free_tier": True,
            "product_complexity": "medium", "buyer_type": "technical", "has_community": False,
            "launch_date": "2027-04-01", "win_rate_pct": 25, "mql_to_opp_pct": 20, "cost_per_mql": 90}


def main():
    ap = argparse.ArgumentParser(description="Size a go-to-market plan from your own numbers (exit 0 clean, 1 findings, 2 bad input)")
    ap.add_argument("input", nargs="?", help="JSON config file")
    ap.add_argument("--input", dest="input_opt", help="JSON config file (same as positional)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", dest="json_alias", help="alias for --format json")
    ap.add_argument("--demo", action="store_true", help="use built-in DEMO DATA")
    a = ap.parse_args()
    fmt = "json" if a.json_alias else a.format
    path = a.input_opt or a.input
    try:
        if a.demo:
            cfg = demo_config()
        elif path:
            cfg = load_json(path)
        else:
            raise InputError("no input: pass a JSON config file (see assets/sample_gtm_config.json) or --demo")
        plan = build_plan(cfg)
    except InputError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    if a.demo:
        plan["demo"] = True
    print(json.dumps(plan, indent=2) if fmt == "json" else render_text(plan, a.demo))
    return 1 if plan["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
