#!/usr/bin/env python3
"""
Hiring Calibrator

Analyzes interview scores from multiple candidates and interviewers to detect bias, 
calibration issues, and inconsistent rubric application. Generates calibration reports
with specific recommendations for interviewer coaching and process improvements.

Usage:
    python hiring_calibrator.py --input interview_results.json --analysis-type comprehensive
    python hiring_calibrator.py --input data.json --competencies technical,leadership --output report.json
    python hiring_calibrator.py --input historical_data.json --trend-analysis --period quarterly
"""

import os
import sys
import json
import argparse
import statistics
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any, Tuple
from collections import defaultdict, Counter
import math


class HiringCalibrator:
    """Analyzes interview data for bias detection and calibration issues."""
    
    def __init__(self):
        self.bias_thresholds = self._init_bias_thresholds()
        self.calibration_standards = self._init_calibration_standards()
        self.demographic_categories = self._init_demographic_categories()
        
    def _init_bias_thresholds(self) -> Dict[str, float]:
        """Initialize statistical thresholds for bias detection."""
        return {
            "score_variance_threshold": 1.5,  # Standard deviations
            "pass_rate_difference_threshold": 0.15,  # 15% difference
            "interviewer_consistency_threshold": 0.8,  # Correlation coefficient
            "demographic_parity_threshold": 0.10,  # 10% difference
            "interviewer_mean_gap": 0.5,  # points on the 1-4 scale from the panel mean (internal heuristic)
            "minimum_sample_size": 5,  # Minimum records per interviewer / per analysis
            "minimum_group_size": 30  # Minimum records per demographic group before a gap is reported
        }
    
    def _init_calibration_standards(self) -> Dict[str, Dict]:
        """Initialize expected calibration standards."""
        return {
            "score_distribution": {
                "target_mean": 2.8,  # internal heuristic, not an industry benchmark (1-4 scale)
                "target_std": 0.9,   # Expected standard deviation
                "expected_distribution": {
                    "1": 0.10,  # 10% score 1 (does not meet)
                    "2": 0.25,  # 25% score 2 (partially meets)
                    "3": 0.45,  # 45% score 3 (meets expectations) 
                    "4": 0.20   # 20% score 4 (exceeds expectations)
                }
            },
            "interviewer_agreement": {
                "minimum_correlation": 0.70,  # Minimum correlation between interviewers
                "maximum_std_deviation": 0.8,  # Maximum std dev in scores for same candidate
                "agreement_threshold": 0.75   # % of time interviewers should agree within 1 point
            },
        }
    
    def _init_demographic_categories(self) -> List[str]:
        """Initialize demographic categories to analyze for bias."""
        return [
            "gender", "ethnicity", "education_level", "previous_company_size",
            "university_tier", "geographic_location"
        ]
    
    def analyze_hiring_calibration(self, interview_data: List[Dict[str, Any]], 
                                  analysis_type: str = "comprehensive",
                                  competencies: Optional[List[str]] = None,
                                  trend_analysis: bool = False,
                                  period: str = "monthly") -> Dict[str, Any]:
        """Perform comprehensive hiring calibration analysis."""
        
        # Validate and preprocess data
        processed_data = self._preprocess_interview_data(interview_data)
        
        if len(processed_data) < self.bias_thresholds["minimum_sample_size"]:
            return {
                "error": (f"only {len(processed_data)} usable interview records of {len(interview_data)} read "
                          f"(need at least {self.bias_thresholds['minimum_sample_size']})"),
                "records_read": len(interview_data),
                "records_used": len(processed_data),
                "rejected_records": self.rejected[:10],
            }
        
        # Perform different types of analysis based on request
        analysis_results = {
            "analysis_type": analysis_type,
            "records_read": len(interview_data),
            "records_used": len(processed_data),
            "rejected_records": self.rejected[:10],
            "rejected_count": len(self.rejected),
            "data_summary": self._generate_data_summary(processed_data),
            "generated_at": datetime.now().isoformat()
        }
        
        if analysis_type in ["comprehensive", "bias"]:
            analysis_results["bias_analysis"] = self._analyze_bias_patterns(processed_data, competencies)
        
        if analysis_type in ["comprehensive", "calibration"]:
            analysis_results["calibration_analysis"] = self._analyze_calibration_consistency(processed_data, competencies)
        
        if analysis_type in ["comprehensive", "interviewer"]:
            analysis_results["interviewer_analysis"] = self._analyze_interviewer_bias(processed_data)
        
        if analysis_type in ["comprehensive", "scoring"]:
            analysis_results["scoring_analysis"] = self._analyze_scoring_patterns(processed_data, competencies)
        
        if trend_analysis:
            analysis_results["trend_analysis"] = self._analyze_trends_over_time(processed_data, period)
        
        # Generate recommendations
        analysis_results["recommendations"] = self._generate_recommendations(analysis_results)
        
        return analysis_results
    
    def _preprocess_interview_data(self, raw_data: List[Any]) -> List[Dict[str, Any]]:
        """Clean and validate interview data; remember why records were rejected."""
        processed_data = []
        self.rejected: List[Dict[str, Any]] = []

        for idx, record in enumerate(raw_data):
            reason = self._validate_interview_record(record)
            if reason is None:
                try:
                    processed_data.append(self._standardize_record(record))
                    continue
                except (AttributeError, TypeError, ValueError, statistics.StatisticsError) as e:
                    reason = f"could not be processed ({e})"
            self.rejected.append({"index": idx, "reason": reason})

        return processed_data

    def _validate_interview_record(self, record: Any) -> Optional[str]:
        """Return None when the record is usable, else the reason it is not."""
        if not isinstance(record, dict):
            return f"not an object (got {type(record).__name__})"
        required_fields = ["candidate_id", "interviewer_id", "scores", "overall_recommendation", "date"]
        for field in required_fields:
            if field not in record or record[field] is None:
                return f"missing field '{field}'"
        if not isinstance(record["scores"], dict) or not record["scores"]:
            return "'scores' must be a non-empty object of competency -> 1-4 score"
        for competency, score in record["scores"].items():
            if isinstance(score, bool) or not isinstance(score, (int, float)) or not (1 <= score <= 4):
                return f"score {competency}={score!r} is not a number from 1 to 4"
        if not isinstance(record["overall_recommendation"], str):
            return "'overall_recommendation' must be a string"
        if not isinstance(record["date"], str):
            return "'date' must be an ISO date string"
        try:
            datetime.fromisoformat(record["date"].replace("Z", "+00:00"))
        except ValueError:
            return f"date {record['date']!r} is not ISO 8601"
        return None

    def _standardize_record(self, record: Dict[str, Any]) -> Dict[str, Any]:
        """Standardize record format and add computed fields."""
        standardized = record.copy()
        
        # Calculate average score
        scores = list(record["scores"].values())
        standardized["average_score"] = statistics.mean(scores)
        
        # Standardize recommendation to binary
        recommendation = record["overall_recommendation"].lower()
        standardized["hire_decision"] = recommendation in ["hire", "strong hire", "yes"]
        
        # Parse date if string
        if isinstance(record["date"], str):
            try:
                standardized["date"] = datetime.fromisoformat(record["date"].replace("Z", "+00:00"))
            except ValueError:
                standardized["date"] = None
        
        # Add demographic info if available
        for category in self.demographic_categories:
            if category not in standardized:
                standardized[category] = "unknown"
        
        # Add level normalization
        role = record.get("role", "").lower()
        if any(level in role for level in ["junior", "associate", "entry"]):
            standardized["normalized_level"] = "junior"
        elif any(level in role for level in ["senior", "sr"]):
            standardized["normalized_level"] = "senior"  
        elif any(level in role for level in ["staff", "principal", "lead"]):
            standardized["normalized_level"] = "staff"
        else:
            standardized["normalized_level"] = "mid"
        
        return standardized
    
    def _generate_data_summary(self, data: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Generate summary statistics for the dataset."""
        if not data:
            return {}
        
        total_candidates = len(data)
        unique_interviewers = len(set(record["interviewer_id"] for record in data))
        
        # Score statistics
        all_scores = []
        all_average_scores = []
        hire_decisions = []
        
        for record in data:
            all_scores.extend(record["scores"].values())
            all_average_scores.append(record["average_score"])
            hire_decisions.append(record["hire_decision"])
        
        # Date range
        dates = [record["date"] for record in data if isinstance(record["date"], datetime)]
        date_range = {
            "start_date": min(dates).isoformat() if dates else None,
            "end_date": max(dates).isoformat() if dates else None,
            "total_days": (max(dates) - min(dates)).days if len(dates) > 1 else 0
        }
        
        # Role distribution
        roles = [record.get("role", "unknown") for record in data]
        role_distribution = dict(Counter(roles))
        
        return {
            "total_candidates": total_candidates,
            "unique_interviewers": unique_interviewers,
            "candidates_per_interviewer": round(total_candidates / unique_interviewers, 2),
            "date_range": date_range,
            "score_statistics": {
                "mean_individual_scores": round(statistics.mean(all_scores), 2),
                "std_individual_scores": round(statistics.stdev(all_scores) if len(all_scores) > 1 else 0, 2),
                "mean_average_scores": round(statistics.mean(all_average_scores), 2),
                "std_average_scores": round(statistics.stdev(all_average_scores) if len(all_average_scores) > 1 else 0, 2)
            },
            "hire_rate": round(sum(hire_decisions) / len(hire_decisions), 3),
            "role_distribution": role_distribution
        }
    
    def _analyze_bias_patterns(self, data: List[Dict[str, Any]], 
                              target_competencies: Optional[List[str]]) -> Dict[str, Any]:
        """Analyze potential bias patterns in interview decisions."""
        bias_analysis = {
            "demographic_bias": {},
            "interviewer_bias": {},
            "competency_bias": {},
            "not_assessed": {}
        }
        
        # Analyze demographic bias
        for demographic in self.demographic_categories:
            if all(record.get(demographic) == "unknown" for record in data):
                continue
                
            demographic_analysis = self._analyze_demographic_bias(data, demographic)
            if demographic_analysis["bias_detected"]:
                bias_analysis["demographic_bias"][demographic] = demographic_analysis
            elif demographic_analysis.get("reason", "").startswith("insufficient"):
                bias_analysis["not_assessed"][demographic] = {
                    "reason": f"fewer than 2 groups with at least {self.bias_thresholds['minimum_group_size']} interview records",
                    "group_sizes": demographic_analysis.get("group_sizes", {})}
        
        # Analyze interviewer bias
        bias_analysis["interviewer_bias"] = self._analyze_interviewer_bias(data)
        
        # Analyze competency bias if specified
        if target_competencies:
            bias_analysis["competency_bias"] = self._analyze_competency_bias(data, target_competencies)
        
        return bias_analysis
    
    def _analyze_demographic_bias(self, data: List[Dict[str, Any]], 
                                 demographic: str) -> Dict[str, Any]:
        """Analyze bias for a specific demographic category."""
        # Group data by demographic values
        demographic_groups = defaultdict(list)
        for record in data:
            demo_value = record.get(demographic, "unknown")
            if demo_value != "unknown":
                demographic_groups[demo_value].append(record)
        
        sizes = {g: len(r) for g, r in demographic_groups.items()}
        if len(demographic_groups) < 2:
            return {"bias_detected": False, "reason": "insufficient_groups", "group_sizes": sizes}
        
        # Calculate statistics for each group
        group_stats = {}
        for group, records in demographic_groups.items():
            if len(records) >= self.bias_thresholds["minimum_group_size"]:
                scores = [r["average_score"] for r in records]
                hire_rate = sum(r["hire_decision"] for r in records) / len(records)
                
                group_stats[group] = {
                    "count": len(records),
                    "mean_score": statistics.mean(scores),
                    "hire_rate": hire_rate,
                    "std_score": statistics.stdev(scores) if len(scores) > 1 else 0
                }
        
        if len(group_stats) < 2:
            return {"bias_detected": False, "reason": "insufficient_sample_sizes", "group_sizes": sizes}
        
        # Detect statistical differences
        bias_detected = False
        bias_details = {}
        
        # Check for significant differences in hire rates
        hire_rates = [stats["hire_rate"] for stats in group_stats.values()]
        max_hire_rate_diff = max(hire_rates) - min(hire_rates)
        
        if max_hire_rate_diff > self.bias_thresholds["demographic_parity_threshold"]:
            bias_detected = True
            bias_details["hire_rate_disparity"] = {
                "max_difference": round(max_hire_rate_diff, 3),
                "threshold": self.bias_thresholds["demographic_parity_threshold"],
                "group_stats": group_stats
            }
        
        # Check for significant differences in scoring
        mean_scores = [stats["mean_score"] for stats in group_stats.values()]
        max_score_diff = max(mean_scores) - min(mean_scores)
        
        if max_score_diff > 0.5:  # Half point difference threshold
            bias_detected = True
            bias_details["scoring_disparity"] = {
                "max_difference": round(max_score_diff, 3),
                "group_stats": group_stats
            }
        
        return {
            "bias_detected": bias_detected,
            "demographic": demographic,
            "group_statistics": group_stats,
            "bias_details": bias_details,
            "group_sizes": sizes,
            "recommendation": self._generate_demographic_bias_recommendation(demographic, bias_details) if bias_detected else None
        }
    
    def _analyze_interviewer_bias(self, data: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Analyze bias patterns across different interviewers."""
        interviewer_stats = defaultdict(list)
        
        # Group by interviewer
        for record in data:
            interviewer_id = record["interviewer_id"]
            interviewer_stats[interviewer_id].append(record)
        
        # Calculate statistics per interviewer
        interviewer_analysis = {}
        for interviewer_id, records in interviewer_stats.items():
            if len(records) >= self.bias_thresholds["minimum_sample_size"]:
                scores = [r["average_score"] for r in records]
                hire_rate = sum(r["hire_decision"] for r in records) / len(records)
                
                interviewer_analysis[interviewer_id] = {
                    "total_interviews": len(records),
                    "mean_score": statistics.mean(scores),
                    "std_score": statistics.stdev(scores) if len(scores) > 1 else 0,
                    "hire_rate": hire_rate,
                    "score_inflation": self._detect_score_inflation(scores),
                    "consistency_score": self._calculate_interviewer_consistency(records),
                    "hire_score_gap": self._hire_score_gap(records)
                }
        
        # Identify outlier interviewers
        if len(interviewer_analysis) > 1:
            overall_mean_score = statistics.mean([stats["mean_score"] for stats in interviewer_analysis.values()])
            overall_hire_rate = statistics.mean([stats["hire_rate"] for stats in interviewer_analysis.values()])
            
            outlier_interviewers = {}
            for interviewer_id, stats in interviewer_analysis.items():
                issues = []
                
                # Check for score inflation/deflation
                if stats["mean_score"] - overall_mean_score > self.bias_thresholds["interviewer_mean_gap"]:
                    issues.append("score_inflation")
                elif overall_mean_score - stats["mean_score"] > self.bias_thresholds["interviewer_mean_gap"]:
                    issues.append("score_deflation")
                
                # Check for hire rate deviation
                hire_rate_diff = abs(stats["hire_rate"] - overall_hire_rate)
                p = min(max(overall_hire_rate, 0.05), 0.95)
                noise = 2 * math.sqrt(p * (1 - p) / stats["total_interviews"])  # ~2 standard errors
                if hire_rate_diff > max(self.bias_thresholds["pass_rate_difference_threshold"], noise):
                    issues.append("hire_rate_deviation")
                
                # Decisions that do not follow the interviewer's own scores
                gap = stats.get("hire_score_gap")
                if gap is not None and gap < 0.5:
                    issues.append("decisions_not_tracking_scores")
                
                if issues:
                    outlier_interviewers[interviewer_id] = {
                        "issues": issues,
                        "statistics": stats,
                        "severity": len(issues)  # More issues = higher severity
                    }
        
        return {
            "interviewer_statistics": interviewer_analysis,
            "outlier_interviewers": outlier_interviewers if len(interviewer_analysis) > 1 else {},
            "overall_consistency": self._calculate_overall_interviewer_consistency(data),
            "recommendations": self._generate_interviewer_recommendations(outlier_interviewers if len(interviewer_analysis) > 1 else {})
        }
    
    def _analyze_competency_bias(self, data: List[Dict[str, Any]], 
                               competencies: List[str]) -> Dict[str, Any]:
        """Analyze bias patterns within specific competencies."""
        competency_analysis = {}
        
        for competency in competencies:
            # Extract scores for this competency
            competency_scores = []
            for record in data:
                if competency in record["scores"]:
                    competency_scores.append({
                        "score": record["scores"][competency],
                        "interviewer": record["interviewer_id"],
                        "candidate": record["candidate_id"],
                        "overall_decision": record["hire_decision"]
                    })
            
            if len(competency_scores) < self.bias_thresholds["minimum_sample_size"]:
                continue
            
            # Analyze scoring patterns
            scores = [item["score"] for item in competency_scores]
            score_variance = statistics.variance(scores) if len(scores) > 1 else 0
            
            # Analyze by interviewer
            interviewer_competency_scores = defaultdict(list)
            for item in competency_scores:
                interviewer_competency_scores[item["interviewer"]].append(item["score"])
            
            interviewer_variations = {}
            if len(interviewer_competency_scores) > 1:
                interviewer_means = {interviewer: statistics.mean(scores) 
                                   for interviewer, scores in interviewer_competency_scores.items()
                                   if len(scores) >= 3}
                
                if len(interviewer_means) > 1:
                    mean_of_means = statistics.mean(interviewer_means.values())
                    for interviewer, mean_score in interviewer_means.items():
                        deviation = abs(mean_score - mean_of_means)
                        if deviation > 0.5:  # More than half point deviation
                            interviewer_variations[interviewer] = {
                                "mean_score": round(mean_score, 2),
                                "deviation_from_average": round(deviation, 2),
                                "sample_size": len(interviewer_competency_scores[interviewer])
                            }
            
            competency_analysis[competency] = {
                "total_scores": len(competency_scores),
                "mean_score": round(statistics.mean(scores), 2),
                "score_variance": round(score_variance, 2),
                "interviewer_variations": interviewer_variations,
                "bias_detected": len(interviewer_variations) > 0
            }
        
        return competency_analysis
    
    def _analyze_calibration_consistency(self, data: List[Dict[str, Any]], 
                                       target_competencies: Optional[List[str]]) -> Dict[str, Any]:
        """Analyze calibration consistency across interviews."""
        
        # Group candidates by those interviewed by multiple people
        candidate_interviewers = defaultdict(list)
        for record in data:
            candidate_interviewers[record["candidate_id"]].append(record)
        
        multi_interviewer_candidates = {
            candidate: records for candidate, records in candidate_interviewers.items()
            if len(records) > 1
        }
        
        if not multi_interviewer_candidates:
            return {
                "error": "No candidates with multiple interviewers found",
                "single_interviewer_analysis": self._analyze_single_interviewer_consistency(data)
            }
        
        # Calculate agreement statistics
        agreement_stats = []
        score_correlations = []
        
        for candidate, records in multi_interviewer_candidates.items():
            candidate_scores = []
            interviewer_pairs = []
            
            for record in records:
                avg_score = record["average_score"]
                candidate_scores.append(avg_score)
                interviewer_pairs.append(record["interviewer_id"])
            
            if len(candidate_scores) > 1:
                # Calculate standard deviation of scores for this candidate
                score_std = statistics.stdev(candidate_scores)
                agreement_stats.append(score_std)
                
                # Check if all interviewers agree within 1 point
                score_range = max(candidate_scores) - min(candidate_scores)
                agreement_within_one = score_range <= 1.0
                
                score_correlations.append({
                    "candidate": candidate,
                    "scores": candidate_scores,
                    "interviewers": interviewer_pairs,
                    "score_std": score_std,
                    "score_range": score_range,
                    "agreement_within_one": agreement_within_one
                })
        
        # Calculate overall calibration metrics
        mean_score_std = statistics.mean(agreement_stats) if agreement_stats else 0
        agreement_rate = sum(1 for corr in score_correlations if corr["agreement_within_one"]) / len(score_correlations) if score_correlations else 0
        
        calibration_quality = "good"
        if mean_score_std > self.calibration_standards["interviewer_agreement"]["maximum_std_deviation"]:
            calibration_quality = "poor"
        elif agreement_rate < self.calibration_standards["interviewer_agreement"]["agreement_threshold"]:
            calibration_quality = "fair"
        
        return {
            "multi_interviewer_candidates": len(multi_interviewer_candidates),
            "mean_score_standard_deviation": round(mean_score_std, 3),
            "agreement_within_one_point_rate": round(agreement_rate, 3),
            "calibration_quality": calibration_quality,
            "candidate_agreement_details": score_correlations,
            "target_standards": self.calibration_standards["interviewer_agreement"],
            "recommendations": self._generate_calibration_recommendations(mean_score_std, agreement_rate)
        }
    
    def _analyze_scoring_patterns(self, data: List[Dict[str, Any]], 
                                target_competencies: Optional[List[str]]) -> Dict[str, Any]:
        """Analyze overall scoring patterns and distributions."""
        
        # Overall score distribution
        all_individual_scores = []
        all_average_scores = []
        score_distribution = defaultdict(int)
        
        for record in data:
            avg_score = record["average_score"]
            all_average_scores.append(avg_score)
            
            for competency, score in record["scores"].items():
                if not target_competencies or competency in target_competencies:
                    all_individual_scores.append(score)
                    score_distribution[str(int(score))] += 1
        
        # Calculate distribution percentages
        total_scores = sum(score_distribution.values())
        score_percentages = {score: count/total_scores for score, count in score_distribution.items()}
        
        # Compare against expected distribution
        expected_dist = self.calibration_standards["score_distribution"]["expected_distribution"]
        distribution_analysis = {}
        
        for score in ["1", "2", "3", "4"]:
            expected_pct = expected_dist.get(score, 0)
            actual_pct = score_percentages.get(score, 0)
            difference = actual_pct - expected_pct
            
            distribution_analysis[score] = {
                "expected_percentage": expected_pct,
                "actual_percentage": round(actual_pct, 3),
                "difference": round(difference, 3),
                "significant_deviation": abs(difference) > 0.10  # internal heuristic: 10 points
            }
        
        # Calculate scoring statistics
        mean_score = statistics.mean(all_individual_scores) if all_individual_scores else 0
        std_score = statistics.stdev(all_individual_scores) if len(all_individual_scores) > 1 else 0
        
        target_mean = self.calibration_standards["score_distribution"]["target_mean"]
        target_std = self.calibration_standards["score_distribution"]["target_std"]
        
        # Analyze pass rates by level
        level_pass_rates = {}
        level_groups = defaultdict(list)
        
        for record in data:
            level = record.get("normalized_level", "unknown")
            level_groups[level].append(record["hire_decision"])
        
        for level, decisions in level_groups.items():
            if len(decisions) >= self.bias_thresholds["minimum_sample_size"]:
                pass_rate = sum(decisions) / len(decisions)
                level_pass_rates[level] = {
                    "actual_pass_rate": round(pass_rate, 3),
                    "sample_size": len(decisions)
                }
        
        return {
            "score_statistics": {
                "mean_score": round(mean_score, 2),
                "std_score": round(std_score, 2),
                "target_mean": target_mean,
                "target_std": target_std,
                "mean_deviation": round(abs(mean_score - target_mean), 2),
                "std_deviation": round(abs(std_score - target_std), 2)
            },
            "score_distribution": distribution_analysis,
            "level_pass_rates": level_pass_rates,
            "overall_assessment": self._assess_scoring_health(distribution_analysis, mean_score, target_mean)
        }
    
    def _analyze_trends_over_time(self, data: List[Dict[str, Any]], period: str) -> Dict[str, Any]:
        """Analyze trends in hiring patterns over time."""
        
        # Sort data by date
        dated_data = [record for record in data if record.get("date")]
        dated_data.sort(key=lambda x: x["date"])
        
        if len(dated_data) < 10:  # Need minimum data for trend analysis
            return {"error": "Insufficient data for trend analysis", "minimum_required": 10}
        
        # Group by time period
        period_groups = defaultdict(list)
        
        for record in dated_data:
            date = record["date"]
            
            if period == "weekly":
                period_key = date.strftime("%Y-W%U")
            elif period == "monthly":
                period_key = date.strftime("%Y-%m")
            elif period == "quarterly":
                quarter = (date.month - 1) // 3 + 1
                period_key = f"{date.year}-Q{quarter}"
            else:  # daily
                period_key = date.strftime("%Y-%m-%d")
            
            period_groups[period_key].append(record)
        
        # Calculate metrics for each period
        period_metrics = {}
        for period_key, records in period_groups.items():
            if len(records) >= 3:  # Minimum for meaningful metrics
                scores = [r["average_score"] for r in records]
                hire_rate = sum(r["hire_decision"] for r in records) / len(records)
                
                period_metrics[period_key] = {
                    "count": len(records),
                    "mean_score": statistics.mean(scores),
                    "hire_rate": hire_rate,
                    "std_score": statistics.stdev(scores) if len(scores) > 1 else 0
                }
        
        if len(period_metrics) < 3:
            return {"error": "Insufficient periods for trend analysis"}
        
        # Analyze trends
        sorted_periods = sorted(period_metrics.keys())
        mean_scores = [period_metrics[p]["mean_score"] for p in sorted_periods]
        hire_rates = [period_metrics[p]["hire_rate"] for p in sorted_periods]
        
        # Simple linear trend calculation
        score_trend = self._calculate_linear_trend(mean_scores)
        hire_rate_trend = self._calculate_linear_trend(hire_rates)
        
        return {
            "period": period,
            "total_periods": len(period_metrics),
            "period_metrics": period_metrics,
            "trends": {
                "score_trend": {
                    "direction": "increasing" if score_trend > 0.01 else "decreasing" if score_trend < -0.01 else "stable",
                    "slope": round(score_trend, 4),
                    "significance": "significant" if abs(score_trend) > 0.05 else "minor"
                },
                "hire_rate_trend": {
                    "direction": "increasing" if hire_rate_trend > 0.005 else "decreasing" if hire_rate_trend < -0.005 else "stable",
                    "slope": round(hire_rate_trend, 4),
                    "significance": "significant" if abs(hire_rate_trend) > 0.02 else "minor"
                }
            },
            "insights": self._generate_trend_insights(score_trend, hire_rate_trend, period_metrics)
        }
    
    def _calculate_linear_trend(self, values: List[float]) -> float:
        """Calculate simple linear trend slope."""
        if len(values) < 2:
            return 0
        
        n = len(values)
        x = list(range(n))
        
        # Calculate slope using least squares
        x_mean = statistics.mean(x)
        y_mean = statistics.mean(values)
        
        numerator = sum((x[i] - x_mean) * (values[i] - y_mean) for i in range(n))
        denominator = sum((x[i] - x_mean) ** 2 for i in range(n))
        
        return numerator / denominator if denominator != 0 else 0
    
    def _detect_score_inflation(self, scores: List[float]) -> Dict[str, Any]:
        """Detect if an interviewer shows score inflation patterns."""
        if len(scores) < 5:
            return {"insufficient_data": True}
        
        mean_score = statistics.mean(scores)
        std_score = statistics.stdev(scores)
        
        # Check against expected mean (2.8)
        expected_mean = self.calibration_standards["score_distribution"]["target_mean"]
        deviation = mean_score - expected_mean
        
        # High scores with low variance might indicate inflation
        high_scores_low_variance = mean_score > 3.2 and std_score < 0.5
        
        # Check distribution - too many 4s might indicate inflation
        score_counts = Counter([int(score) for score in scores])
        four_count_ratio = score_counts.get(4, 0) / len(scores)
        
        return {
            "mean_score": round(mean_score, 2),
            "expected_mean": expected_mean,
            "deviation": round(deviation, 2),
            "high_scores_low_variance": high_scores_low_variance,
            "four_count_ratio": round(four_count_ratio, 2),
            "inflation_detected": deviation > 0.3 or high_scores_low_variance or four_count_ratio > 0.4
        }
    
    @staticmethod
    def _hire_score_gap(records: List[Dict[str, Any]]) -> Optional[float]:
        """Mean average score of hires minus no-hires; None unless both have >= 2 records."""
        hires = [r["average_score"] for r in records if r["hire_decision"]]
        no_hires = [r["average_score"] for r in records if not r["hire_decision"]]
        if len(hires) < 2 or len(no_hires) < 2:
            return None
        return round(statistics.mean(hires) - statistics.mean(no_hires), 2)

    def _calculate_interviewer_consistency(self, records: List[Dict[str, Any]]) -> float:
        """Calculate consistency score for an interviewer."""
        if len(records) < 3:
            return 0.5  # Neutral score for insufficient data
        
        # Look at variance in scoring
        avg_scores = [r["average_score"] for r in records]
        score_variance = statistics.variance(avg_scores)
        
        # Look at decision consistency relative to scores
        decisions = [r["hire_decision"] for r in records]
        scores_of_hires = [r["average_score"] for r in records if r["hire_decision"]]
        scores_of_no_hires = [r["average_score"] for r in records if not r["hire_decision"]]
        
        # Good consistency means hires have higher average scores
        decision_consistency = 0.5
        if scores_of_hires and scores_of_no_hires:
            hire_mean = statistics.mean(scores_of_hires)
            no_hire_mean = statistics.mean(scores_of_no_hires)
            score_gap = hire_mean - no_hire_mean
            decision_consistency = min(1.0, max(0.0, score_gap / 2.0))  # Normalize to 0-1
        
        # Combine metrics (lower variance = higher consistency)
        variance_consistency = max(0.0, 1.0 - (score_variance / 2.0))
        
        return (decision_consistency + variance_consistency) / 2
    
    def _calculate_overall_interviewer_consistency(self, data: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Calculate overall consistency across all interviewers."""
        interviewer_consistency_scores = []
        
        interviewer_records = defaultdict(list)
        for record in data:
            interviewer_records[record["interviewer_id"]].append(record)
        
        for interviewer_id, records in interviewer_records.items():
            if len(records) >= 3:
                consistency = self._calculate_interviewer_consistency(records)
                interviewer_consistency_scores.append(consistency)
        
        if not interviewer_consistency_scores:
            return {"error": "Insufficient data per interviewer for consistency analysis"}
        
        return {
            "mean_consistency": round(statistics.mean(interviewer_consistency_scores), 3),
            "std_consistency": round(statistics.stdev(interviewer_consistency_scores) if len(interviewer_consistency_scores) > 1 else 0, 3),
            "min_consistency": round(min(interviewer_consistency_scores), 3),
            "max_consistency": round(max(interviewer_consistency_scores), 3),
            "interviewers_analyzed": len(interviewer_consistency_scores),
            "target_threshold": self.bias_thresholds["interviewer_consistency_threshold"]
        }
    
    def _generate_recommendations(self, analysis: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Findings: each quotes the numbers it rests on and names a concrete fix."""
        recs: List[Dict[str, Any]] = []
        bias = analysis.get("bias_analysis", {})
        thr = self.bias_thresholds

        for demo, d in bias.get("demographic_bias", {}).items():
            gs = d.get("group_statistics", {})
            rates = {g: v["hire_rate"] for g, v in gs.items()}
            hi, lo = max(rates, key=rates.get), min(rates, key=rates.get)
            kinds = list(d.get("bias_details", {}).keys())
            evidence = (f"{demo}: hire rate {hi} {rates[hi]:.0%} (n={gs[hi]['count']}) vs {lo} {rates[lo]:.0%} "
                        f"(n={gs[lo]['count']}), gap {rates[hi]-rates[lo]:.0%} > {thr['demographic_parity_threshold']:.0%} "
                        "(internal heuristic)")
            if "scoring_disparity" in kinds:
                m = {g: v["mean_score"] for g, v in gs.items()}
                mh, ml = max(m, key=m.get), min(m, key=m.get)
                evidence += f"; mean score {mh} {m[mh]:.2f} vs {ml} {m[ml]:.2f}"
            recs.append({
                "priority": "high", "category": "group_disparity",
                "title": f"Gap in outcomes by {demo.replace('_', ' ')}",
                "evidence": evidence,
                "description": "A gap between groups is a prompt to review, not proof of bias: candidate mix and role differ between groups.",
                "fix": (f"Pull the debriefs for the {lo} group and check whether the gap starts in the scores or in the "
                        f"score-to-decision step; have two interviewers blind re-score 10 {lo} and 10 {hi} write-ups against the anchors. "
                        "Involve HR or legal before acting on group-level numbers."),
            })

        outliers = bias.get("interviewer_bias", {}).get("outlier_interviewers", {})
        if not outliers and "interviewer_analysis" in analysis:
            outliers = analysis["interviewer_analysis"].get("outlier_interviewers", {})
        for iid, info in outliers.items():
            st = info["statistics"]
            issues = info["issues"]
            ev = (f"{iid}: {st['total_interviews']} interviews, mean score {st['mean_score']:.2f}, "
                  f"hire rate {st['hire_rate']:.0%}, hire-vs-no-hire score gap {st.get('hire_score_gap')}; flagged for {', '.join(issues)}")
            recs.append({
                "priority": "high" if info["severity"] >= 3 else "medium", "category": "interviewer_calibration",
                "title": f"Recalibrate interviewer {iid}",
                "evidence": ev,
                "description": f"Differs from the other interviewers on: {', '.join(issues)} "
                               f"(thresholds: mean score +/-{thr['interviewer_mean_gap']} points from the panel mean, hire rate "
                               f"+/-{thr['pass_rate_difference_threshold']:.0%} and beyond sampling noise, hires scoring under 0.5 above no-hires; internal heuristics).",
                "fix": (f"Have {iid} and a second interviewer independently score the same 5 recorded answers against the "
                        "1-4 anchors, compare, and repeat until scores are within 1 point; then re-run this tool on the next 20 interviews."),
            })

        cal = analysis.get("calibration_analysis", {})
        if cal.get("calibration_quality") in ("fair", "poor"):
            recs.append({
                "priority": "high", "category": "agreement",
                "title": "Interviewers disagree on the same candidate",
                "evidence": (f"{cal['multi_interviewer_candidates']} candidates seen by 2+ interviewers: mean score spread "
                             f"{cal['mean_score_standard_deviation']} (limit {self.calibration_standards['interviewer_agreement']['maximum_std_deviation']}), "
                             f"{cal['agreement_within_one_point_rate']:.0%} within 1 point (target "
                             f"{self.calibration_standards['interviewer_agreement']['agreement_threshold']:.0%}); internal heuristics"),
                "description": "Different interviewers give the same candidate noticeably different averages.",
                "fix": "Run a calibration session: all interviewers score the same recorded answer, then write the agreed example next to each anchor in the rubric.",
            })

        sc = analysis.get("scoring_analysis", {})
        if sc.get("overall_assessment") in ("concerning", "poor") and analysis.get("data_summary", {}).get("total_candidates", 0) >= MIN_RECORDS:
            st = sc["score_statistics"]
            off = [f"{k}: {v['actual_percentage']:.0%} vs {v['expected_percentage']:.0%}"
                   for k, v in sc["score_distribution"].items() if v["significant_deviation"]]
            recs.append({
                "priority": "medium", "category": "scoring_distribution",
                "title": "Score distribution differs from the reference shape",
                "evidence": (f"mean {st['mean_score']} vs reference {st['target_mean']} (internal heuristic, set your own "
                             f"if your bar differs); " + "; ".join(off)),
                "description": "More (or fewer) high scores than the reference shape; this may be a strong pipeline rather than inflation.",
                "fix": "Check three 4-scored interviews against the '4' anchor; if they do not meet it, tighten the anchor text. If they do, change the reference in the calibration standards instead.",
            })

        order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
        recs.sort(key=lambda r: order.get(r["priority"], 3))
        return recs

    def _generate_demographic_bias_recommendation(self, demographic: str, bias_details: Dict[str, Any]) -> str:
        """Generate specific recommendation for demographic bias."""
        if "hire_rate_disparity" in bias_details:
            return f"Significant hire rate disparity detected for {demographic}. Implement structured interviews and diverse panels."
        elif "scoring_disparity" in bias_details:
            return f"Scoring disparity detected for {demographic}. Provide unconscious bias training and standardize evaluation criteria."
        else:
            return f"Potential bias detected for {demographic}. Monitor closely and implement bias mitigation strategies."
    
    def _generate_interviewer_recommendations(self, outlier_interviewers: Dict[str, Any]) -> List[str]:
        """Generate recommendations for interviewer issues."""
        if not outlier_interviewers:
            return ["All interviewers performing within expected ranges"]
        
        recommendations = []
        for interviewer, info in outlier_interviewers.items():
            issues = info["issues"]
            if len(issues) >= 2:
                recommendations.append(f"Interviewer {interviewer}: Requires comprehensive recalibration - multiple issues detected")
            elif "score_inflation" in issues:
                recommendations.append(f"Interviewer {interviewer}: Provide calibration training on scoring standards")
            elif "hire_rate_deviation" in issues:
                recommendations.append(f"Interviewer {interviewer}: Review hiring bar standards and decision criteria")
        
        return recommendations
    
    def _generate_calibration_recommendations(self, mean_std: float, agreement_rate: float) -> List[str]:
        """Generate calibration improvement recommendations."""
        recommendations = []
        
        if mean_std > self.calibration_standards["interviewer_agreement"]["maximum_std_deviation"]:
            recommendations.append("High score variance detected - implement regular calibration sessions")
            recommendations.append("Create shared examples of scoring standards for each competency")
        
        if agreement_rate < self.calibration_standards["interviewer_agreement"]["agreement_threshold"]:
            recommendations.append("Low interviewer agreement rate - standardize interview questions and evaluation criteria")
            recommendations.append("Implement mandatory interviewer training on consistent evaluation")
        
        if not recommendations:
            recommendations.append("Calibration appears healthy - maintain current practices")
        
        return recommendations
    
    def _assess_scoring_health(self, distribution: Dict[str, Any], mean_score: float, target_mean: float) -> str:
        """Assess overall health of scoring patterns."""
        issues = 0
        
        # Check distribution deviations
        for score_level, analysis in distribution.items():
            if analysis["significant_deviation"]:
                issues += 1
        
        if abs(mean_score - target_mean) > 0.3 and issues >= 1:
            return "concerning" if issues <= 2 else "poor"
        return "healthy"
    
    def _generate_trend_insights(self, score_trend: float, hire_rate_trend: float, period_metrics: Dict[str, Any]) -> List[str]:
        """Generate insights from trend analysis."""
        insights = []
        
        if abs(score_trend) > 0.05:
            direction = "increasing" if score_trend > 0 else "decreasing"
            insights.append(f"Significant {direction} trend in average scores over time")
            
            if score_trend > 0:
                insights.append("May indicate score inflation or improving candidate quality")
            else:
                insights.append("May indicate stricter evaluation or declining candidate quality")
        
        if abs(hire_rate_trend) > 0.02:
            direction = "increasing" if hire_rate_trend > 0 else "decreasing"
            insights.append(f"Significant {direction} trend in hire rates over time")
            
            if hire_rate_trend > 0:
                insights.append("Consider if hiring bar has lowered or candidate pool improved")
            else:
                insights.append("Consider if hiring bar has raised or candidate pool declined")
        
        # Check for consistency
        period_values = list(period_metrics.values())
        hire_rates = [p["hire_rate"] for p in period_values]
        hire_rate_variance = statistics.variance(hire_rates) if len(hire_rates) > 1 else 0
        
        if hire_rate_variance > 0.01:  # High variance in hire rates
            insights.append("High variance in hire rates across periods - consider process standardization")
        
        if not insights:
            insights.append("Hiring patterns appear stable over time")
        
        return insights
    
    def _analyze_single_interviewer_consistency(self, data: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Analyze consistency for single-interviewer candidates."""
        # Look at consistency within individual interviewers
        interviewer_scores = defaultdict(list)
        
        for record in data:
            interviewer_scores[record["interviewer_id"]].extend(record["scores"].values())
        
        consistency_analysis = {}
        for interviewer, scores in interviewer_scores.items():
            if len(scores) >= 10:  # Need sufficient data
                consistency_analysis[interviewer] = {
                    "mean_score": round(statistics.mean(scores), 2),
                    "std_score": round(statistics.stdev(scores), 2),
                    "coefficient_of_variation": round(statistics.stdev(scores) / statistics.mean(scores), 2),
                    "total_scores": len(scores)
                }
        
        return consistency_analysis


def format_human_readable(r: Dict[str, Any]) -> str:
    """Format calibration report: what was read, findings with evidence and fix, verdict."""
    out = ["HIRING CALIBRATION ANALYSIS", "=" * 60]
    out.append(f"Analysis type: {r.get('analysis_type', 'n/a')}   Generated: {r.get('generated_at', '')}")
    out.append(f"Read: {r.get('records_read', 0)} records, used {r.get('records_used', 0)}, rejected {r.get('rejected_count', len(r.get('rejected_records', [])))}")
    for rej in r.get("rejected_records", [])[:5]:
        out.append(f"  rejected record #{rej['index']}: {rej['reason']}")
    if "error" in r:
        out.append(f"BLOCKED: {r['error']}")
        return "\n".join(out)

    ds = r.get("data_summary", {})
    if ds:
        ss = ds.get("score_statistics", {})
        out += ["", "DATA", "-" * 30,
                f"Interview records: {ds.get('total_candidates', 0)}   Interviewers: {ds.get('unique_interviewers', 0)}",
                f"Hire rate: {ds.get('hire_rate', 0):.1%}   Mean average score: {ss.get('mean_average_scores', 0):.2f} (sd {ss.get('std_average_scores', 0):.2f})"]
    ba = r.get("bias_analysis", {})
    for demo, info in ba.get("not_assessed", {}).items():
        out.append(f"Not assessed: {demo} ({info['reason']}; sizes {info['group_sizes']})")
    cal = r.get("calibration_analysis", {})
    if cal and "error" not in cal:
        out.append(f"Agreement: {cal['multi_interviewer_candidates']} multi-interviewer candidates, "
                   f"{cal['agreement_within_one_point_rate']:.0%} within 1 point, spread {cal['mean_score_standard_deviation']:.2f} ({cal['calibration_quality']})")
    elif cal:
        out.append(f"Agreement: not assessed ({cal['error']})")
    sc = r.get("scoring_analysis", {})
    if sc:
        d = sc.get("score_distribution", {})
        out.append("Score shares (actual vs reference heuristic): " + "  ".join(
            f"{k}: {d[k]['actual_percentage']:.0%} vs {d[k]['expected_percentage']:.0%}" for k in ("1", "2", "3", "4") if k in d))

    recs = r.get("recommendations", [])
    out += ["", "FINDINGS", "-" * 30]
    if not recs:
        out.append("none")
    for i, rec in enumerate(recs, 1):
        out.append(f"{i}. [{rec['priority']}] {rec['title']}")
        out.append(f"   Evidence: {rec['evidence']}")
        out.append(f"   Note: {rec['description']}")
        out.append(f"   Fix: {rec['fix']}")
    if recs:
        out += ["", "NEXT ACTIONS", "-" * 30]
        for i, rec in enumerate(recs[:3], 1):
            out.append(f"{i}. {rec['fix']}")
    out += ["", "Descriptive statistics only: they do not establish bias or legal compliance."]
    out.append(f"FIX {len(recs)} issue{'s' if len(recs) != 1 else ''}" if recs else "PASS: no calibration findings")
    return "\n".join(out)


MIN_RECORDS = 50  # below this, per-interviewer and per-group statistics are not meaningful


def _out_base(output):
    """Resolve --output to a file base, creating missing directories; exit 2 with one line on failure."""
    try:
        if output.endswith(("/", os.sep)):
            os.makedirs(output, exist_ok=True)
            return os.path.join(output, "hiring_calibration")
        if os.path.isdir(output):
            return os.path.join(output, "hiring_calibration")
        parent = os.path.dirname(output)
        if parent:
            os.makedirs(parent, exist_ok=True)
    except OSError as e:
        print(f"Error: cannot create output location '{output}' ({e})", file=sys.stderr)
        sys.exit(2)
    return output[:-5] if output.endswith('.json') else (output[:-4] if output.endswith('.txt') else output)


def main():
    parser = argparse.ArgumentParser(
        description="Analyze interview results for interviewer calibration drift and group disparities. "
                    "Exit 0 no findings, 1 findings, 2 unusable input.")
    parser.add_argument("input_pos", nargs="?", metavar="INPUT", help="Interview results JSON (array); same as --input")
    parser.add_argument("--input", type=str, help="Input JSON file with interview results data")
    parser.add_argument("--analysis-type", type=str, choices=["comprehensive", "bias", "calibration", "interviewer", "scoring"],
                       default="comprehensive", help="Type of analysis to perform")
    parser.add_argument("--competencies", type=str, help="Comma-separated list of competencies to focus on")
    parser.add_argument("--trend-analysis", action="store_true", help="Perform trend analysis over time")
    parser.add_argument("--period", type=str, choices=["daily", "weekly", "monthly", "quarterly"],
                       default="monthly", help="Time period for trend analysis")
    parser.add_argument("--output", type=str, help="Write report to this file path (.json/.txt) instead of stdout")
    parser.add_argument("--format", choices=["json", "text", "both"], default="text",
                        help="Output format (text by default; 'both' only matters with --output)")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    args = parser.parse_args()
    if args.json:
        args.format = "json"
    path = args.input or args.input_pos
    if not path:
        print("Error: give the interview results file as INPUT or --input", file=sys.stderr)
        sys.exit(2)

    try:
        with open(path, 'r') as f:
            interview_data = json.load(f)
    except FileNotFoundError:
        print(f"Error: input file '{path}' not found", file=sys.stderr)
        sys.exit(2)
    except json.JSONDecodeError as e:
        print(f"Error: '{path}' is not valid JSON ({e})", file=sys.stderr)
        sys.exit(2)
    except (OSError, UnicodeDecodeError) as e:
        print(f"Error: cannot read '{path}' ({e})", file=sys.stderr)
        sys.exit(2)
    if not isinstance(interview_data, list):
        print("Error: input must be a JSON array of interview records", file=sys.stderr)
        sys.exit(2)
    if 5 <= len(interview_data) < MIN_RECORDS:
        print(f"Warning: only {len(interview_data)} interview records; group and drift figures below "
              f"{MIN_RECORDS} records (and under 30 per group) are noise, not evidence.", file=sys.stderr)

    calibrator = HiringCalibrator()
    competencies = args.competencies.split(',') if args.competencies else None
    try:
        results = calibrator.analyze_hiring_calibration(
            interview_data=interview_data, analysis_type=args.analysis_type, competencies=competencies,
            trend_analysis=args.trend_analysis, period=args.period)
    except Exception as e:  # unusable shape of data
        print(f"Error: could not analyse '{path}' ({e})", file=sys.stderr)
        sys.exit(2)

    unusable = "error" in results
    if unusable:
        print(f"Error: {results['error']}", file=sys.stderr)
        sys.exit(2)
    text = format_human_readable(results)
    if args.output:
        base = _out_base(args.output)
        if args.format in ("json", "both"):
            with open(base + ".json", 'w') as f:
                json.dump(results, f, indent=2, default=str)
            print(f"JSON report written to: {base}.json")
        if args.format in ("text", "both"):
            with open(base + ".txt", 'w') as f:
                f.write(text)
            print(f"Text report written to: {base}.txt")
    else:
        print(json.dumps(results, indent=2, default=str) if args.format == "json" else text)

    sys.exit(1 if results.get("recommendations") else 0)


if __name__ == "__main__":
    main()
