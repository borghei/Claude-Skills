#!/usr/bin/env python3
"""
Performance analysis: compares a campaign's metrics with platform reference values and lists
findings with a concrete fix each. Uses calculate_metrics.py for the numbers and data checks.

Command line:
    python3 scripts/analyze_performance.py assets/sample_campaign.json
    python3 scripts/analyze_performance.py campaign.json --value-per-engagement 0.80 --format json
    python3 scripts/analyze_performance.py campaign.json --benchmark-er 3.5 --benchmark-ctr 0.9

Reference values: BENCHMARKS below are the averages this skill has always shipped. Their source
and year were not recorded, so treat them as a heuristic and pass your own trailing averages with
--benchmark-er / --benchmark-ctr when you have them. The CPC ($1.00, --max-cpc), ROI (100%) and post-volume
(10 posts) thresholds are internal heuristics.

Exit codes: 0 no findings, 1 findings (below reference, cost thresholds, data problems), 2 unusable input.
"""

import json
import math
import os
import sys
from typing import Any, Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from calculate_metrics import (  # noqa: E402
    InputError, SocialMediaMetricsCalculator, base_parser, fmt_money, fmt_pct, load_campaign,
    missing_fields, ENGAGEMENT_FIELDS,
)

CPC_LIMIT = 1.00       # internal heuristic default; --max-cpc overrides
ROI_FLOOR = 100.0      # internal heuristic, percent
MIN_POSTS = 10         # internal heuristic


class PerformanceAnalyzer:
    """Analyze campaign performance and generate findings."""

    # Reference averages bundled with the skill (percent). Source and year not recorded: heuristic.
    BENCHMARKS = {
        'facebook': {'engagement_rate': 0.09, 'ctr': 0.90},
        'instagram': {'engagement_rate': 1.22, 'ctr': 0.22},
        'twitter': {'engagement_rate': 0.045, 'ctr': 1.64},
        'linkedin': {'engagement_rate': 0.54, 'ctr': 0.39},
        'tiktok': {'engagement_rate': 5.96, 'ctr': 1.00}
    }

    def __init__(self, campaign_metrics: Dict[str, Any], roi_metrics: Dict[str, Any],
                 benchmark_er: Optional[float] = None, benchmark_ctr: Optional[float] = None,
                 posts: Optional[List[Dict[str, Any]]] = None, max_cpc: float = CPC_LIMIT):
        self.max_cpc = max_cpc
        self.campaign_metrics = campaign_metrics
        self.roi_metrics = roi_metrics
        self.platform = str(campaign_metrics.get('platform') or 'unknown').lower()
        self.posts = posts or []
        base = dict(self.BENCHMARKS.get(self.platform, {}))
        self.benchmark_source = {k: "bundled reference (unsourced heuristic)" for k in base}
        if benchmark_er is not None:
            base['engagement_rate'] = benchmark_er
            self.benchmark_source['engagement_rate'] = "your --benchmark-er"
        if benchmark_ctr is not None:
            base['ctr'] = benchmark_ctr
            self.benchmark_source['ctr'] = "your --benchmark-ctr"
        self.benchmarks = base

    @staticmethod
    def _status(actual: Optional[float], ref: Optional[float]) -> str:
        if actual is None:
            return 'not_measured'
        if ref is None:
            return 'no_benchmark_available'
        return 'excellent' if actual >= ref * 1.5 else 'good' if actual >= ref else 'below_average'

    def benchmark_performance(self) -> Dict[str, str]:
        """Compare engagement rate and CTR with the reference values."""
        if not self.benchmarks:
            return {'status': 'no_benchmark_available'}
        er = self.campaign_metrics.get('avg_engagement_rate')
        ctr = self.campaign_metrics.get('ctr')
        ref_er, ref_ctr = self.benchmarks.get('engagement_rate'), self.benchmarks.get('ctr')
        return {
            'engagement_status': self._status(er, ref_er),
            'engagement_benchmark': f"{ref_er}%" if ref_er is not None else "n/a",
            'engagement_actual': fmt_pct(er),
            'ctr_status': self._status(ctr, ref_ctr),
            'ctr_benchmark': f"{ref_ctr}%" if ref_ctr is not None else "n/a",
            'ctr_actual': fmt_pct(ctr),
        }

    def _best_post(self, key: str) -> Optional[Dict[str, Any]]:
        scored = [p for p in self.posts if p.get(key) is not None]
        return max(scored, key=lambda p: p[key]) if scored else None

    def generate_findings(self) -> List[Dict[str, Any]]:
        """Findings grounded in the campaign numbers, each with a concrete fix."""
        cm, roi, out = self.campaign_metrics, self.roi_metrics, []
        if not self.BENCHMARKS.get(self.platform) and not self.benchmarks:
            out.append({
                "rule": "unknown-platform", "value": f"platform={cm.get('platform')!r}", "impact": 1,
                "message": f"No reference values for platform {cm.get('platform')!r}, so ER and CTR were not compared.",
                "fix": "Set platform to one of: " + ", ".join(self.BENCHMARKS) +
                       ", or pass --benchmark-er and --benchmark-ctr with your own averages."})
        er, ref_er = cm.get('avg_engagement_rate'), self.benchmarks.get('engagement_rate')
        reach_base = sum(p.get('reach') or 0 for p in self.posts if p.get('reach'))
        if er is not None and ref_er is not None and er < ref_er:
            eng = sum(sum(p.get(f) or 0 for f in ENGAGEMENT_FIELDS) for p in self.posts if p.get('reach'))
            need = math.ceil(ref_er / 100 * reach_base) - eng
            best = self._best_post('engagement_rate')
            hint = (f" Your best post, {best['post_id']} ({best.get('content_type', 'type not given')}), "
                    f"reached {fmt_pct(best['engagement_rate'])}; make the next posts in that format.") if best else ""
            out.append({
                "rule": "engagement-below-reference", "value": fmt_pct(er), "threshold": f"{ref_er}%",
                "impact": 3,
                "message": f"Engagement rate {fmt_pct(er)} is below the {self.platform} reference {ref_er}% "
                           f"({self.benchmark_source.get('engagement_rate')}).",
                "fix": f"{need} more engagements on the same {reach_base:,} reach would reach {ref_er}%.{hint}"})
        ctr, ref_ctr = cm.get('ctr'), self.benchmarks.get('ctr')
        if ctr is not None and ref_ctr is not None and ctr < ref_ctr:
            imp = sum(p['impressions'] for p in self.posts if p.get('impressions') and p.get('clicks') is not None)
            clicks = sum(p['clicks'] for p in self.posts if p.get('impressions') and p.get('clicks') is not None)
            need = math.ceil(ref_ctr / 100 * imp) - clicks
            best = self._best_post('ctr')
            hint = f" Reuse the link placement and CTA of {best['post_id']} ({fmt_pct(best['ctr'])} CTR)." if best else ""
            out.append({
                "rule": "ctr-below-reference", "value": fmt_pct(ctr), "threshold": f"{ref_ctr}%", "impact": 2,
                "message": f"CTR {fmt_pct(ctr)} is below the {self.platform} reference {ref_ctr}% "
                           f"({self.benchmark_source.get('ctr')}).",
                "fix": f"{need} more clicks on the same {imp:,} impressions would reach {ref_ctr}%.{hint}"})
        cpc, spend = roi.get('cost_per_click'), roi.get('total_spend')
        lim = self.max_cpc
        if cpc is not None and cpc > lim:
            clicks = cm.get('total_clicks') or 0
            src = "internal heuristic" if lim == CPC_LIMIT else "your --max-cpc"
            out.append({
                "rule": "cpc-above-limit", "value": fmt_money(cpc), "threshold": fmt_money(lim), "impact": 2,
                "message": f"Cost per click {fmt_money(cpc)} ({fmt_money(spend)} / {clicks} clicks) is above "
                           f"{fmt_money(lim)} ({src}).",
                "fix": f"At {fmt_money(spend)} you need {math.ceil(spend / lim)} clicks for a {fmt_money(lim)} CPC, "
                       f"or cut spend to {fmt_money(clicks * lim)} at the current {clicks} clicks."})
        r, vpe = roi.get('roi_percentage'), roi.get('value_per_engagement')
        if r is not None and vpe and r < ROI_FLOOR:
            eng = cm.get('total_engagements') or 0
            target = 1 + ROI_FLOOR / 100  # value must be 2x spend for 100% ROI
            out.append({
                "rule": "roi-below-floor", "value": f"{r:.1f}%", "threshold": f"{ROI_FLOOR:.0f}%", "impact": 3,
                "message": f"ROI {r:.1f}% at {fmt_money(vpe)} per engagement is below {ROI_FLOOR:.0f}% (internal heuristic).",
                "fix": f"A {ROI_FLOOR:.0f}% ROI on {fmt_money(spend)} needs {math.ceil(target * spend / vpe)} engagements "
                       f"(you have {eng}), or spend of at most {fmt_money(eng * vpe / target)} at the current {eng}."})
        n = cm.get('total_posts', 0)
        if n < MIN_POSTS:
            out.append({
                "rule": "low-post-volume", "value": f"{n} posts", "threshold": f"{MIN_POSTS} posts", "impact": 1,
                "message": f"Only {n} posts: averages this small move a lot with one post (internal heuristic: {MIN_POSTS}+).",
                "fix": f"Export {MIN_POSTS - n} more posts from the same period before changing budget on these numbers."})
        return out

    def generate_recommendations(self) -> List[str]:
        """One concrete fix per finding (kept for library callers)."""
        return [f["fix"] for f in self.generate_findings()]

    def generate_insights(self) -> Dict[str, Any]:
        """Benchmark comparison, findings, strengths and weaknesses."""
        bench = self.benchmark_performance()
        es, cs = bench.get('engagement_status', 'unknown'), bench.get('ctr_status', 'unknown')
        if es == 'excellent' and cs == 'excellent':
            health = 'excellent'
        elif es in ('good', 'excellent') and cs in ('good', 'excellent'):
            health = 'good'
        elif 'below_average' in (es, cs):
            health = 'needs_improvement'
        else:
            health = 'not_assessed'
        return {
            'overall_health': health,
            'benchmark_comparison': bench,
            'recommendations': self.generate_recommendations(),
            'key_strengths': self._identify_strengths(),
            'areas_for_improvement': self._identify_weaknesses(),
        }

    def _identify_strengths(self) -> List[str]:
        s, cm, roi = [], self.campaign_metrics, self.roi_metrics
        er, ctr, r = cm.get('avg_engagement_rate'), cm.get('ctr'), roi.get('roi_percentage')
        ref_er, ref_ctr = self.benchmarks.get('engagement_rate'), self.benchmarks.get('ctr')
        if er is not None and ref_er is not None and er >= ref_er * 1.5:
            s.append(f"Engagement rate {fmt_pct(er)} is at least 1.5x the {ref_er}% reference")
        if ctr is not None and ref_ctr is not None and ctr >= ref_ctr * 1.5:
            s.append(f"CTR {fmt_pct(ctr)} is at least 1.5x the {ref_ctr}% reference")
        if r is not None and r > 200:
            s.append(f"ROI {r:.1f}% at your value per engagement")
        return s

    def _identify_weaknesses(self) -> List[str]:
        return [f["message"] for f in self.generate_findings()]


def main() -> int:
    ap = base_parser("Compare a social campaign with platform reference values and list findings with fixes.")
    ap.add_argument("--benchmark-er", type=float, help="your reference engagement rate in percent (overrides the bundled value)")
    ap.add_argument("--benchmark-ctr", type=float, help="your reference CTR in percent (overrides the bundled value)")
    ap.add_argument("--max-cpc", type=float, default=CPC_LIMIT,
                    help=f"flag cost per click above this (default {CPC_LIMIT:.2f}, an internal heuristic)")
    ap.epilog = "Exit codes: 0 no findings, 1 findings, 2 unusable input."
    args = ap.parse_args()
    for name in ("value_per_engagement", "benchmark_er", "benchmark_ctr", "max_cpc"):
        v = getattr(args, name)
        if v is not None and v < 0:
            print(f"BLOCKED: --{name.replace('_', '-')} must be non-negative", file=sys.stderr)
            return 2
    try:
        campaign, problems = load_campaign(args.input)
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2

    calc = SocialMediaMetricsCalculator(campaign, args.value_per_engagement)
    cm, roi = calc.calculate_campaign_metrics(), calc.calculate_roi_metrics()
    posts = calc.identify_top_posts(limit=len(calc.posts))
    analyzer = PerformanceAnalyzer(cm, roi, args.benchmark_er, args.benchmark_ctr, posts, args.max_cpc)
    insights = analyzer.generate_insights()
    found = analyzer.generate_findings()
    findings = [dict(p, impact=4) for p in problems] + found  # data problems first: they distort the rest
    ranked = sorted(findings, key=lambda f: -f.get("impact", 0))
    n = len(findings)
    report = {
        "verdict": "PASS" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}",
        "parsed": {"file": args.input, "platform": calc.platform, "posts": len(calc.posts),
                   "missing_fields": missing_fields(calc.posts)},
        "campaign_metrics": cm,
        "roi_metrics": roi,
        "top_posts": [{k: p.get(k) for k in ("post_id", "content_type", "engagement_rate", "ctr", "reach")}
                      for p in posts[:5]],
        "insights": insights,
        "findings": [{k: v for k, v in f.items() if k != "impact"} for f in findings],
        "next_actions": [f["fix"] for f in ranked[:3]],
    }
    if args.format == "json":
        print(json.dumps(report, indent=2))
        return 1 if n else 0

    p, b = report["parsed"], insights["benchmark_comparison"]
    print(f"SOCIAL CAMPAIGN ANALYSIS: {p['platform']}")
    miss = ", ".join(f"{k} missing on {v}" for k, v in p["missing_fields"].items()) or "none"
    print(f"Read: {p['file']}: {p['posts']} posts; missing fields: {miss}")
    print()
    print("| Metric | Yours | Reference | Status |")
    print("|---|---:|---:|---|")
    print(f"| Engagement rate | {b.get('engagement_actual', fmt_pct(cm['avg_engagement_rate']))} | "
          f"{b.get('engagement_benchmark', 'n/a')} | {b.get('engagement_status', b.get('status'))} |")
    print(f"| CTR | {b.get('ctr_actual', fmt_pct(cm['ctr']))} | {b.get('ctr_benchmark', 'n/a')} | "
          f"{b.get('ctr_status', b.get('status'))} |")
    print(f"| Cost per click | {fmt_money(roi['cost_per_click'])} | {fmt_money(args.max_cpc)} max | "
          f"{'heuristic' if args.max_cpc == CPC_LIMIT else 'your --max-cpc'} |")
    roi_txt = "not computed (pass --value-per-engagement)" if roi['roi_percentage'] is None else f"{roi['roi_percentage']:.1f}%"
    print(f"| ROI | {roi_txt} | {ROI_FLOOR:.0f}% min | heuristic |")
    print(f"\nReference source: {', '.join(f'{k}: {v}' for k, v in analyzer.benchmark_source.items()) or 'none'}")
    print("\nTop posts by engagement rate: " + ", ".join(
        f"{t['post_id']} {fmt_pct(t['engagement_rate'])}" for t in report["top_posts"][:3]))
    if insights["key_strengths"]:
        print("Strengths: " + "; ".join(insights["key_strengths"]))
    if findings:
        print("\nFindings")
        for i, f in enumerate(findings, 1):
            print(f"  {i}. [{f['rule']}] {f['message']}")
            print(f"     Fix: {f['fix']}")
        print("\nNext actions")
        for i, a in enumerate(report["next_actions"], 1):
            print(f"  {i}. {a}")
    print(f"\n{report['verdict']}")
    return 1 if n else 0


if __name__ == "__main__":
    sys.exit(main())
