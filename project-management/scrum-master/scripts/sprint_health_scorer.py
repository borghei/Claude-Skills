#!/usr/bin/env python3
"""
Sprint Health Scorer

Scores sprint health across multiple dimensions including commitment reliability,
scope creep, blocker resolution time, ceremony attendance, and story completion
distribution. Produces composite health scores with actionable recommendations.

Usage:
    python sprint_health_scorer.py sprint_data.json
    python sprint_health_scorer.py sprint_data.json --format json
"""

import argparse
import json
import statistics
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sprint_io import InputError, clean_sprints, finding, load_object, number, render_findings, verdict  # noqa: E402
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# Scoring Configuration
# ---------------------------------------------------------------------------

HEALTH_DIMENSIONS = {
    "commitment_reliability": {
        "weight": 0.25,
        "excellent_threshold": 0.95,  # 95%+ commitment achievement
        "good_threshold": 0.85,       # 85%+ commitment achievement
        "poor_threshold": 0.70,       # Below 70% is poor
    },
    "scope_stability": {
        "weight": 0.20,
        "excellent_threshold": 0.05,  # ≤5% scope change
        "good_threshold": 0.15,       # ≤15% scope change
        "poor_threshold": 0.30,       # >30% scope change is poor
    },
    "blocker_resolution": {
        "weight": 0.15,
        "excellent_threshold": 1.0,   # ≤1 day average resolution
        "good_threshold": 3.0,        # ≤3 days average resolution
        "poor_threshold": 7.0,        # >7 days is poor
    },
    "ceremony_engagement": {
        "weight": 0.15,
        "excellent_threshold": 0.95,  # 95%+ attendance
        "good_threshold": 0.85,       # 85%+ attendance
        "poor_threshold": 0.70,       # Below 70% is poor
    },
    "story_completion_distribution": {
        "weight": 0.15,
        "excellent_threshold": 0.80,  # 80%+ stories fully completed
        "good_threshold": 0.65,       # 65%+ stories completed
        "poor_threshold": 0.50,       # Below 50% is poor
    },
    "velocity_predictability": {
        "weight": 0.10,
        "excellent_threshold": 0.10,  # ≤10% CV
        "good_threshold": 0.20,       # ≤20% CV
        "poor_threshold": 0.35,       # >35% CV is poor
    }
}

OVERALL_HEALTH_THRESHOLDS = {
    "excellent": 85,
    "good": 70,
    "fair": 55,
    "poor": 40,
}

STORY_STATUS_MAPPING = {
    "completed": ["done", "completed", "closed", "resolved"],
    "in_progress": ["in progress", "in_progress", "development", "testing"],
    "blocked": ["blocked", "impediment", "waiting"],
    "not_started": ["todo", "to do", "backlog", "new", "open"],
}


# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------

class Story:
    """Represents a user story within a sprint."""
    
    def __init__(self, data: Dict[str, Any]):
        self.id: str = data.get("id", "")
        self.title: str = data.get("title", "")
        self.points: int = data.get("points", 0)
        self.status: str = data.get("status", "").lower()
        self.assigned_to: str = data.get("assigned_to", "")
        self.created_date: str = data.get("created_date", "")
        self.completed_date: Optional[str] = data.get("completed_date")
        self.blocked_days: int = data.get("blocked_days", 0)
        self.priority: str = data.get("priority", "medium")
        
        # Normalize status
        self.normalized_status = self._normalize_status(self.status)
    
    def _normalize_status(self, status: str) -> str:
        """Normalize status to standard categories."""
        status_lower = status.lower().strip()
        
        for category, statuses in STORY_STATUS_MAPPING.items():
            if status_lower in statuses:
                return category
        
        return "unknown"
    
    @property
    def is_completed(self) -> bool:
        return self.normalized_status == "completed"
    
    @property
    def is_blocked(self) -> bool:
        return self.normalized_status == "blocked" or self.blocked_days > 0


class SprintHealthData:
    """Comprehensive sprint health data model."""
    
    def __init__(self, data: Dict[str, Any]):
        self.sprint_number: int = data.get("sprint_number", 0)
        self.sprint_name: str = data.get("sprint_name", "")
        self.start_date: str = data.get("start_date", "")
        self.end_date: str = data.get("end_date", "")
        self.team_size: int = data.get("team_size", 0)
        self.working_days: int = data.get("working_days", 10)
        
        self._raw = data
        # Commitment and delivery
        self.planned_points: int = data.get("planned_points", 0)
        self.completed_points: int = data.get("completed_points", 0)
        self.added_points: int = data.get("added_points", 0)
        self.removed_points: int = data.get("removed_points", 0)
        
        # Stories
        story_data = data.get("stories", [])
        self.stories: List[Story] = [Story(story) for story in story_data]
        
        # Blockers
        self.blockers_reported: bool = isinstance(data.get("blockers"), list)
        self.blockers: List[Dict[str, Any]] = data.get("blockers") if self.blockers_reported else []
        
        # Ceremonies
        self.ceremonies: Dict[str, Any] = data.get("ceremonies") if isinstance(data.get("ceremonies"), dict) else {}
        
        # Calculate derived metrics
        self._calculate_derived_metrics()
    
    def _calculate_derived_metrics(self):
        """Calculate derived health metrics."""
        # Commitment reliability
        self.commitment_ratio = (
            self.completed_points / max(self.planned_points, 1)
        )
        
        # Scope change
        total_scope_change = self.added_points + self.removed_points
        has_scope = number(self._raw.get("added_points")) is not None and number(self._raw.get("removed_points")) is not None
        self.scope_change_ratio = total_scope_change / max(self.planned_points, 1) if has_scope else None
        
        # Story completion distribution
        total_stories = len(self.stories)
        if total_stories > 0:
            completed_stories = sum(1 for story in self.stories if story.is_completed)
            self.story_completion_ratio = completed_stories / total_stories
        else:
            self.story_completion_ratio = 0.0
        
        # Blocked stories analysis
        blocked_stories = [story for story in self.stories if story.is_blocked]
        self.blocked_stories_count = len(blocked_stories)
        self.blocked_points = sum(story.points for story in blocked_stories)


class HealthScoreResult:
    """Complete health scoring results."""
    
    def __init__(self):
        self.dimension_scores: Dict[str, Dict[str, Any]] = {}
        self.overall_score: float = 0.0
        self.health_grade: str = ""
        self.trend_analysis: Dict[str, Any] = {}
        self.recommendations: List[str] = []
        self.detailed_metrics: Dict[str, Any] = {}
        self.findings: List[Dict[str, str]] = []
        self.data_read: Dict[str, Any] = {}
        self.weight_scored: float = 0.0


# ---------------------------------------------------------------------------
# Scoring Functions
# ---------------------------------------------------------------------------

def _missing(reason: str) -> Dict[str, Any]:
    """A dimension with no usable data: not scored, excluded from the overall score."""
    return {"score": None, "grade": "not_scored", "details": f"not scored: {reason}"}


def score_commitment_reliability(sprints: List[SprintHealthData]) -> Dict[str, Any]:
    """Score commitment reliability across sprints."""
    if not sprints:
        return _missing("no sprints")
    
    commitment_ratios = [sprint.commitment_ratio for sprint in sprints]
    avg_commitment = statistics.mean(commitment_ratios)
    consistency = 1.0 - (statistics.stdev(commitment_ratios) if len(commitment_ratios) > 1 else 0)
    
    # Score based on average achievement and consistency
    config = HEALTH_DIMENSIONS["commitment_reliability"]
    base_score = _calculate_dimension_score(avg_commitment, config)
    
    # Penalty for inconsistency
    consistency_bonus = min(10, consistency * 10)
    final_score = min(100, base_score + consistency_bonus)
    
    return {
        "score": final_score,
        "grade": _score_to_grade(final_score),
        "average_commitment": avg_commitment,
        "consistency": consistency,
        "commitment_ratios": commitment_ratios,
        "details": f"Average commitment: {avg_commitment:.1%}, Consistency: {consistency:.1%}"
    }


def score_scope_stability(sprints: List[SprintHealthData]) -> Dict[str, Any]:
    """Score scope stability (low scope change is better)."""
    if not sprints:
        return _missing("no sprints")
    
    scope_change_ratios = [sprint.scope_change_ratio for sprint in sprints if sprint.scope_change_ratio is not None]
    if not scope_change_ratios:
        return _missing("no sprint has both added_points and removed_points")
    avg_scope_change = statistics.mean(scope_change_ratios)
    
    # For scope change, lower is better, so invert the scoring
    config = HEALTH_DIMENSIONS["scope_stability"]
    
    if avg_scope_change <= config["excellent_threshold"]:
        score = 90 + (config["excellent_threshold"] - avg_scope_change) * 200
    elif avg_scope_change <= config["good_threshold"]:
        score = 70 + (config["good_threshold"] - avg_scope_change) * 200
    elif avg_scope_change <= config["poor_threshold"]:
        score = 40 + (config["poor_threshold"] - avg_scope_change) * 200
    else:
        score = max(0, 40 - (avg_scope_change - config["poor_threshold"]) * 100)
    
    score = min(100, max(0, score))
    
    return {
        "score": score,
        "grade": _score_to_grade(score),
        "average_scope_change": avg_scope_change,
        "scope_change_ratios": scope_change_ratios,
        "details": f"Average scope change: {avg_scope_change:.1%}"
    }


def score_blocker_resolution(sprints: List[SprintHealthData]) -> Dict[str, Any]:
    """Score blocker resolution efficiency."""
    if not sprints:
        return _missing("no sprints")
    
    if not any(sprint.blockers_reported for sprint in sprints):
        return _missing("no 'blockers' field in any sprint (use an empty list if there were none)")

    all_blockers = []
    for sprint in sprints:
        all_blockers.extend(b for b in sprint.blockers if isinstance(b, dict))

    if not all_blockers:
        return {
            "score": 100,
            "grade": "excellent",
            "average_resolution_time": 0,
            "details": "No blockers reported (empty blockers list in the data)"
        }

    # Average resolution time over blockers that carry resolution_days (0 days counts)
    resolution_times = [number(b.get("resolution_days")) for b in all_blockers
                        if number(b.get("resolution_days")) is not None]

    if not resolution_times:
        return _missing(f"{len(all_blockers)} blocker(s) but none has resolution_days")
    
    avg_resolution_time = statistics.mean(resolution_times)
    
    # Score based on resolution time (lower is better)
    config = HEALTH_DIMENSIONS["blocker_resolution"]
    
    if avg_resolution_time <= config["excellent_threshold"]:
        score = 95
    elif avg_resolution_time <= config["good_threshold"]:
        score = 80 - (avg_resolution_time - config["excellent_threshold"]) * 10
    elif avg_resolution_time <= config["poor_threshold"]:
        score = 60 - (avg_resolution_time - config["good_threshold"]) * 5
    else:
        score = max(20, 40 - (avg_resolution_time - config["poor_threshold"]) * 3)
    
    return {
        "score": score,
        "grade": _score_to_grade(score),
        "average_resolution_time": avg_resolution_time,
        "total_blockers": len(all_blockers),
        "resolved_blockers": len(resolution_times),
        "details": f"Average resolution: {avg_resolution_time:.1f} days over {len(resolution_times)} of {len(all_blockers)} blockers with resolution_days"
    }


def score_ceremony_engagement(sprints: List[SprintHealthData]) -> Dict[str, Any]:
    """Score team engagement in scrum ceremonies."""
    if not sprints:
        return _missing("no sprints")
    
    ceremony_scores = []
    ceremony_details = {}
    
    for sprint in sprints:
        ceremonies = sprint.ceremonies
        sprint_ceremony_scores = []
        
        for ceremony_name, ceremony_data in ceremonies.items():
            if isinstance(ceremony_data, dict):
                attendance_rate = number(ceremony_data.get("attendance_rate"))
                engagement_score = number(ceremony_data.get("engagement_score"))
                if attendance_rate is None:
                    continue  # no attendance recorded: skip, do not score as 0
                # Weight attendance more heavily than engagement (heuristic 70/30)
                if engagement_score is None:
                    ceremony_score = attendance_rate
                else:
                    ceremony_score = (attendance_rate * 0.7) + (engagement_score * 0.3)
                sprint_ceremony_scores.append(ceremony_score)
                
                if ceremony_name not in ceremony_details:
                    ceremony_details[ceremony_name] = []
                ceremony_details[ceremony_name].append({
                    "sprint": sprint.sprint_number,
                    "attendance": attendance_rate,
                    "engagement": engagement_score,
                    "score": ceremony_score
                })
        
        if sprint_ceremony_scores:
            ceremony_scores.append(statistics.mean(sprint_ceremony_scores))
    
    if not ceremony_scores:
        return _missing("no ceremonies with attendance_rate")
    
    avg_ceremony_score = statistics.mean(ceremony_scores)
    
    config = HEALTH_DIMENSIONS["ceremony_engagement"]
    score = _calculate_dimension_score(avg_ceremony_score, config)
    
    return {
        "score": score,
        "grade": _score_to_grade(score),
        "average_ceremony_score": avg_ceremony_score,
        "ceremony_details": ceremony_details,
        "details": f"Average ceremony engagement: {avg_ceremony_score:.1%}"
    }


def score_story_completion_distribution(sprints: List[SprintHealthData]) -> Dict[str, Any]:
    """Score how well stories are completed vs. partially done."""
    if not sprints:
        return _missing("no sprints")
    
    completion_ratios = []
    story_analysis = {
        "total_stories": 0,
        "completed_stories": 0,
        "blocked_stories": 0,
        "partial_completion": 0
    }
    
    for sprint in sprints:
        if sprint.stories:
            sprint_completion = sprint.story_completion_ratio
            completion_ratios.append(sprint_completion)
            
            story_analysis["total_stories"] += len(sprint.stories)
            story_analysis["completed_stories"] += sum(1 for s in sprint.stories if s.is_completed)
            story_analysis["blocked_stories"] += sum(1 for s in sprint.stories if s.is_blocked)
    
    if not completion_ratios:
        return _missing("no stories listed")
    
    avg_completion_ratio = statistics.mean(completion_ratios)
    
    config = HEALTH_DIMENSIONS["story_completion_distribution"]
    score = _calculate_dimension_score(avg_completion_ratio, config)
    
    # Penalty for high number of blocked stories
    if story_analysis["total_stories"] > 0:
        blocked_ratio = story_analysis["blocked_stories"] / story_analysis["total_stories"]
        if blocked_ratio > 0.20:  # More than 20% blocked
            score = max(0, score - (blocked_ratio - 0.20) * 100)
    
    return {
        "score": score,
        "grade": _score_to_grade(score),
        "average_completion_ratio": avg_completion_ratio,
        "story_analysis": story_analysis,
        "details": f"Average story completion: {avg_completion_ratio:.1%}"
    }


def score_velocity_predictability(sprints: List[SprintHealthData]) -> Dict[str, Any]:
    """Score velocity predictability based on coefficient of variation."""
    if len(sprints) < 2:
        return _missing("needs at least 2 sprints")
    
    velocities = [sprint.completed_points for sprint in sprints]
    mean_velocity = statistics.mean(velocities)
    
    if mean_velocity == 0:
        return {"score": 0, "grade": "poor", "details": "No velocity recorded"}
    
    velocity_cv = statistics.stdev(velocities) / mean_velocity
    
    # Lower CV is better for predictability
    config = HEALTH_DIMENSIONS["velocity_predictability"]
    
    if velocity_cv <= config["excellent_threshold"]:
        score = 95
    elif velocity_cv <= config["good_threshold"]:
        score = 80 - (velocity_cv - config["excellent_threshold"]) * 150
    elif velocity_cv <= config["poor_threshold"]:
        score = 60 - (velocity_cv - config["good_threshold"]) * 100
    else:
        score = max(20, 40 - (velocity_cv - config["poor_threshold"]) * 50)
    
    return {
        "score": score,
        "grade": _score_to_grade(score),
        "coefficient_of_variation": velocity_cv,
        "mean_velocity": mean_velocity,
        "velocity_std_dev": statistics.stdev(velocities),
        "details": f"Velocity CV: {velocity_cv:.1%} (lower is more predictable)"
    }


def _calculate_dimension_score(value: float, config: Dict[str, Any]) -> float:
    """Calculate dimension score based on thresholds."""
    if value >= config["excellent_threshold"]:
        return 95
    elif value >= config["good_threshold"]:
        # Linear interpolation between good and excellent
        range_size = config["excellent_threshold"] - config["good_threshold"]
        position = (value - config["good_threshold"]) / range_size
        return 80 + (position * 15)
    elif value >= config["poor_threshold"]:
        # Linear interpolation between poor and good
        range_size = config["good_threshold"] - config["poor_threshold"]
        position = (value - config["poor_threshold"]) / range_size
        return 50 + (position * 30)
    else:
        # Below poor threshold
        return max(20, 50 - (config["poor_threshold"] - value) * 100)


def _score_to_grade(score: float) -> str:
    """Convert numerical score to letter grade."""
    if score >= OVERALL_HEALTH_THRESHOLDS["excellent"]:
        return "excellent"
    elif score >= OVERALL_HEALTH_THRESHOLDS["good"]:
        return "good"
    elif score >= OVERALL_HEALTH_THRESHOLDS["fair"]:
        return "fair"
    else:
        return "poor"


# ---------------------------------------------------------------------------
# Main Analysis Function
# ---------------------------------------------------------------------------

def analyze_sprint_health(data: Dict[str, Any]) -> HealthScoreResult:
    """Score sprint health on validated input. Raises InputError for unusable input."""
    result = HealthScoreResult()
    records, notes = clean_sprints(data)
    sprints = [SprintHealthData(record) for record in records]
    sprints.sort(key=lambda s: s.sprint_number)
    result.data_read = {"sprints_in_file": len(data["sprints"]), "sprints_used": len(sprints), "skipped": notes}

    dimensions = {
        "commitment_reliability": score_commitment_reliability,
        "scope_stability": score_scope_stability,
        "blocker_resolution": score_blocker_resolution,
        "ceremony_engagement": score_ceremony_engagement,
        "story_completion_distribution": score_story_completion_distribution,
        "velocity_predictability": score_velocity_predictability,
    }
    weighted, weight_sum = 0.0, 0.0
    for name, func in dimensions.items():
        dim = func(sprints)
        result.dimension_scores[name] = dim
        if dim["score"] is not None:
            weight = HEALTH_DIMENSIONS[name]["weight"]
            weighted += dim["score"] * weight
            weight_sum += weight
    # Weights are renormalised over the dimensions that had data.
    result.overall_score = weighted / weight_sum if weight_sum else None
    result.health_grade = _score_to_grade(result.overall_score) if weight_sum else "not_scored"
    result.weight_scored = weight_sum
    result.detailed_metrics = _generate_detailed_metrics(sprints)
    result.findings = _build_findings(result, sprints)
    if weight_sum < 0.5:
        missing = [n for n, d in result.dimension_scores.items() if d["score"] is None]
        result.health_grade = "insufficient_data"
        result.findings.insert(0, finding(
            "too-little-data", f"only {weight_sum:.0%} of the score weight had data; not scored: {', '.join(missing) or 'none'}",
            "at least 50% of the weight must be scoreable (heuristic)",
            "Add the missing fields per sprint (added_points, removed_points, blockers with resolution_days, "
            "ceremonies with attendance_rate, stories with status) and at least 2 sprints, then rerun."))
        result.overall_score = None  # a score over under half the weight is not shown
    return result


def _build_findings(result: HealthScoreResult, sprints: List[SprintHealthData]) -> List[Dict[str, str]]:
    """One finding per dimension scoring below 70 ("good"), worst first."""
    out = []
    fixes = {
        "commitment_reliability": lambda: (
            "delivered/planned per sprint: " + ", ".join(f"S{s.sprint_number} {s.completed_points:g}/{s.planned_points:g}" for s in sprints),
            "below 85% average delivery is not good (heuristic)",
            f"Commit to the average of recent completed points ({statistics.mean(s.completed_points for s in sprints):.0f}) instead of the planned figure."),
        "scope_stability": lambda: (
            "scope change (added+removed)/planned: " + ", ".join(f"S{s.sprint_number} {s.scope_change_ratio:.0%}" for s in sprints if s.scope_change_ratio is not None),
            "above 15% average scope change is not good (heuristic)",
            "Freeze the sprint backlog after planning: new work goes to the next sprint unless the PO swaps out an equal number of points."),
        "blocker_resolution": lambda: (
            result.dimension_scores["blocker_resolution"]["details"],
            "average above 3 days is not good (heuristic)",
            "Escalate any blocker open more than 2 working days at the next stand-up and name an owner for each."),
        "ceremony_engagement": lambda: (
            result.dimension_scores["ceremony_engagement"]["details"],
            "below 85% weighted attendance/engagement is not good (heuristic)",
            "Ask the team which ceremony they skip most and shorten or reschedule that one first."),
        "story_completion_distribution": lambda: (
            "stories done per sprint: " + ", ".join(f"S{s.sprint_number} {s.story_completion_ratio:.0%}" for s in sprints if s.stories),
            "below 65% of stories fully done is not good (heuristic)",
            "Cap work in progress at the team size minus one and finish started stories before pulling new ones."),
        "velocity_predictability": lambda: (
            result.dimension_scores["velocity_predictability"]["details"],
            "CV above 20% is not good (heuristic)",
            "Re-estimate against two reference stories and split anything above 8 points."),
    }
    scored = [(n, d) for n, d in result.dimension_scores.items() if d["score"] is not None and d["score"] < 70]
    for name, dim in sorted(scored, key=lambda x: x[1]["score"]):
        quote, threshold, fix = fixes[name]()
        out.append(finding(name, f"{dim['score']:.0f}/100 - {quote}", threshold, fix))
    return out


def _generate_detailed_metrics(sprints: List[SprintHealthData]) -> Dict[str, Any]:
    """Generate detailed metrics for analysis."""
    metrics = {
        "sprint_count": len(sprints),
        "date_range": {
            "start": sprints[0].start_date if sprints else "",
            "end": sprints[-1].end_date if sprints else "",
        },
        "team_metrics": {},
        "story_metrics": {},
        "blocker_metrics": {},
    }
    
    if not sprints:
        return metrics
    
    # Team metrics
    team_sizes = [sprint.team_size for sprint in sprints if sprint.team_size > 0]
    if team_sizes:
        metrics["team_metrics"] = {
            "average_team_size": statistics.mean(team_sizes),
            "team_size_stability": statistics.stdev(team_sizes) if len(team_sizes) > 1 else 0,
        }
    
    # Story metrics
    all_stories = []
    for sprint in sprints:
        all_stories.extend(sprint.stories)
    
    if all_stories:
        story_points = [story.points for story in all_stories if story.points > 0]
        metrics["story_metrics"] = {
            "total_stories": len(all_stories),
            "average_story_points": statistics.mean(story_points) if story_points else 0,
            "completed_stories": sum(1 for story in all_stories if story.is_completed),
            "blocked_stories": sum(1 for story in all_stories if story.is_blocked),
        }
    
    # Blocker metrics
    all_blockers = []
    for sprint in sprints:
        all_blockers.extend(sprint.blockers)
    
    if all_blockers:
        resolution_times = [number(b.get("resolution_days")) for b in all_blockers if number(b.get("resolution_days")) is not None]
        metrics["blocker_metrics"] = {
            "total_blockers": len(all_blockers),
            "resolved_blockers": len(resolution_times),
            "average_resolution_days": statistics.mean(resolution_times) if resolution_times else 0,
        }
    
    return metrics


# ---------------------------------------------------------------------------
# Output Formatting
# ---------------------------------------------------------------------------

def format_text_output(result: HealthScoreResult) -> str:
    lines = ["=" * 60, "SPRINT HEALTH ANALYSIS REPORT", "=" * 60, ""]
    dr = result.data_read
    lines.append(f"Read {dr['sprints_used']} of {dr['sprints_in_file']} sprints.")
    lines += [f"  {n}" for n in dr["skipped"]]
    lines.append("")
    lines += ["OVERALL", "-" * 30]
    if result.overall_score is None:
        lines.append(f"Health Score: not scored (only {result.weight_scored:.0%} of the weight had data; at least 50% needed)")
    else:
        lines.append(f"Health Score: {result.overall_score:.1f}/100 ({result.health_grade.replace('_', ' ').title()}) "
                     f"over {result.weight_scored:.0%} of the weight that had data")
    lines += ["Scale and weights are heuristics, not a benchmark.", ""]
    lines += ["DIMENSIONS", "-" * 30]
    for dimension, scores in result.dimension_scores.items():
        name = dimension.replace("_", " ").title()
        weight = HEALTH_DIMENSIONS[dimension]["weight"]
        score = "n/a" if scores["score"] is None else f"{scores['score']:.0f}/100"
        lines.append(f"{name} (weight {weight:.0%}): {score}  {scores['details']}")
    lines.append("")
    m = result.detailed_metrics
    lines += ["DETAILED METRICS", "-" * 30, f"Sprints analyzed: {m.get('sprint_count', 0)}"]
    if m.get("story_metrics"):
        sm = m["story_metrics"]
        lines.append(f"Stories: {sm['total_stories']} total, {sm['completed_stories']} completed, {sm['blocked_stories']} blocked")
    if m.get("blocker_metrics"):
        bm = m["blocker_metrics"]
        lines.append(f"Blockers: {bm['total_blockers']} total, {bm['resolved_blockers']} with resolution_days")
    lines.append("")
    lines += render_findings(result.findings)
    lines += ["", verdict(result.findings)]
    return "\n".join(lines)


def format_json_output(result: HealthScoreResult) -> Dict[str, Any]:
    return {
        "verdict": verdict(result.findings),
        "data_read": result.data_read,
        "overall_score": result.overall_score,
        "health_grade": result.health_grade,
        "dimension_scores": result.dimension_scores,
        "detailed_metrics": result.detailed_metrics,
        "findings": result.findings,
        "next_actions": [f["fix"] for f in result.findings[:3]],
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Score sprint health across six dimensions. Exit 0 no findings, 1 findings, 2 unusable input.")
    parser.add_argument("data_file", help="JSON file with a 'sprints' list (see assets/sample_sprint_data.json)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default: text)")
    parser.add_argument("--json", dest="format", action="store_const", const="json", help="Alias for --format json")
    args = parser.parse_args()
    try:
        result = analyze_sprint_health(load_object(args.data_file))
    except InputError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps(format_json_output(result), indent=2, default=str))
    else:
        print(format_text_output(result))
    return 1 if result.findings else 0


if __name__ == "__main__":
    sys.exit(main())
