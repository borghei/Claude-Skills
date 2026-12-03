#!/usr/bin/env python3
"""
gtm_strategy_validator.py - audit a GTM plan (JSON) for ICP specificity, motion fit,
funded and owned channels, hero-message quality, measurable metrics and launch readiness.

Stdlib only, no network. Every finding quotes the input, names the rule and gives a fix.
Thresholds are internal heuristics (labelled "heuristic"), not market benchmarks.

Usage:
    python3 gtm_strategy_validator.py gtm.json
    python3 gtm_strategy_validator.py --input gtm.json --format json

Exit codes: 0 no findings (info notes allowed), 1 findings to act on,
2 unusable input (missing, unreadable, empty, invalid JSON, wrong shape).

Input schema (all keys optional, but at least one known key is required):
{
  "gtm_name": "Acme HR Analytics Q3 launch",
  "as_of": "2026-05-27",
  "icp": {"size_band": "200-2000 EE", "vertical": "SaaS", "role": "VP People",
          "jtbd": "...", "trigger": "...", "geo": "US", "specific_enough": true},
  "beachhead_segment": "...",
  "motion": "sales-led",            # plg|sales-led|marketing-led|channel-led|community-led|hybrid
  "avg_acv_usd": 50000,
  "channels": [{"name": "...", "budget_allocated": true, "owner": "..."}],
  "messaging": {"hero_message": "...", "differentiator_named": true,
                "tested_with_customers": true, "per_persona_talk_tracks": true},
  "metrics": [{"name": "...", "target": "...", "owner": "..."}],
  "launch_sequence": {"t_minus_90_done": true, "lighthouse_customers_count": 3},
  "budget_usd": 400000,
  "cross_functional_aligned": true
}
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

KNOWN_KEYS = {"gtm_name", "as_of", "icp", "beachhead_segment", "motion", "avg_acv_usd",
              "channels", "messaging", "metrics", "launch_sequence", "budget_usd",
              "cross_functional_aligned"}
MOTIONS = ("plg", "sales-led", "marketing-led", "channel-led", "community-led", "hybrid")
VAGUE_ICP = ("all industries", "any industry", "anyone", "everyone", "everybody", "all companies",
             "any company", "all sizes", "any size", "all verticals", "all businesses")
GENERIC_HERO = ["ai-powered", "world-class", "cutting-edge", "best-in-class", "innovative",
                "platform for everyone", "revolutionary", "next-generation", "all-in-one",
                "seamless", "end-to-end", "synergy"]
SEV_ORDER = {"fail": 0, "warn": 1, "info": 2}


class InputError(Exception):
    pass


def issue(sev: str, comp: str, rule: str, quote: str, msg: str, fix: str) -> dict[str, str]:
    return {"severity": sev, "component": comp, "rule": rule, "quote": quote,
            "message": msg, "fix": fix}


def s(v: Any) -> str:
    return v.strip() if isinstance(v, str) else ""


def need(state: dict, key: str, typ: type, label: str) -> Any:
    v = state.get(key)
    if v is None:
        return None
    if not isinstance(v, typ) or (typ is not bool and isinstance(v, bool)):
        raise InputError(f"'{key}' must be {label}, got {type(v).__name__}")
    return v


def num(state: dict, key: str) -> float | None:
    v = state.get(key)
    if v is None or v == "":
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise InputError(f"'{key}' must be a number, got {v!r}")
    return float(v)


def check_icp(state: dict) -> tuple[list, dict]:
    icp = need(state, "icp", dict, "an object")
    if not icp:
        return [issue("fail", "icp", "icp-present", "(missing)", "no ICP defined",
                      'add "icp": {size_band, vertical, role, jtbd, trigger}; build it with project-management/gtm/ideal-customer-profile')], {}
    out = []
    for k, ex in (("size_band", "200-2,000 employees"), ("vertical", "B2B software companies"),
                  ("role", "VP People"), ("jtbd", "the job the buyer hires the product for")):
        if not s(icp.get(k)):
            out.append(issue("warn", "icp", "icp-field", f"icp.{k} = (missing)",
                             f"ICP missing {k}", f'set icp.{k}, e.g. "{ex}"'))
    for k in ("size_band", "vertical", "role", "geo"):
        val = s(icp.get(k)).lower()
        hit = next((v for v in VAGUE_ICP if v in val), None)
        if hit:
            out.append(issue("warn", "icp", "icp-vague", f'icp.{k} = "{icp.get(k)}"',
                             f'"{hit}" is not a segment you can build a list from (heuristic)',
                             f"replace with one named band/vertical/role, e.g. icp.{k} = a single concrete value"))
    if not s(icp.get("trigger")):
        out.append(issue("info", "icp", "icp-trigger", "icp.trigger = (missing)",
                         "no trigger event: 'why now' is the sharpest ICP signal",
                         'add icp.trigger, e.g. "new CFO or board request after a funding round"'))
    if icp.get("specific_enough") is not True:
        out.append(issue("warn", "icp", "icp-self-check", f"icp.specific_enough = {icp.get('specific_enough')!r}",
                         "ICP not marked specific enough", "sharpen the ICP, then set specific_enough to true"))
    return out, icp


def check_motion(state: dict) -> list:
    out = []
    beach = s(state.get("beachhead_segment"))
    if not beach:
        out.append(issue("warn", "beachhead", "beachhead-present", "beachhead_segment = (missing)",
                         "no beachhead; launching to the whole ICP dilutes messaging and references",
                         "name one segment (one vertical, one geography, one size band) to win first"))
    motion = s(state.get("motion")).lower()
    acv = num(state, "avg_acv_usd")
    if not motion:
        out.append(issue("warn", "motion", "motion-present", "motion = (missing)", "no motion chosen",
                         "set motion to one of: " + ", ".join(MOTIONS)))
    elif motion not in MOTIONS:
        out.append(issue("warn", "motion", "motion-known", f'motion = "{state.get("motion")}"',
                         "motion not recognised", "use one of: " + ", ".join(MOTIONS)))
    if acv is None:
        out.append(issue("warn", "motion", "acv-present", "avg_acv_usd = (missing)",
                         "ACV missing, so motion fit cannot be checked",
                         "set avg_acv_usd to your real average annual contract value"))
    elif acv <= 0:
        out.append(issue("warn", "motion", "acv-positive", f"avg_acv_usd = {acv:g}",
                         "ACV must be above zero", "set avg_acv_usd to the real average annual contract value"))
    elif motion == "sales-led" and acv < 10000:
        out.append(issue("warn", "motion", "motion-acv-low", f"motion = sales-led, avg_acv_usd = {acv:,.0f}",
                         "sales-led under $10K ACV: unit economics usually break (heuristic, check your own CAC payback)",
                         "switch motion to plg or marketing-led, or raise ACV through packaging"))
    elif motion == "plg" and acv > 100000:
        out.append(issue("info", "motion", "motion-acv-high", f"motion = plg, avg_acv_usd = {acv:,.0f}",
                         "PLG above $100K ACV usually needs sales assist (heuristic)",
                         "set motion to hybrid and name the sales-assist trigger"))
    return out


def check_channels(state: dict) -> list:
    chans = need(state, "channels", list, "a list")
    if not chans:
        return [issue("fail", "channels", "channels-present", "channels = (missing)", "no channels defined",
                      'add 2-4 channels as {"name", "budget_allocated": true, "owner"}')]
    out = []
    for i, c in enumerate(chans):
        if not isinstance(c, dict):
            raise InputError(f"channels[{i}] must be an object, got {type(c).__name__}")
    if len(chans) > 6:
        out.append(issue("warn", "channels", "channels-spread", f"{len(chans)} channels",
                         f"{len(chans)} channels; 2-4 funded channels is the usual limit (heuristic)",
                         "keep the 2-4 that fit the motion; park the rest until evidence"))
    if not any(c.get("budget_allocated") is True for c in chans):
        out.append(issue("warn", "channels", "channels-unfunded", "budget_allocated = false/missing on every channel",
                         "channels listed without budget will not perform",
                         "set budget_allocated true on the 2-4 channels you will fund"))
    for c in chans:
        name = s(c.get("name")) or "(unnamed)"
        if not s(c.get("owner")):
            out.append(issue("warn", "channels", "channel-owner", f'channel "{name}", owner = (missing)',
                             f'channel "{name}" has no owner', f'set an owner (a named person) on "{name}"'))
    return out


def check_messaging(state: dict) -> list:
    m = need(state, "messaging", dict, "an object") or {}
    hero = s(m.get("hero_message"))
    if not hero:
        return [issue("fail", "messaging", "hero-present", "messaging.hero_message = (missing)", "no hero message",
                      'write one outcome line under 120 characters, e.g. "Board-ready workforce metrics from your HRIS in a day, not a week"')]
    out = []
    words = len(hero.split())
    if len(hero) > 120:
        out.append(issue("warn", "messaging", "hero-long", f'"{hero}"', f"hero message is {len(hero)} characters, limit 120 (heuristic)",
                         "cut to one outcome and one differentiator"))
    if words < 4:
        out.append(issue("warn", "messaging", "hero-short", f'"{hero}"', f"hero message is {words} word(s); too thin to state an outcome",
                         "state who gets what outcome, in 6-15 words"))
    hit = [t for t in GENERIC_HERO if t in hero.lower()]
    if hit:
        out.append(issue("warn", "messaging", "hero-generic", f'"{hero}"', "generic term(s): " + ", ".join(hit),
                         "replace with the concrete outcome the buyer gets and the time or cost it saves"))
    for key, sev, why, fix in (
        ("differentiator_named", "warn", "differentiator not named: versus whom, why us?", "name the alternative and the one thing you do better"),
        ("tested_with_customers", "warn", "messaging not tested with ICP buyers", "test the hero line with 5 ICP buyers, then set tested_with_customers true"),
        ("per_persona_talk_tracks", "info", "no per-persona talk tracks: each buyer needs different framing", "write one talk track per buying persona")):
        if m.get(key) is not True:
            out.append(issue(sev, "messaging", key, f"messaging.{key} = {m.get(key)!r}", why, fix))
    return out


def check_metrics(state: dict) -> list:
    metrics = need(state, "metrics", list, "a list")
    if not metrics:
        return [issue("fail", "metrics", "metrics-present", "metrics = (missing or empty)", "no success metrics defined",
                      'add 3-6 metrics as {"name", "target", "owner"} covering pipeline, conversion and quality')]
    out = []
    for i, m in enumerate(metrics):
        if not isinstance(m, dict):
            raise InputError(f"metrics[{i}] must be an object, got {type(m).__name__}")
    if len(metrics) < 3:
        out.append(issue("warn", "metrics", "metrics-count", f"{len(metrics)} metric(s)",
                         "fewer than 3 metrics (heuristic: pipeline + conversion + quality)", "add a metric for each missing area"))
    for m in metrics:
        name = s(m.get("name")) or "(unnamed)"
        tgt = s(m.get("target"))
        if not tgt:
            out.append(issue("warn", "metrics", "metric-target", f'metric "{name}", target = (missing)',
                             f'"{name}" has no target', f'set a numeric target with a date for "{name}"'))
        elif not re.search(r"\d", tgt):
            out.append(issue("warn", "metrics", "metric-target-numeric", f'metric "{name}", target = "{tgt}"',
                             "target has no number, so it cannot be missed", f'rewrite as a number and date, e.g. "12 by end of Q3"'))
        if not s(m.get("owner")):
            out.append(issue("warn", "metrics", "metric-owner", f'metric "{name}", owner = (missing)',
                             f'"{name}" has no owner', f'name one owner for "{name}"'))
    return out


def check_launch(state: dict) -> list:
    ls = need(state, "launch_sequence", dict, "an object")
    if not ls:
        return [issue("warn", "launch_sequence", "launch-present", "launch_sequence = (missing)",
                      "no launch sequence: the launch will be a moment, not a campaign",
                      'add launch_sequence with t_minus_90_done and lighthouse_customers_count')]
    out = []
    if ls.get("t_minus_90_done") is not True:
        out.append(issue("info", "launch_sequence", "t90", f"t_minus_90_done = {ls.get('t_minus_90_done')!r}",
                         "T-90 milestones not done: verify the launch date is realistic", "lock ICP and positioning, then set t_minus_90_done true"))
    lh = ls.get("lighthouse_customers_count")
    if lh is None:
        out.append(issue("warn", "launch_sequence", "lighthouse-present", "lighthouse_customers_count = (missing)",
                         "lighthouse customer count not given", "set lighthouse_customers_count to the number of signed commitments"))
    elif isinstance(lh, bool) or not isinstance(lh, (int, float)):
        raise InputError(f"launch_sequence.lighthouse_customers_count must be a number, got {lh!r}")
    elif lh < 3:
        out.append(issue("warn", "launch_sequence", "lighthouse-count", f"lighthouse_customers_count = {lh:g}",
                         f"{lh:g} lighthouse customer(s); 3+ gives launch credibility (heuristic)",
                         f"secure {3 - int(lh)} more committed reference customers before the announcement"))
    return out


def check_alignment(state: dict) -> list:
    out = []
    if state.get("cross_functional_aligned") is not True:
        out.append(issue("warn", "alignment", "aligned", f"cross_functional_aligned = {state.get('cross_functional_aligned')!r}",
                         "cross-functional alignment not confirmed", "hold one sync with product, marketing, sales, CS and the CEO; record the decisions, then set true"))
    b = num(state, "budget_usd")
    if not b or b <= 0:
        out.append(issue("warn", "budget", "budget-present", f"budget_usd = {state.get('budget_usd')!r}",
                         "no budget allocated", "set budget_usd to the approved launch budget"))
    return out


def audit(state: dict) -> dict[str, Any]:
    icp_issues, _ = check_icp(state)
    issues = (icp_issues + check_motion(state) + check_channels(state) + check_messaging(state)
              + check_metrics(state) + check_launch(state) + check_alignment(state))
    issues.sort(key=lambda i: SEV_ORDER[i["severity"]])
    sev = {k: sum(1 for i in issues if i["severity"] == k) for k in SEV_ORDER}
    actionable = [i for i in issues if i["severity"] != "info"]
    chans = state.get("channels") if isinstance(state.get("channels"), list) else []
    mets = state.get("metrics") if isinstance(state.get("metrics"), list) else []
    n = len(actionable)
    verdict = "PASS" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}"
    return {
        "verdict": verdict,
        "gtm_name": s(state.get("gtm_name")),
        "as_of": s(state.get("as_of")),
        "read": {"keys_found": sorted(k for k in state if k in KNOWN_KEYS),
                 "keys_ignored": sorted(k for k in state if k not in KNOWN_KEYS),
                 "channels": len(chans), "metrics": len(mets)},
        "motion": s(state.get("motion")),
        "avg_acv_usd": state.get("avg_acv_usd"),
        "severity_counts": sev,
        "issues": issues,
        "next_actions": [f"{i['component']}: {i['fix']}" for i in actionable[:3]],
        "note": "Boolean flags (tested_with_customers, specific_enough, ...) are self-reported and not verified.",
    }


def render_text(r: dict) -> str:
    L = [f"GTM Strategy Audit: {r['gtm_name'] or '(unnamed)'}" + (f" (as of {r['as_of']})" if r["as_of"] else "")]
    rd = r["read"]
    L.append(f"Read: {len(rd['keys_found'])} known key(s), {rd['channels']} channel(s), {rd['metrics']} metric(s)"
             + (f"; ignored unknown: {', '.join(rd['keys_ignored'])}" if rd["keys_ignored"] else ""))
    sc = r["severity_counts"]
    L.append(f"Severity: fail {sc['fail']} | warn {sc['warn']} | info {sc['info']}\n")
    if r["issues"]:
        L.append("| Severity | Component | Input | Finding | Fix |")
        L.append("|----------|-----------|-------|---------|-----|")
        for i in r["issues"]:
            L.append(f"| {i['severity']} | {i['component']} | {i['quote'].replace('|', '/')} | {i['message'].replace('|', '/')} | {i['fix'].replace('|', '/')} |")
        L.append("")
    if r["next_actions"]:
        L.append("Next actions:")
        L += [f"{n}. {a}" for n, a in enumerate(r["next_actions"], 1)]
        L.append("")
    L.append(r["note"])
    L.append(r["verdict"])
    return "\n".join(L)


def load(path: str | None) -> dict:
    if not path:
        raise InputError("no input: pass a GTM JSON file (see --help for the schema)")
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read {path}: {e}")
    if not text.strip():
        raise InputError(f"{path} is empty")
    try:
        state = json.loads(text)
    except json.JSONDecodeError as e:
        raise InputError(f"invalid JSON in {path}: {e}")
    if not isinstance(state, dict):
        raise InputError("top level must be a JSON object (see --help for the schema)")
    if not (set(state) & KNOWN_KEYS):
        raise InputError("no GTM keys found (expected e.g. icp, motion, channels, metrics); see --help")
    return state


def main() -> int:
    p = argparse.ArgumentParser(description="Audit a GTM strategy plan (JSON).",
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("file", nargs="?", help="GTM plan JSON file")
    p.add_argument("--input", help="GTM plan JSON file (same as positional)")
    p.add_argument("--format", choices=["text", "json", "markdown"], default="text",
                   help="text (default; markdown is an alias) or json")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the report to this file")
    a = p.parse_args()
    try:
        report = audit(load(a.input or a.file))
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out = json.dumps(report, indent=2) if (a.json or a.format == "json") else render_text(report)
    if a.output:
        try:
            Path(a.output).write_text(out + "\n", encoding="utf-8")
        except OSError as e:
            print(f"error: cannot write {a.output}: {e}", file=sys.stderr)
            return 2
        print(f"wrote {a.output}", file=sys.stderr)
    else:
        print(out)
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
