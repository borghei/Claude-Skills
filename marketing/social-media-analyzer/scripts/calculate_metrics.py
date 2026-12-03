#!/usr/bin/env python3
"""
Social media metrics calculation: engagement rate, CTR and cost metrics per post and per campaign.

Command line:
    python3 scripts/calculate_metrics.py assets/sample_input.json
    python3 scripts/calculate_metrics.py campaign.json --value-per-engagement 2.50 --format json

Input JSON: {"platform": "instagram", "total_spend": 500,
             "value_per_engagement": 2.50,            # optional, enables ROI
             "posts": [{"post_id", "likes", "comments", "shares", "saves",
                        "reach", "impressions", "clicks", ...}]}

This command checks the data and computes the metrics. For benchmarks and recommendations run
analyze_performance.py, which uses this module.

Exit codes: 0 metrics computed from clean data, 1 data problems found (missing reach, impossible
rates, reach above impressions, unreadable counts), 2 unusable input.
"""

import argparse
import json
import sys
from typing import Any, Dict, List, Optional, Tuple

ENGAGEMENT_FIELDS = ("likes", "comments", "shares", "saves")
COUNT_FIELDS = ENGAGEMENT_FIELDS + ("reach", "impressions", "clicks")


class InputError(Exception):
    """Unusable input: exit 2."""


class SocialMediaMetricsCalculator:
    """Calculate social media performance metrics."""

    def __init__(self, campaign_data: Dict[str, Any], value_per_engagement: Optional[float] = None):
        """
        Args:
            campaign_data: dict with platform, posts and (optional) total_spend and value_per_engagement
            value_per_engagement: what one engagement is worth to you; overrides the input field.
                                  Without it, ROI is not computed (reported as None).
        """
        self.platform = campaign_data.get('platform', 'unknown')
        self.posts = campaign_data.get('posts', [])
        self.total_spend = campaign_data.get('total_spend')
        self.value_per_engagement = (value_per_engagement if value_per_engagement is not None
                                     else campaign_data.get('value_per_engagement'))
        self.metrics = {}

    def safe_divide(self, numerator: float, denominator: float, default: Optional[float] = None) -> Optional[float]:
        """Divide; return default (None: undefined) when the denominator is zero or missing."""
        if not denominator:
            return default
        return numerator / denominator

    def calculate_engagement_rate(self, post: Dict[str, Any]) -> Optional[float]:
        """(likes + comments + shares + saves) / reach * 100, or None when reach is missing or 0."""
        engagements = sum(post.get(f) or 0 for f in ENGAGEMENT_FIELDS)
        rate = self.safe_divide(engagements, post.get('reach') or 0)
        return None if rate is None else round(rate * 100, 2)

    def calculate_ctr(self, clicks: int, impressions: int) -> Optional[float]:
        """clicks / impressions * 100, or None when impressions is 0."""
        ctr = self.safe_divide(clicks, impressions)
        return None if ctr is None else round(ctr * 100, 2)

    def calculate_campaign_metrics(self) -> Dict[str, Any]:
        """Overall campaign metrics. Engagements include saves, matching the per-post formula."""
        with_reach = [p for p in self.posts if p.get('reach')]
        with_impr = [p for p in self.posts if p.get('impressions') and p.get('clicks') is not None]
        total_engagements = sum(sum(p.get(f) or 0 for f in ENGAGEMENT_FIELDS) for p in self.posts)
        eng_on_reach = sum(sum(p.get(f) or 0 for f in ENGAGEMENT_FIELDS) for p in with_reach)
        total_reach = sum(p.get('reach') or 0 for p in self.posts)
        total_impressions = sum(p.get('impressions') or 0 for p in self.posts)
        total_clicks = sum(p.get('clicks') or 0 for p in self.posts)
        er = self.safe_divide(eng_on_reach, sum(p['reach'] for p in with_reach))
        return {
            'platform': self.platform,
            'total_posts': len(self.posts),
            'total_engagements': total_engagements,
            'total_reach': total_reach,
            'total_impressions': total_impressions,
            'total_clicks': total_clicks,
            'avg_engagement_rate': None if er is None else round(er * 100, 2),
            'ctr': self.calculate_ctr(sum(p['clicks'] for p in with_impr), sum(p['impressions'] for p in with_impr)),
            'posts_in_engagement_rate': len(with_reach),
            'posts_in_ctr': len(with_impr),
        }

    def calculate_roi_metrics(self) -> Dict[str, Optional[float]]:
        """Cost per engagement, cost per click and (only when a value per engagement is given) ROI."""
        cm = self.calculate_campaign_metrics()
        spend = self.total_spend
        out: Dict[str, Optional[float]] = {'total_spend': None if spend is None else round(spend, 2),
                                           'cost_per_engagement': None, 'cost_per_click': None,
                                           'value_per_engagement': self.value_per_engagement,
                                           'estimated_value': None, 'roi_percentage': None}
        if spend is None:
            return out
        cpe = self.safe_divide(spend, cm['total_engagements'])
        cpc = self.safe_divide(spend, cm['total_clicks'])
        out['cost_per_engagement'] = None if cpe is None else round(cpe, 2)
        out['cost_per_click'] = None if cpc is None else round(cpc, 2)
        if self.value_per_engagement is not None and spend > 0:
            value = cm['total_engagements'] * self.value_per_engagement
            out['estimated_value'] = round(value, 2)
            out['roi_percentage'] = round((value - spend) / spend * 100, 2)
        return out

    def identify_top_posts(self, metric: str = 'engagement_rate', limit: int = 5) -> List[Dict[str, Any]]:
        """Top posts by a metric (engagement_rate, likes, shares, clicks ...). Posts without the metric sort last."""
        rows = []
        for post in self.posts:
            row = post.copy()
            row['engagement_rate'] = self.calculate_engagement_rate(post)
            row['ctr'] = self.calculate_ctr(post.get('clicks') or 0, post.get('impressions') or 0)
            rows.append(row)
        rows.sort(key=lambda x: (x.get(metric) is None, -(x.get(metric) or 0)))
        return rows[:limit]

    def analyze_all(self) -> Dict[str, Any]:
        """Run the complete metrics calculation."""
        return {
            'campaign_metrics': self.calculate_campaign_metrics(),
            'roi_metrics': self.calculate_roi_metrics(),
            'top_posts': self.identify_top_posts(),
        }


# --------------------------------------------------------------------------- input + data checks

def load_campaign(path: str) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Read and clean a campaign file. Returns (campaign with clean posts, data problems).

    Raises InputError when the file cannot be used at all.
    """
    try:
        with open(path, encoding="utf-8-sig") as fh:
            text = fh.read()
    except FileNotFoundError:
        raise InputError(f"file not found: {path}")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {path}: {exc}")
    if not text.strip():
        raise InputError(f"{path} is empty")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(f"{path} is not valid JSON (line {exc.lineno}: {exc.msg})")
    if not isinstance(data, dict) or not isinstance(data.get("posts"), list):
        raise InputError(f"{path} needs a JSON object with a 'posts' list")
    if not data["posts"]:
        raise InputError(f"{path} has an empty 'posts' list")

    problems: List[Dict[str, Any]] = []
    posts = []
    for i, raw in enumerate(data["posts"], 1):
        if not isinstance(raw, dict):
            problems.append({"rule": "unreadable-post", "post": f"#{i}", "value": json.dumps(raw)[:60],
                             "message": f"post #{i} is not an object; skipped.",
                             "fix": f"Replace post #{i} with an object such as {{\"post_id\": \"p{i}\", \"likes\": 0, \"reach\": 0}}."})
            continue
        pid = str(raw.get("post_id") or f"#{i}")
        post = dict(raw, post_id=pid)
        for f in COUNT_FIELDS:
            v = raw.get(f)
            if v is None:
                continue
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
                problems.append({"rule": "bad-count", "post": pid, "value": f"{f}={v!r}",
                                 "message": f"{pid}: {f} is {v!r}, not a non-negative number; treated as missing.",
                                 "fix": f"Set {pid} {f} to the count from your platform export (a whole number, e.g. 120)."})
                post[f] = None
        if not post.get("reach"):
            problems.append({"rule": "missing-reach", "post": pid, "value": f"reach={raw.get('reach')!r}",
                             "message": f"{pid}: reach is {raw.get('reach')!r}, so its engagement rate cannot be computed.",
                             "fix": f"Add {pid}'s unique reach (or video views on TikTok) from the export; it is left out of the campaign rate until then."})
        else:
            eng = sum(post.get(f) or 0 for f in ENGAGEMENT_FIELDS)
            if eng > post["reach"]:
                problems.append({"rule": "engagement-above-reach", "post": pid,
                                 "value": f"{eng} engagements / {post['reach']} reach",
                                 "message": f"{pid}: {eng} engagements on {post['reach']} reach is an engagement rate above 100%.",
                                 "fix": f"Check {pid}'s reach: it is probably a follower or impression count in the wrong column, or a typo."})
            if post.get("impressions") and post["reach"] > post["impressions"]:
                problems.append({"rule": "reach-above-impressions", "post": pid,
                                 "value": f"reach={post['reach']}, impressions={post['impressions']}",
                                 "message": f"{pid}: reach {post['reach']} is above impressions {post['impressions']}; unique reach cannot exceed total views.",
                                 "fix": f"Swap {pid}'s reach and impressions values if the columns were mixed up."})
        posts.append(post)
    if not posts:
        raise InputError(f"{path}: no readable posts")
    spend = data.get("total_spend")
    if spend is not None and (isinstance(spend, bool) or not isinstance(spend, (int, float)) or spend < 0):
        problems.append({"rule": "bad-spend", "post": "campaign", "value": f"total_spend={spend!r}",
                         "message": f"total_spend is {spend!r}, not a non-negative number; cost metrics skipped.",
                         "fix": "Set total_spend to the amount billed for these posts, e.g. 500."})
        spend = None
    vpe = data.get("value_per_engagement")
    if vpe is not None and (isinstance(vpe, bool) or not isinstance(vpe, (int, float)) or vpe < 0):
        problems.append({"rule": "bad-value", "post": "campaign", "value": f"value_per_engagement={vpe!r}",
                         "message": f"value_per_engagement is {vpe!r}, not a non-negative number; ROI skipped.",
                         "fix": "Set value_per_engagement to what one engagement is worth to you, e.g. 0.80."})
        vpe = None
    return {**data, "posts": posts, "total_spend": spend, "value_per_engagement": vpe}, problems


def fmt_pct(v: Optional[float]) -> str:
    return "n/a" if v is None else f"{v:.2f}%"


def fmt_money(v: Optional[float]) -> str:
    return "n/a" if v is None else f"${v:,.2f}"


def missing_fields(posts: List[Dict[str, Any]]) -> Dict[str, int]:
    return {f: n for f in COUNT_FIELDS if (n := sum(1 for p in posts if p.get(f) is None))}


def metrics_report(path: str, campaign: Dict[str, Any], problems: List[Dict[str, Any]],
                   value_per_engagement: Optional[float]) -> Dict[str, Any]:
    calc = SocialMediaMetricsCalculator(campaign, value_per_engagement)
    result = calc.analyze_all()
    result["top_posts"] = calc.identify_top_posts(limit=len(calc.posts))
    n = len(problems)
    return {
        "verdict": "PASS" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}",
        "parsed": {"file": path, "platform": calc.platform, "posts": len(calc.posts),
                   "missing_fields": missing_fields(calc.posts)},
        **result,
        "findings": problems,
        "next_actions": [p["fix"] for p in problems[:3]],
    }


def print_metrics(r: Dict[str, Any]) -> None:
    p, cm, roi = r["parsed"], r["campaign_metrics"], r["roi_metrics"]
    print(f"SOCIAL METRICS: {p['platform']}")
    miss = ", ".join(f"{k} missing on {v}" for k, v in p["missing_fields"].items()) or "none"
    print(f"Read: {p['file']}: {p['posts']} posts; missing fields: {miss}")
    print()
    print("| Post | Type | Engagements | Reach | ER | Clicks | Impressions | CTR |")
    print("|---|---|---:|---:|---:|---:|---:|---:|")
    for post in r["top_posts"]:
        eng = sum(post.get(f) or 0 for f in ENGAGEMENT_FIELDS)
        print(f"| {post['post_id']} | {post.get('content_type', '-')} | {eng} | {post.get('reach') or 'missing'} | "
              f"{fmt_pct(post['engagement_rate'])} | {post.get('clicks', 'missing')} | "
              f"{post.get('impressions') or 'missing'} | {fmt_pct(post['ctr'])} |")
    print()
    print(f"Campaign: {cm['total_engagements']} engagements, ER {fmt_pct(cm['avg_engagement_rate'])} "
          f"({cm['posts_in_engagement_rate']} of {cm['total_posts']} posts with reach), "
          f"CTR {fmt_pct(cm['ctr'])} ({cm['posts_in_ctr']} posts with impressions and clicks)")
    if roi["total_spend"] is None:
        print("Cost: not computed (no total_spend in the input)")
    else:
        line = (f"Cost: spend {fmt_money(roi['total_spend'])}, cost per engagement {fmt_money(roi['cost_per_engagement'])}, "
                f"cost per click {fmt_money(roi['cost_per_click'])}")
        if roi["roi_percentage"] is None:
            line += "; ROI not computed (no value per engagement given: pass --value-per-engagement)"
        else:
            line += (f"; ROI {roi['roi_percentage']:.1f}% at your value of "
                     f"{fmt_money(roi['value_per_engagement'])} per engagement")
        print(line)
    if r["findings"]:
        print("\nFindings")
        for i, f in enumerate(r["findings"], 1):
            print(f"  {i}. [{f['rule']}] {f['message']}")
            print(f"     Fix: {f['fix']}")
        print("\nNext actions")
        for i, a in enumerate(r["next_actions"], 1):
            print(f"  {i}. {a}")
    print(f"\n{r['verdict']}")


def base_parser(description: str) -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=description)
    ap.add_argument("input", help="campaign JSON file (platform, total_spend, posts[])")
    ap.add_argument("--value-per-engagement", type=float,
                    help="what one engagement is worth to you, in your currency; enables ROI (overrides the input field)")
    ap.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    return ap


def main() -> int:
    ap = base_parser("Engagement rate, CTR and cost metrics per post and per campaign, with data checks.")
    ap.epilog = "Exit codes: 0 clean data, 1 data problems found, 2 unusable input."
    args = ap.parse_args()
    if args.value_per_engagement is not None and args.value_per_engagement < 0:
        print("BLOCKED: --value-per-engagement must be non-negative", file=sys.stderr)
        return 2
    try:
        campaign, problems = load_campaign(args.input)
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    report = metrics_report(args.input, campaign, problems, args.value_per_engagement)
    if args.format == "json":
        print(json.dumps(report, indent=2))
    else:
        print_metrics(report)
    return 1 if report["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
