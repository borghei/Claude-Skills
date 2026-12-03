#!/usr/bin/env python3
"""
Sprint Velocity Analyzer

Analyzes sprint velocity data to calculate rolling averages, detect trends, forecast
capacity, and identify anomalies. Supports multiple statistical measures and 
probabilistic forecasting for scrum teams.

Usage:
    python velocity_analyzer.py sprint_data.json
    python velocity_analyzer.py sprint_data.json --format json

Exit codes: 0 no findings, 1 findings to act on, 2 unusable input.
"""

import argparse
import json
import math
import os
import random
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sprint_io import InputError, clean_sprints, finding, load_object, number, render_findings, verdict  # noqa: E402
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple, Union


# ---------------------------------------------------------------------------
# Constants and Configuration
# ---------------------------------------------------------------------------

VELOCITY_THRESHOLDS: Dict[str, Dict[str, float]] = {
    "trend_detection": {
        "strong_improvement": 0.15,    # 15% improvement
        "improvement": 0.08,           # 8% improvement
        "stable": 0.05,                # ±5% stable range
        "decline": -0.08,              # 8% decline
        "strong_decline": -0.15,       # 15% decline
    },
    "volatility": {
        "low": 0.15,                   # CV below 15%
        "moderate": 0.25,              # CV 15-25%
        "high": 0.40,                  # CV 25-40%
        "very_high": 0.40,             # CV above 40%
    },
    "anomaly_detection": {
        "outlier_threshold": 2.0,      # Standard deviations from mean
        "extreme_outlier": 3.0,        # Extreme outlier threshold
    }
}

FORECASTING_CONFIG: Dict[str, Any] = {
    "confidence_levels": [0.50, 0.70, 0.85, 0.95],  # chance of delivering AT LEAST the total
    "monte_carlo_iterations": 10000,
    "min_sprints_for_forecast": 3,
    "max_sprints_lookback": 8,
}


# ---------------------------------------------------------------------------
# Data Structures and Types
# ---------------------------------------------------------------------------

class SprintData:
    """Represents a single sprint's velocity and metadata."""
    
    def __init__(self, data: Dict[str, Any]):
        self.sprint_number: int = data.get("sprint_number", 0)
        self.sprint_name: str = data.get("sprint_name", "")
        self.start_date: str = data.get("start_date", "")
        self.end_date: str = data.get("end_date", "")
        self.planned_points: int = data.get("planned_points", 0)
        self.completed_points: int = data.get("completed_points", 0)
        self.added_points: int = data.get("added_points", 0)
        self.removed_points: int = data.get("removed_points", 0)
        self.carry_over_points: int = data.get("carry_over_points", 0)
        self.team_capacity: float = data.get("team_capacity", 0.0)
        self.working_days: int = data.get("working_days", 10)
        
        # Calculate derived metrics
        self.velocity: int = self.completed_points
        self.commitment_ratio: float = (
            self.completed_points / max(self.planned_points, 1)
        )
        # Scope change needs both fields; absent data stays None instead of counting as 0.
        if number(data.get("added_points")) is not None and number(data.get("removed_points")) is not None:
            self.scope_change_ratio = (self.added_points + self.removed_points) / max(self.planned_points, 1)
        else:
            self.scope_change_ratio = None


class VelocityAnalysis:
    """Complete velocity analysis results."""
    
    def __init__(self):
        self.summary: Dict[str, Any] = {}
        self.trend_analysis: Dict[str, Any] = {}
        self.forecasting: Dict[str, Any] = {}
        self.anomalies: List[Dict[str, Any]] = []
        self.findings: List[Dict[str, str]] = []
        self.data_read: Dict[str, Any] = {}
        self.next_commitment: Dict[str, Any] = {}


# ---------------------------------------------------------------------------
# Core Analysis Functions
# ---------------------------------------------------------------------------

def calculate_rolling_averages(sprints: List[SprintData], 
                             window_sizes: List[int] = [3, 5, 8]) -> Dict[int, List[float]]:
    """Calculate rolling averages for different window sizes."""
    velocities = [sprint.velocity for sprint in sprints]
    rolling_averages = {}
    
    for window_size in window_sizes:
        averages = []
        for i in range(len(velocities)):
            start_idx = max(0, i - window_size + 1)
            window = velocities[start_idx:i + 1]
            if len(window) >= min(3, window_size):  # Minimum data points
                averages.append(sum(window) / len(window))
            else:
                averages.append(None)
        rolling_averages[window_size] = averages
    
    return rolling_averages


def detect_trend(sprints: List[SprintData], lookback_sprints: int = 6) -> Dict[str, Any]:
    """Detect velocity trends using linear regression and statistical analysis."""
    if len(sprints) < 3:
        return {"trend": "insufficient_data", "confidence": 0.0}
    
    # Use recent sprints for trend analysis
    recent_sprints = sprints[-lookback_sprints:] if len(sprints) > lookback_sprints else sprints
    velocities = [sprint.velocity for sprint in recent_sprints]
    
    # Calculate linear trend
    n = len(velocities)
    x_values = list(range(n))
    x_mean = sum(x_values) / n
    y_mean = sum(velocities) / n
    
    # Linear regression slope
    numerator = sum((x - x_mean) * (y - y_mean) for x, y in zip(x_values, velocities))
    denominator = sum((x - x_mean) ** 2 for x in x_values)
    
    if denominator == 0:
        slope = 0
    else:
        slope = numerator / denominator
    
    # Calculate correlation coefficient for trend strength
    if n > 2:
        try:
            correlation = statistics.correlation(x_values, velocities)
        except statistics.StatisticsError:
            correlation = 0.0
    else:
        correlation = 0.0
    
    # Determine trend direction and strength
    avg_velocity = statistics.mean(velocities)
    relative_slope = slope / max(avg_velocity, 1)  # Normalize by average velocity
    
    thresholds = VELOCITY_THRESHOLDS["trend_detection"]
    
    if relative_slope > thresholds["strong_improvement"]:
        trend = "strong_improvement"
    elif relative_slope > thresholds["improvement"]:
        trend = "improvement"
    elif relative_slope > -thresholds["stable"]:
        trend = "stable"
    elif relative_slope > thresholds["decline"]:
        trend = "decline"
    else:
        trend = "strong_decline"
    
    return {
        "trend": trend,
        "slope": slope,
        "relative_slope": relative_slope,
        "correlation": abs(correlation),
        "confidence": abs(correlation),
        "recent_sprints_analyzed": len(recent_sprints),
        "average_velocity": avg_velocity,
    }


def calculate_volatility(sprints: List[SprintData]) -> Dict[str, Any]:
    """Calculate velocity volatility and stability metrics."""
    if len(sprints) < 2:
        return {"volatility": "insufficient_data"}
    
    velocities = [sprint.velocity for sprint in sprints]
    mean_velocity = statistics.mean(velocities)
    
    if mean_velocity == 0:
        return {"volatility": "no_velocity"}
    
    # Coefficient of Variation (CV)
    std_dev = statistics.stdev(velocities) if len(velocities) > 1 else 0
    cv = std_dev / mean_velocity
    
    # Classify volatility
    thresholds = VELOCITY_THRESHOLDS["volatility"]
    
    if cv <= thresholds["low"]:
        volatility_level = "low"
    elif cv <= thresholds["moderate"]:
        volatility_level = "moderate"
    elif cv <= thresholds["high"]:
        volatility_level = "high"
    else:
        volatility_level = "very_high"
    
    # Calculate additional stability metrics
    velocity_range = max(velocities) - min(velocities)
    range_ratio = velocity_range / mean_velocity if mean_velocity > 0 else 0
    
    return {
        "volatility": volatility_level,
        "coefficient_of_variation": cv,
        "standard_deviation": std_dev,
        "mean_velocity": mean_velocity,
        "velocity_range": velocity_range,
        "range_ratio": range_ratio,
        "min_velocity": min(velocities),
        "max_velocity": max(velocities),
    }


def detect_anomalies(sprints: List[SprintData]) -> List[Dict[str, Any]]:
    """Detect velocity anomalies using statistical methods."""
    if len(sprints) < 3:
        return []
    
    velocities = [sprint.velocity for sprint in sprints]
    mean_velocity = statistics.mean(velocities)
    std_dev = statistics.stdev(velocities) if len(velocities) > 1 else 0
    
    anomalies = []
    threshold = VELOCITY_THRESHOLDS["anomaly_detection"]["outlier_threshold"]
    extreme_threshold = VELOCITY_THRESHOLDS["anomaly_detection"]["extreme_outlier"]
    
    for i, sprint in enumerate(sprints):
        if std_dev == 0:
            continue
            
        z_score = abs(sprint.velocity - mean_velocity) / std_dev
        
        if z_score >= extreme_threshold:
            anomaly_type = "extreme_outlier"
        elif z_score >= threshold:
            anomaly_type = "outlier"
        else:
            continue
        
        anomalies.append({
            "sprint_number": sprint.sprint_number,
            "sprint_name": sprint.sprint_name,
            "velocity": sprint.velocity,
            "expected_range": (mean_velocity - 2 * std_dev, mean_velocity + 2 * std_dev),
            "z_score": z_score,
            "anomaly_type": anomaly_type,
            "deviation_percentage": ((sprint.velocity - mean_velocity) / mean_velocity) * 100,
        })
    
    return anomalies


def monte_carlo_forecast(sprints: List[SprintData], sprints_ahead: int = 6, seed: int = 42) -> Dict[str, Any]:
    """Monte Carlo forecast of total points over the next sprints (normal model on recent velocities).

    A key such as "85%" is the total the team reaches or beats in 85% of simulated runs, so
    higher confidence gives a LOWER total. The RNG is seeded, so the same input gives the same output.
    """
    if len(sprints) < FORECASTING_CONFIG["min_sprints_for_forecast"]:
        return {"error": "insufficient_historical_data",
                "detail": f"{len(sprints)} sprint(s) read, need at least {FORECASTING_CONFIG['min_sprints_for_forecast']}"}

    lookback = min(len(sprints), FORECASTING_CONFIG["max_sprints_lookback"])
    velocities = [sprint.velocity for sprint in sprints[-lookback:]]
    mean_velocity = statistics.mean(velocities)
    std_dev = statistics.stdev(velocities) if len(velocities) > 1 else 0

    rng = random.Random(seed)
    iterations = FORECASTING_CONFIG["monte_carlo_iterations"]
    simulated_totals = []
    for _ in range(iterations):
        total_points = 0.0
        for _ in range(sprints_ahead):
            total_points += max(0.0, rng.gauss(mean_velocity, std_dev)) if std_dev > 0 else mean_velocity
        simulated_totals.append(total_points)
    simulated_totals.sort()

    forecasts = {}
    for confidence in FORECASTING_CONFIG["confidence_levels"]:
        index = min(max(int((1 - confidence) * iterations), 0), iterations - 1)
        forecasts[f"{int(round(confidence * 100))}%"] = simulated_totals[index]

    return {
        "sprints_ahead": sprints_ahead,
        "historical_sprints_used": lookback,
        "mean_velocity": mean_velocity,
        "velocity_std_dev": std_dev,
        "seed": seed,
        "model": "normal distribution on the last %d velocities (heuristic)" % lookback,
        "forecasted_totals": forecasts,
        "average_per_sprint": mean_velocity,
        "expected_total": mean_velocity * sprints_ahead,
    }


def build_findings(analysis: VelocityAnalysis, sprints: List[SprintData]) -> List[Dict[str, str]]:
    """Findings that quote the input, name the rule and threshold, and give a concrete fix."""
    findings: List[Dict[str, str]] = []
    velocities = [s.velocity for s in sprints]
    series = ", ".join(f"S{s.sprint_number}={s.velocity:g}" for s in sprints)
    nxt = analysis.next_commitment
    commit_fix = (f"Plan the next sprint at {nxt['points']:g} points or fewer "
                  f"(85% chance to deliver at least that, from this history)." if nxt else
                  "Collect at least 3 completed sprints before committing to a forecast.")

    if len(sprints) < FORECASTING_CONFIG["min_sprints_for_forecast"]:
        findings.append(finding(
            "history-too-short", f"{len(sprints)} sprint(s) read: {series}",
            "at least 3 sprints to forecast (6+ recommended; heuristic)",
            "Add the last 3-6 completed sprints (sprint_number, planned_points, completed_points) and rerun."))
        return findings

    trend = analysis.trend_analysis
    if trend.get("trend") in ("decline", "strong_decline"):
        findings.append(finding(
            "velocity-declining", f"{series}; slope {trend['slope']:+.1f} points per sprint "
            f"({trend['relative_slope']:+.0%} of average)",
            "relative slope below -5% per sprint (heuristic)",
            "Open the next retro with the sprints that dropped and list what changed (team size, scope, blockers); "
            + commit_fix))

    vol = analysis.summary.get("volatility", {})
    if vol.get("volatility") in ("high", "very_high"):
        findings.append(finding(
            "velocity-volatile", f"{series}; CV {vol['coefficient_of_variation']:.0%} "
            f"(sd {vol['standard_deviation']:.1f} on mean {vol['mean_velocity']:.1f})",
            "CV above 25% is high, above 40% very high (heuristic)",
            "Re-estimate the backlog against two reference stories and cap carry-over; "
            f"until CV is under 25% use the conservative figure: {commit_fix}"))

    for a in analysis.anomalies:
        findings.append(finding(
            "velocity-outlier", f"Sprint {a['sprint_number']} velocity {a['velocity']:g} "
            f"({a['deviation_percentage']:+.0f}% vs mean, z={a['z_score']:.1f})",
            "z-score of 2.0 or more (heuristic)",
            f"Ask what was different in sprint {a['sprint_number']} (holiday, outage, scope swap) and exclude it from "
            "the forecast if it will not repeat."))

    comm = analysis.summary["commitment_analysis"]
    avg = comm["average_commitment_ratio"]
    if avg < 0.8:
        findings.append(finding(
            "over-planning", f"average delivered/planned = {avg:.0%} (planned vs completed per sprint: "
            + ", ".join(f"S{s.sprint_number} {s.planned_points}->{s.completed_points}" for s in sprints) + ")",
            "below 80% delivered (heuristic)", commit_fix))
    elif avg > 1.2:
        findings.append(finding(
            "under-planning", f"average delivered/planned = {avg:.0%}",
            "above 120% delivered (heuristic)",
            f"Planned points are being beaten by a wide margin; raise the commitment toward the mean of {statistics.mean(velocities):.0f} points."))
    return findings


# ---------------------------------------------------------------------------
# Main Analysis Function
# ---------------------------------------------------------------------------

def analyze_velocity(data: Dict[str, Any], sprints_ahead: int = 6, seed: int = 42) -> VelocityAnalysis:
    """Perform velocity analysis on validated input. Raises InputError for unusable input."""
    analysis = VelocityAnalysis()
    records, notes = clean_sprints(data)
    sprints = [SprintData(record) for record in records]
    sprints.sort(key=lambda s: s.sprint_number)
    analysis.data_read = {"sprints_in_file": len(data["sprints"]), "sprints_used": len(sprints),
                          "skipped": notes}

    velocities = [sprint.velocity for sprint in sprints]
    commitment_ratios = [sprint.commitment_ratio for sprint in sprints]
    scope_change_ratios = [s.scope_change_ratio for s in sprints if s.scope_change_ratio is not None]

    analysis.summary = {
        "total_sprints": len(sprints),
        "velocity_stats": {
            "mean": statistics.mean(velocities),
            "median": statistics.median(velocities),
            "min": min(velocities),
            "max": max(velocities),
            "total_points": sum(velocities),
        },
        "commitment_analysis": {
            "average_commitment_ratio": statistics.mean(commitment_ratios),
            "commitment_consistency": statistics.stdev(commitment_ratios) if len(commitment_ratios) > 1 else 0,
            "sprints_under_committed": sum(1 for r in commitment_ratios if r < 1.0),
            "sprints_over_committed": sum(1 for r in commitment_ratios if r > 1.0),
        },
        "scope_change_analysis": {
            "sprints_with_scope_data": len(scope_change_ratios),
            "average_scope_change": statistics.mean(scope_change_ratios) if scope_change_ratios else None,
            "scope_change_volatility": statistics.stdev(scope_change_ratios) if len(scope_change_ratios) > 1 else None,
        },
        "rolling_averages": calculate_rolling_averages(sprints),
        "volatility": calculate_volatility(sprints),
    }
    analysis.trend_analysis = detect_trend(sprints)
    analysis.forecasting = monte_carlo_forecast(sprints, sprints_ahead=sprints_ahead, seed=seed)
    analysis.anomalies = detect_anomalies(sprints)
    one = monte_carlo_forecast(sprints, sprints_ahead=1, seed=seed)
    if "error" not in one:
        analysis.next_commitment = {"points": float(int(one["forecasted_totals"]["85%"])),
                                    "confidence": "85% chance to deliver at least this many points",
                                    "basis": one["model"]}
    analysis.findings = build_findings(analysis, sprints)
    return analysis


# ---------------------------------------------------------------------------
# Output Formatting
# ---------------------------------------------------------------------------

def format_text_output(analysis: VelocityAnalysis) -> str:
    lines = ["=" * 60, "SPRINT VELOCITY ANALYSIS REPORT", "=" * 60, ""]
    dr = analysis.data_read
    lines.append(f"Read {dr['sprints_used']} of {dr['sprints_in_file']} sprints.")
    for note in dr["skipped"]:
        lines.append(f"  {note}")
    lines.append("")

    summary = analysis.summary
    stats = summary["velocity_stats"]
    lines += ["VELOCITY SUMMARY", "-" * 30,
              f"Average Velocity: {stats['mean']:.1f} points",
              f"Median Velocity: {stats['median']:.1f} points",
              f"Velocity Range: {stats['min']:g} - {stats['max']:g} points",
              f"Total Points Completed: {stats['total_points']:g}", ""]

    vol = summary.get("volatility", {})
    lines += ["VELOCITY STABILITY", "-" * 30]
    if "coefficient_of_variation" in vol:
        lines += [f"Volatility Level: {vol['volatility'].replace('_', ' ').title()}",
                  f"Coefficient of Variation: {vol['coefficient_of_variation']:.2%}",
                  f"Standard Deviation: {vol['standard_deviation']:.1f} points"]
    else:
        lines.append(f"Not available: {vol.get('volatility', 'unknown').replace('_', ' ')}")
    lines.append("")

    trend = analysis.trend_analysis
    lines += ["TREND ANALYSIS", "-" * 30]
    if "slope" in trend:
        lines += [f"Trend Direction: {trend['trend'].replace('_', ' ').title()}",
                  f"Linear fit r: {trend['confidence']:.2f}",
                  f"Velocity Change Rate: {trend['relative_slope']:+.1%} of average per sprint"]
    else:
        lines.append("Not available: fewer than 3 sprints")
    lines.append("")

    fc = analysis.forecasting
    lines += [f"FORECAST (next {fc.get('sprints_ahead', 6)} sprints, seed {fc.get('seed', 42)})", "-" * 30]
    if "error" not in fc:
        lines.append(f"Expected total: {fc['expected_total']:.0f} points ({fc['average_per_sprint']:.1f} per sprint)")
        lines.append("Total you reach or beat in this share of simulated runs:")
        for confidence, total in fc["forecasted_totals"].items():
            lines.append(f"  {confidence}: {total:.0f} points")
        lines.append(f"Model: {fc['model']}")
    else:
        lines.append(f"Forecast unavailable: {fc['detail']}")
    nxt = analysis.next_commitment
    if nxt:
        lines += ["", "PASTE-READY COMMITMENT",
                  f"- Next sprint commitment: {nxt['points']:g} points ({nxt['confidence']})."]
    lines.append("")

    lines += render_findings(analysis.findings)
    lines += ["", verdict(analysis.findings)]
    return "\n".join(lines)


def format_json_output(analysis: VelocityAnalysis) -> Dict[str, Any]:
    return {
        "verdict": verdict(analysis.findings),
        "data_read": analysis.data_read,
        "summary": analysis.summary,
        "trend_analysis": analysis.trend_analysis,
        "forecasting": analysis.forecasting,
        "next_commitment": analysis.next_commitment,
        "anomalies": analysis.anomalies,
        "findings": analysis.findings,
        "next_actions": [f["fix"] for f in analysis.findings[:3]],
    }


# ---------------------------------------------------------------------------
# CLI Interface
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(
        description="Analyze sprint velocity data with trend detection and forecasting. "
                    "Exit 0 no findings, 1 findings, 2 unusable input.")
    parser.add_argument("data_file", help="JSON file with a 'sprints' list (see assets/sample_sprint_data.json)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default: text)")
    parser.add_argument("--json", dest="format", action="store_const", const="json", help="Alias for --format json")
    parser.add_argument("--sprints-ahead", type=int, default=6, help="Sprints to forecast (default: 6)")
    parser.add_argument("--seed", type=int, default=42, help="Monte Carlo seed (default: 42, makes output repeatable)")
    args = parser.parse_args()
    if args.sprints_ahead < 1:
        print("Error: --sprints-ahead must be at least 1", file=sys.stderr)
        return 2
    try:
        data = load_object(args.data_file)
        analysis = analyze_velocity(data, args.sprints_ahead, args.seed)
    except InputError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps(format_json_output(analysis), indent=2, default=str))
    else:
        print(format_text_output(analysis))
    return 1 if analysis.findings else 0


if __name__ == "__main__":
    sys.exit(main())
