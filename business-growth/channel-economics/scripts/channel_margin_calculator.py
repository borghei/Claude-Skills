#!/usr/bin/env python3
"""
channel_margin_calculator.py - net contribution margin of one deal, per channel.

Reads a deal YAML (customer_payment or acv, cogs_pct, optional per-channel cost
overrides, optional min_contribution_pct) and a channel. Cost lines you do not supply
fall back to HEURISTIC defaults (illustrative, not benchmarks); every such line is
listed under "assumptions" so you can replace it with your own number.

Usage:
    python3 channel_margin_calculator.py --deal assets/sample_deal.yaml --channel reseller
    python3 channel_margin_calculator.py --deal assets/sample_deal.yaml --channel all
    python3 channel_margin_calculator.py --deal assets/flawed_deal.yaml --channel all --format json

Exit codes: 0 every channel clears the target, 1 a channel is below the target
(default target: contribution >= 0%; set min_contribution_pct in the deal), 2 unusable input.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import asdict, dataclass

from channel_common import InputError, add_common_args, emit, fmt_of, num, parse_yaml, read_text

# HEURISTIC starting points (fractions of customer payment). Not sourced benchmarks.
CHANNEL_DEFAULTS = {
    "direct": {"partner_margin_pct": 0, "sales_cost_pct": 0.25, "marketing_cost_pct": 0.10, "csm_cost_pct": 0.05,
               "enablement_cost_pct": 0, "channel_ops_pct": 0, "support_cost_pct": 0.03},
    "reseller": {"partner_margin_pct": 0.25, "sales_cost_pct": 0.05, "marketing_cost_pct": 0.05, "csm_cost_pct": 0.02,
                 "enablement_cost_pct": 0.025, "channel_ops_pct": 0.015, "support_cost_pct": 0.015},
    "var": {"partner_margin_pct": 0.35, "sales_cost_pct": 0.05, "marketing_cost_pct": 0.05, "csm_cost_pct": 0.015,
            "enablement_cost_pct": 0.025, "channel_ops_pct": 0.015, "support_cost_pct": 0.015},
    "marketplace": {"partner_margin_pct": 0.03, "sales_cost_pct": 0.08, "marketing_cost_pct": 0.05, "csm_cost_pct": 0.03,
                    "enablement_cost_pct": 0.015, "channel_ops_pct": 0.01, "support_cost_pct": 0.02},
    "oem": {"partner_margin_pct": 0.45, "sales_cost_pct": 0.05, "marketing_cost_pct": 0.01, "csm_cost_pct": 0.005,
            "enablement_cost_pct": 0.05, "channel_ops_pct": 0.03, "support_cost_pct": 0.05},
    "msp": {"partner_margin_pct": 0.35, "sales_cost_pct": 0.05, "marketing_cost_pct": 0.04, "csm_cost_pct": 0.015,
            "enablement_cost_pct": 0.03, "channel_ops_pct": 0.02, "support_cost_pct": 0.04},
}
COST_KEYS = ["sales_cost_pct", "marketing_cost_pct", "csm_cost_pct", "enablement_cost_pct",
             "channel_ops_pct", "support_cost_pct"]


@dataclass
class ChannelMargin:
    channel: str
    customer_payment: float
    partner_margin: float
    revenue_to_us: float
    cogs: float
    sales_cost: float
    marketing_cost: float
    csm_cost: float
    enablement_cost: float
    channel_ops_cost: float
    support_cost: float
    net_contribution: float
    net_contribution_pct: float


def load_deal(path: str) -> dict:
    deal = parse_yaml(read_text(path, "deal"))
    if not deal:
        raise InputError(f"deal file has no YAML mapping: {path}")
    key = "customer_payment" if "customer_payment" in deal else "acv" if "acv" in deal else None
    if key is None:
        raise InputError("deal needs 'customer_payment' (or 'acv'): the price the customer pays")
    pay = num(deal[key], key, "deal")
    if pay <= 0:
        raise InputError(f"deal: '{key}' must be > 0, got {deal[key]!r}")
    if "cogs_pct" not in deal:
        raise InputError("deal needs 'cogs_pct' (fraction of our revenue, e.g. 0.15): no default is assumed")
    deal["_pay"] = pay
    deal["_cogs"] = num(deal["cogs_pct"], "cogs_pct", "deal", 0, 1)
    deal["_target"] = num(deal.get("min_contribution_pct", 0), "min_contribution_pct", "deal", -1, 1)
    ov = deal.get("channel_overrides") or {}
    if not isinstance(ov, dict):
        raise InputError("deal: 'channel_overrides' must be a mapping of channel -> cost lines")
    for ch, lines in ov.items():
        if ch not in CHANNEL_DEFAULTS:
            raise InputError(f"deal: channel_overrides names unknown channel {ch!r}; known: {', '.join(CHANNEL_DEFAULTS)}")
        for k, v in (lines or {}).items():
            if k not in CHANNEL_DEFAULTS[ch]:
                raise InputError(f"deal: channel_overrides.{ch} has unknown line {k!r}; known: {', '.join(CHANNEL_DEFAULTS[ch])}")
            num(v, k, f"channel_overrides.{ch}", 0, 1)
    deal["_ov"] = ov
    return deal


def config_for(deal: dict, channel: str) -> tuple[dict, list[str]]:
    given = deal["_ov"].get(channel) or {}
    cfg = {**CHANNEL_DEFAULTS[channel], **given}
    assumed = [f"{k.replace('_pct', '')} {CHANNEL_DEFAULTS[channel][k]:.1%}" for k in CHANNEL_DEFAULTS[channel] if k not in given]
    return cfg, assumed


def compute(deal: dict, channel: str) -> tuple[ChannelMargin, dict, list[str]]:
    cfg, assumed = config_for(deal, channel)
    pay, cogs_pct = deal["_pay"], deal["_cogs"]
    pm = pay * cfg["partner_margin_pct"]
    rev = pay - pm
    cogs = rev * cogs_pct
    lines = {k: pay * cfg[k] for k in COST_KEYS}
    net = rev - cogs - sum(lines.values())
    m = ChannelMargin(channel, round(pay, 2), round(pm, 2), round(rev, 2), round(cogs, 2),
                      round(lines["sales_cost_pct"], 2), round(lines["marketing_cost_pct"], 2),
                      round(lines["csm_cost_pct"], 2), round(lines["enablement_cost_pct"], 2),
                      round(lines["channel_ops_pct"], 2), round(lines["support_cost_pct"], 2),
                      round(net, 2), round(100 * net / pay, 1))
    return m, cfg, assumed


def findings_for(m: ChannelMargin, cfg: dict, target: float) -> list[dict]:
    out = []
    if m.net_contribution_pct / 100 < target - 1e-9:
        other = sum(cfg[k] for k in COST_KEYS)
        cogs = 0 if m.revenue_to_us == 0 else m.cogs / m.revenue_to_us
        # solve (1-pm)(1-cogs) - other = target for pm
        max_pm = 1 - (target + other) / (1 - cogs) if cogs < 1 else None
        what = "negative" if m.net_contribution < 0 else "below target"
        fix = (f"cut partner_margin_pct from {cfg['partner_margin_pct']:.1%} to at most {max_pm:.1%}"
               if max_pm is not None and 0 <= max_pm < cfg["partner_margin_pct"]
               else "cut cost lines (the partner margin alone cannot close the gap)")
        out.append({"channel": m.channel, "rule": "contribution-floor",
                    "quote": f"{m.channel}: net contribution ${m.net_contribution:,.0f} ({m.net_contribution_pct}%) on ${m.customer_payment:,.0f}",
                    "threshold": f"target >= {target:.0%} of customer payment ({what})",
                    "fix": fix + f"; or lower another cost line by {(target - m.net_contribution_pct / 100):.1%} of price"})
    return out


def render(margins, deal, assumed_all, findings) -> str:
    out = ["# Channel Margin Comparison", "",
           f"Read: deal {deal.get('deal_id', '(no deal_id)')}, customer payment ${deal['_pay']:,.0f}, "
           f"COGS {deal['_cogs']:.0%} of our revenue, target contribution >= {deal['_target']:.0%}", ""]
    out.append("| Line | " + " | ".join(m.channel.upper() for m in margins) + " |")
    out.append("|------|" + "|".join("---" for _ in margins) + "|")
    for label, attr in [("Customer payment", "customer_payment"), ("Partner margin", "partner_margin"),
                        ("Revenue to us", "revenue_to_us"), ("COGS", "cogs"), ("Sales cost", "sales_cost"),
                        ("Marketing cost", "marketing_cost"), ("CSM cost", "csm_cost"),
                        ("Enablement", "enablement_cost"), ("Channel ops", "channel_ops_cost"),
                        ("Support cost", "support_cost"), ("**Net contribution**", "net_contribution")]:
        out.append(f"| {label} | " + " | ".join(f"${getattr(m, attr):,.0f}" for m in margins) + " |")
    out.append("| **Net contribution %** | " + " | ".join(f"**{m.net_contribution_pct}%**" for m in margins) + " |")
    if len(margins) > 1:
        best = max(margins, key=lambda m: m.net_contribution)
        out += ["", f"Best per-deal contribution: {best.channel} at ${best.net_contribution:,.0f}. "
                "Per-deal margin ignores volume; weigh it against how many deals the channel can deliver."]
    if assumed_all:
        out += ["", "Assumptions: heuristic defaults (not benchmarks) used for lines you did not supply; set them in channel_overrides:"]
        for ch, items in assumed_all.items():
            out.append(f"- {ch}: " + "; ".join(items))
    out.append("")
    for f in findings:
        out.append(f"- FINDING [{f['rule']}] {f['quote']} (threshold: {f['threshold']}). Fix: {f['fix']}")
    out += ["", "Next actions:"] + [f"{i}. {a}" for i, a in enumerate(next_actions(findings), 1)]
    out.append("")
    out.append(f"FIX {len(findings)} channel(s) below target" if findings else "PASS: every channel clears the contribution target")
    return "\n".join(out)


def next_actions(findings) -> list[str]:
    if not findings:
        return ["Replace each heuristic default with your contract and cost numbers, then re-run."]
    return [f"Renegotiate or restructure {f['channel']}: {f['fix'].split(';')[0]}" for f in findings[:3]]


def main() -> int:
    p = argparse.ArgumentParser(description="Net contribution margin of a deal per channel",
                                epilog=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--deal", required=True, help="Deal spec YAML")
    p.add_argument("--channel", required=True, help="direct / reseller / var / marketplace / oem / msp / all")
    add_common_args(p)
    args = p.parse_args()
    try:
        deal = load_deal(args.deal)
        if args.channel == "all":
            channels = list(CHANNEL_DEFAULTS)
        elif args.channel in CHANNEL_DEFAULTS:
            channels = [args.channel]
        else:
            raise InputError(f"unknown channel {args.channel!r}; use one of: {', '.join(CHANNEL_DEFAULTS)}, all")
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    margins, findings, assumed_all = [], [], {}
    for c in channels:
        m, cfg, assumed = compute(deal, c)
        margins.append(m)
        if assumed:
            assumed_all[c] = assumed
        findings += findings_for(m, cfg, deal["_target"])
    fmt = fmt_of(args)
    text = render(margins, deal, assumed_all, findings)
    result = {"verdict": "FIX" if findings else "PASS", "read": {"deal_id": deal.get("deal_id", ""),
              "customer_payment": deal["_pay"], "cogs_pct": deal["_cogs"], "target": deal["_target"]},
              "assumptions": assumed_all, "margins": [asdict(m) for m in margins], "findings": findings,
              "next_actions": next_actions(findings), "markdown": text}
    return emit(result, text, fmt, args.output)


if __name__ == "__main__":
    sys.exit(main())
