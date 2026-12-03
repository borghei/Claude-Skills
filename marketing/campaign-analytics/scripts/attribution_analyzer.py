#!/usr/bin/env python3
"""
Attribution Analyzer - Multi-touch attribution modeling for marketing campaigns.

Implements 5 attribution models:
  - first-touch: 100% credit to first interaction
  - last-touch: 100% credit to last interaction
  - linear: Equal credit across all touchpoints
  - time-decay: Exponential decay favoring recent touchpoints
  - position-based: 40% first, 40% last, 20% split among middle

Exit codes: 0 clean, 1 data-quality findings (journeys skipped), 2 unusable input.
Journeys that cannot be used (bad timestamp, converted without revenue, ...) are
reported, never scored as zero or filled with a default revenue.

Usage:
    python attribution_analyzer.py data.json
    python attribution_analyzer.py data.json --model time-decay
    python attribution_analyzer.py data.json --model time-decay --half-life 14
    python attribution_analyzer.py data.json --format json

AI assistant traffic:
  Touchpoints are reclassified to the ``ai_assistant`` channel when their
  ``referrer``, ``source`` or ``utm_source`` field (or the channel label itself)
  matches a known AI assistant domain (chatgpt.com, perplexity.ai,
  gemini.google.com, claude.ai, copilot.microsoft.com, ...) or GA4's
  ``ai-assistant`` medium. Google AI Overviews / AI Mode clicks arrive from
  google.com and are NOT reclassified (GA4 counts them as Organic Search).
  Disable with --no-ai-reclassify.
"""

import argparse
import json
import sys
from datetime import datetime
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse


MODELS = ["first-touch", "last-touch", "linear", "time-decay", "position-based"]

AI_ASSISTANT_CHANNEL = "ai_assistant"

# Known AI assistant referrer hosts (as of September 2026). Subdomains match too.
# Review quarterly -- assistant domains change.
AI_ASSISTANT_DOMAINS = (
    "chatgpt.com",
    "chat.openai.com",
    "perplexity.ai",
    "gemini.google.com",
    "bard.google.com",
    "claude.ai",
    "copilot.microsoft.com",
    "chat.deepseek.com",
    "grok.com",
    "meta.ai",
    "chat.mistral.ai",
    "you.com",
    "phind.com",
)

# Channel labels that already mean "AI assistant" (e.g., GA4 medium "ai-assistant").
AI_ASSISTANT_ALIASES = {"ai_assistant", "ai-assistant", "ai assistant", "(ai-assistant)"}


def _host(value: str) -> str:
    """Return a lowercase host from a URL or bare domain string ('' if none)."""
    value = (value or "").strip().lower()
    if not value:
        return ""
    if "://" not in value:
        value = "//" + value
    host = urlparse(value).hostname or ""
    return host[4:] if host.startswith("www.") else host


def is_ai_assistant_source(value: str) -> bool:
    """True if value is an AI assistant alias or a URL/domain on the known list."""
    if not value:
        return False
    if value.strip().lower() in AI_ASSISTANT_ALIASES:
        return True
    host = _host(value)
    return any(host == d or host.endswith("." + d) for d in AI_ASSISTANT_DOMAINS)


def classify_ai_assistant(journeys: List[Dict]) -> int:
    """Reclassify AI assistant touchpoints to the ai_assistant channel in place.

    Checks the channel label plus optional referrer / source / utm_source fields.
    Returns the number of touchpoints reclassified.
    """
    changed = 0
    for journey in journeys:
        for tp in journey.get("touchpoints", []):
            if tp.get("channel") == AI_ASSISTANT_CHANNEL:
                continue
            candidates = [tp.get("channel", "")] + [
                tp.get(k, "") for k in ("referrer", "source", "utm_source")
            ]
            if any(isinstance(c, str) and is_ai_assistant_source(c) for c in candidates):
                tp["channel"] = AI_ASSISTANT_CHANNEL
                changed += 1
    return changed


def safe_divide(numerator: float, denominator: float, default: float = 0.0) -> float:
    """Safely divide two numbers, returning default if denominator is zero."""
    if denominator == 0:
        return default
    return numerator / denominator


def parse_timestamp(ts: str) -> datetime:
    """Parse an ISO-format timestamp string into a datetime object."""
    if not isinstance(ts, str):
        raise ValueError(f"Cannot parse timestamp: {ts!r}")
    ts = ts.strip()
    if ts.endswith("Z"):
        ts = ts[:-1]
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(ts, fmt)
        except ValueError:
            continue
    raise ValueError(f"Cannot parse timestamp: {ts}")


def first_touch_attribution(journeys: List[Dict]) -> Dict[str, float]:
    """First-touch: 100% credit to the first touchpoint in each journey."""
    credits: Dict[str, float] = {}
    for journey in journeys:
        if not journey.get("converted", False):
            continue
        touchpoints = journey.get("touchpoints", [])
        if not touchpoints:
            continue
        sorted_tp = sorted(touchpoints, key=lambda t: parse_timestamp(t["timestamp"]))
        channel = sorted_tp[0]["channel"]
        revenue = journey["revenue"]
        credits[channel] = credits.get(channel, 0.0) + revenue
    return credits


def last_touch_attribution(journeys: List[Dict]) -> Dict[str, float]:
    """Last-touch: 100% credit to the last touchpoint in each journey."""
    credits: Dict[str, float] = {}
    for journey in journeys:
        if not journey.get("converted", False):
            continue
        touchpoints = journey.get("touchpoints", [])
        if not touchpoints:
            continue
        sorted_tp = sorted(touchpoints, key=lambda t: parse_timestamp(t["timestamp"]))
        channel = sorted_tp[-1]["channel"]
        revenue = journey["revenue"]
        credits[channel] = credits.get(channel, 0.0) + revenue
    return credits


def linear_attribution(journeys: List[Dict]) -> Dict[str, float]:
    """Linear: Equal credit split across all touchpoints in each journey."""
    credits: Dict[str, float] = {}
    for journey in journeys:
        if not journey.get("converted", False):
            continue
        touchpoints = journey.get("touchpoints", [])
        if not touchpoints:
            continue
        revenue = journey["revenue"]
        share = safe_divide(revenue, len(touchpoints))
        for tp in touchpoints:
            channel = tp["channel"]
            credits[channel] = credits.get(channel, 0.0) + share
    return credits


def time_decay_attribution(journeys: List[Dict], half_life_days: float = 7.0) -> Dict[str, float]:
    """Time-decay: Exponential decay giving more credit to recent touchpoints.

    Uses a configurable half-life (in days). Touchpoints closer to conversion
    receive exponentially more credit.
    """
    import math

    credits: Dict[str, float] = {}
    decay_rate = math.log(2) / half_life_days

    for journey in journeys:
        if not journey.get("converted", False):
            continue
        touchpoints = journey.get("touchpoints", [])
        if not touchpoints:
            continue

        revenue = journey["revenue"]
        sorted_tp = sorted(touchpoints, key=lambda t: parse_timestamp(t["timestamp"]))
        conversion_time = parse_timestamp(sorted_tp[-1]["timestamp"])

        # Calculate raw weights
        weights: List[float] = []
        for tp in sorted_tp:
            tp_time = parse_timestamp(tp["timestamp"])
            days_before = (conversion_time - tp_time).total_seconds() / 86400.0
            weight = math.exp(-decay_rate * days_before)
            weights.append(weight)

        total_weight = sum(weights)
        if total_weight == 0:
            continue

        for i, tp in enumerate(sorted_tp):
            channel = tp["channel"]
            share = safe_divide(weights[i], total_weight) * revenue
            credits[channel] = credits.get(channel, 0.0) + share

    return credits


def position_based_attribution(journeys: List[Dict]) -> Dict[str, float]:
    """Position-based: 40% first, 40% last, 20% split among middle touchpoints."""
    credits: Dict[str, float] = {}
    for journey in journeys:
        if not journey.get("converted", False):
            continue
        touchpoints = journey.get("touchpoints", [])
        if not touchpoints:
            continue

        revenue = journey["revenue"]
        sorted_tp = sorted(touchpoints, key=lambda t: parse_timestamp(t["timestamp"]))

        if len(sorted_tp) == 1:
            channel = sorted_tp[0]["channel"]
            credits[channel] = credits.get(channel, 0.0) + revenue
        elif len(sorted_tp) == 2:
            first_channel = sorted_tp[0]["channel"]
            last_channel = sorted_tp[-1]["channel"]
            credits[first_channel] = credits.get(first_channel, 0.0) + revenue * 0.5
            credits[last_channel] = credits.get(last_channel, 0.0) + revenue * 0.5
        else:
            first_channel = sorted_tp[0]["channel"]
            last_channel = sorted_tp[-1]["channel"]
            credits[first_channel] = credits.get(first_channel, 0.0) + revenue * 0.4
            credits[last_channel] = credits.get(last_channel, 0.0) + revenue * 0.4

            middle_count = len(sorted_tp) - 2
            middle_share = safe_divide(revenue * 0.2, middle_count)
            for tp in sorted_tp[1:-1]:
                channel = tp["channel"]
                credits[channel] = credits.get(channel, 0.0) + middle_share

    return credits


def run_model(model_name: str, journeys: List[Dict], half_life: float = 7.0) -> Dict[str, float]:
    """Dispatch to the appropriate attribution model."""
    if model_name == "first-touch":
        return first_touch_attribution(journeys)
    elif model_name == "last-touch":
        return last_touch_attribution(journeys)
    elif model_name == "linear":
        return linear_attribution(journeys)
    elif model_name == "time-decay":
        return time_decay_attribution(journeys, half_life)
    elif model_name == "position-based":
        return position_based_attribution(journeys)
    else:
        raise ValueError(f"Unknown model: {model_name}. Choose from: {', '.join(MODELS)}")


def _num(v: Any) -> Optional[float]:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    if v != v or v in (float("inf"), float("-inf")):
        return None
    return float(v)


def validate_journeys(journeys: List[Any]) -> Dict[str, Any]:
    """Split journeys into usable ones and findings. Nothing is defaulted."""
    clean: List[Dict] = []
    findings: List[Dict[str, str]] = []
    for idx, j in enumerate(journeys):
        jid = j.get("journey_id", f"#{idx + 1}") if isinstance(j, dict) else f"#{idx + 1}"
        if not isinstance(j, dict):
            findings.append({"journey": str(jid), "problem": f"journey is not an object: {json.dumps(j)[:60]}",
                             "rule": "each journey must be an object", "fix": "make it {\"touchpoints\": [...], \"converted\": bool, \"revenue\": number}"})
            continue
        tps = j.get("touchpoints")
        if not isinstance(tps, list) or not tps:
            findings.append({"journey": str(jid), "problem": f"touchpoints = {json.dumps(tps)}",
                             "rule": "a journey needs at least one touchpoint", "fix": "add touchpoints with channel and timestamp, or remove the journey"})
            continue
        bad = None
        for tp in tps:
            if not isinstance(tp, dict) or not isinstance(tp.get("channel"), str) or not tp["channel"].strip():
                bad = (f"touchpoint {json.dumps(tp)[:60]}", "touchpoint needs a non-empty string 'channel'",
                       "set channel to e.g. email, paid_search, organic_search")
                break
            try:
                parse_timestamp(tp.get("timestamp"))
            except ValueError:
                bad = (f"{tp['channel']} timestamp = {json.dumps(tp.get('timestamp'))}",
                       "timestamp must be ISO (YYYY-MM-DD[THH:MM:SS])",
                       "rewrite it as e.g. 2025-10-01T10:00:00")
                break
        if bad:
            findings.append({"journey": str(jid), "problem": bad[0], "rule": bad[1], "fix": bad[2]})
            continue
        conv = j.get("converted", False)
        if not isinstance(conv, bool):
            findings.append({"journey": str(jid), "problem": f"converted = {json.dumps(conv)}",
                             "rule": "converted must be true or false", "fix": "set converted to true or false"})
            continue
        item = dict(j)
        if conv:
            rev = _num(j.get("revenue"))
            if rev is None or rev < 0:
                findings.append({"journey": str(jid), "problem": f"converted but revenue = {json.dumps(j.get('revenue'))}",
                                 "rule": "converted journeys need a numeric revenue >= 0 (not defaulted)",
                                 "fix": "add the order value, e.g. \"revenue\": 120.00"})
                continue
            item["revenue"] = rev
        clean.append(item)
    return {"journeys": clean, "findings": findings}


def compute_summary(journeys: List[Dict], total_read: int) -> Dict[str, Any]:
    """Compute summary statistics about the usable journey data."""
    converted = sum(1 for j in journeys if j.get("converted", False))
    total_revenue = sum(j["revenue"] for j in journeys if j.get("converted", False))
    all_channels = set()
    for j in journeys:
        for tp in j.get("touchpoints", []):
            all_channels.add(tp["channel"])
    return {
        "journeys_read": total_read,
        "journeys_used": len(journeys),
        "journeys_skipped": total_read - len(journeys),
        "converted_journeys": converted,
        "conversion_rate": round(safe_divide(converted, len(journeys)) * 100, 2),
        "total_revenue": round(total_revenue, 2),
        "channels_observed": sorted(all_channels),
    }


def build_observations(models: Dict[str, Dict[str, float]]) -> List[str]:
    """Internal-heuristic notes (do not change the exit code)."""
    obs: List[str] = []
    if "first-touch" in models and "last-touch" in models:
        f, l = models["first-touch"], models["last-touch"]
        ft, lt = sum(f.values()) or 1.0, sum(l.values()) or 1.0
        for ch in sorted(set(f) | set(l)):
            diff = (l.get(ch, 0.0) / lt - f.get(ch, 0.0) / ft) * 100
            if abs(diff) >= 20:
                role = "closer" if diff > 0 else "opener"
                obs.append(f"{ch}: share is {f.get(ch, 0.0) / ft * 100:.0f}% first-touch vs "
                           f"{l.get(ch, 0.0) / lt * 100:.0f}% last-touch ({diff:+.0f} pts, heuristic >= 20 pts): "
                           f"it works as {"an" if role == "opener" else "a"} {role}; judge it on that role, not on one model.")
    if "last-touch" in models and models["last-touch"]:
        lt = sum(models["last-touch"].values()) or 1.0
        d = models["last-touch"].get("direct", 0.0) / lt * 100
        if d >= 50:
            obs.append(f"direct holds {d:.0f}% of last-touch revenue (heuristic >= 50%): "
                       "likely untagged traffic; check UTM tagging before moving budget.")
    return obs


def build_result(data: Any, model: Optional[str], half_life: float, reclassify: bool) -> Dict[str, Any]:
    if not isinstance(data, dict) or not isinstance(data.get("journeys"), list) or not data["journeys"]:
        raise ValueError("input must be a JSON object with a non-empty 'journeys' array")
    if half_life <= 0:
        raise ValueError("--half-life must be greater than 0")
    v = validate_journeys(data["journeys"])
    journeys = v["journeys"]
    if not any(j["converted"] for j in journeys):
        raise ValueError(f"no usable converted journeys to attribute ({len(data['journeys'])} read, "
                         f"{len(v['findings'])} skipped as invalid)")
    reclass = classify_ai_assistant(journeys) if reclassify else 0
    models_to_run = [model] if model else MODELS
    models = {m: {ch: round(c, 2) for ch, c in run_model(m, journeys, half_life).items()} for m in models_to_run}
    summary = compute_summary(journeys, len(data["journeys"]))
    if reclass:
        summary["ai_assistant_reclassified"] = reclass
    findings = v["findings"]
    obs = build_observations(models)
    actions: List[str] = []
    if findings:
        actions.append(f"Fix the {len(findings)} skipped journey record(s) above and re-run; revenue shown excludes them.")
    if obs:
        actions.append("Compare first-touch and last-touch before shifting budget: " + obs[0].split(":")[0] + " changes role between models.")
    return {"verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
            "summary": summary, "models": models, "findings": findings,
            "observations": obs, "next_actions": actions[:3]}


def format_text(results: Dict[str, Any]) -> str:
    """Format results as human-readable text."""
    lines: List[str] = []
    lines.append("=" * 70)
    lines.append("MULTI-TOUCH ATTRIBUTION ANALYSIS")
    lines.append("=" * 70)

    summary = results["summary"]
    lines.append("")
    lines.append("SUMMARY")
    lines.append(f"  Journeys read:      {summary['journeys_read']} ({summary['journeys_used']} used, {summary['journeys_skipped']} skipped)")
    lines.append(f"  Converted:          {summary['converted_journeys']}")
    lines.append(f"  Conversion Rate:    {summary['conversion_rate']}%")
    lines.append(f"  Total Revenue:      ${summary['total_revenue']:,.2f}")
    lines.append(f"  Channels Observed:  {', '.join(summary['channels_observed'])}")
    if summary.get("ai_assistant_reclassified"):
        lines.append(f"  AI Assistant:       {summary['ai_assistant_reclassified']} touchpoint(s) reclassified to '{AI_ASSISTANT_CHANNEL}'")

    for model_name, credits in results["models"].items():
        lines.append("")
        lines.append("-" * 70)
        lines.append(f"MODEL: {model_name.upper()}")
        lines.append("-" * 70)
        total_credit = sum(credits.values())
        sorted_channels = sorted(credits.items(), key=lambda x: x[1], reverse=True)
        lines.append(f"  {'Channel':<25} {'Revenue Credit':>15} {'Share':>10}")
        lines.append(f"  {'-'*25} {'-'*15} {'-'*10}")
        for channel, credit in sorted_channels:
            pct = safe_divide(credit, total_credit) * 100
            lines.append(f"  {channel:<25} ${credit:>13,.2f} {pct:>8.1f}%")
        lines.append(f"  {'TOTAL':<25} ${total_credit:>13,.2f} {'100.0%':>10}")

    if len(results["models"]) > 1:
        lines.append("")
        lines.append("=" * 70)
        lines.append("CROSS-MODEL COMPARISON")
        lines.append("=" * 70)
        all_channels_sorted = sorted({ch for c in results["models"].values() for ch in c})
        model_names = list(results["models"].keys())
        header = f"  {'Channel':<20}"
        for mn in model_names:
            header += f" {mn.replace('-', ' ').title():>14}"
        lines.append(header)
        lines.append(f"  {'-'*20}" + f" {'-'*14}" * len(model_names))
        for ch in all_channels_sorted:
            row = f"  {ch:<20}"
            for mn in model_names:
                row += f" ${results['models'][mn].get(ch, 0.0):>12,.2f}"
            lines.append(row)

    if results["observations"]:
        lines.append("")
        lines.append("OBSERVATIONS (do not affect exit code)")
        for o in results["observations"]:
            lines.append(f"  - {o}")
    if results["findings"]:
        lines.append("")
        lines.append("FINDINGS")
        for i, f in enumerate(results["findings"], 1):
            lines.append(f"  {i}. journey {f['journey']}: {f['problem']}")
            lines.append(f"     rule: {f['rule']}")
            lines.append(f"     fix:  {f['fix']}")
    if results["next_actions"]:
        lines.append("")
        lines.append("NEXT ACTIONS")
        for i, a in enumerate(results["next_actions"], 1):
            lines.append(f"  {i}. {a}")
    lines.append("")
    lines.append(results["verdict"])
    return "\n".join(lines)


def main() -> None:
    """Main entry point for the attribution analyzer."""
    parser = argparse.ArgumentParser(
        description="Multi-touch attribution analyzer for marketing campaigns. "
                    "Exit 0 clean, 1 findings, 2 unusable input.",
        epilog="Example: python attribution_analyzer.py data.json --model linear --format json",
    )
    parser.add_argument("input_file", help="Path to JSON file containing journey/touchpoint data")
    parser.add_argument("--model", choices=MODELS, default=None,
                        help="Run a specific attribution model (default: run all 5 models)")
    parser.add_argument("--half-life", type=float, default=7.0,
                        help="Half-life in days for time-decay model (default: 7)")
    parser.add_argument("--format", choices=["json", "text"], default="text", dest="output_format",
                        help="Output format (default: text)")
    parser.add_argument("--json", action="store_const", const="json", dest="output_format",
                        help="Alias for --format json")
    parser.add_argument("--no-ai-reclassify", action="store_true",
                        help="Do not reclassify AI assistant referrals (chatgpt.com, perplexity.ai, ...) to 'ai_assistant'")
    args = parser.parse_args()

    try:
        with open(args.input_file, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, UnicodeDecodeError) as e:
        print(f"Error: cannot read {args.input_file}: {e}", file=sys.stderr)
        sys.exit(2)
    except json.JSONDecodeError as e:
        print(f"Error: invalid JSON in {args.input_file}: {e}", file=sys.stderr)
        sys.exit(2)
    try:
        results = build_result(data, args.model, args.half_life, not args.no_ai_reclassify)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(2)

    print(json.dumps(results, indent=2) if args.output_format == "json" else format_text(results))
    sys.exit(1 if results["findings"] else 0)


if __name__ == "__main__":
    main()
