#!/usr/bin/env python3
"""
PIR (Post-Incident Review) Generator

Generates comprehensive Post-Incident Review documents from incident data, timelines,
and actions taken. Applies multiple RCA frameworks including 5 Whys, Fishbone diagram,
and Timeline analysis.

This tool creates structured PIR documents with root cause analysis, lessons learned,
action items, and follow-up recommendations.

Usage:
    python pir_generator.py --incident incident.json --timeline timeline.json --output pir.md
    python pir_generator.py --incident incident.json --rca-method fishbone --action-items
    cat incident.json | python pir_generator.py --format markdown
"""

import argparse
import json
import sys
import re
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional, Any, Tuple
from collections import defaultdict, Counter


class PIRGenerator:
    """
    Generates comprehensive Post-Incident Review documents with multiple
    RCA frameworks, lessons learned, and actionable follow-up items.
    """
    
    def __init__(self):
        """Initialize the PIR generator with templates and frameworks."""
        self.rca_frameworks = self._load_rca_frameworks()
        self.pir_templates = self._load_pir_templates()
        self.severity_guidelines = self._load_severity_guidelines()
        self.action_item_types = self._load_action_item_types()
        self.lessons_learned_categories = self._load_lessons_learned_categories()
    
    def _load_rca_frameworks(self) -> Dict[str, Dict]:
        """Load root cause analysis framework definitions."""
        return {
            "five_whys": {
                "name": "5 Whys Analysis",
                "description": "Iterative questioning technique to explore cause-and-effect relationships",
                "steps": [
                    "State the problem clearly",
                    "Ask why the problem occurred",
                    "For each answer, ask why again",
                    "Continue until root cause is identified",
                    "Verify the root cause addresses the original problem"
                ],
                "min_iterations": 3,
                "max_iterations": 7
            },
            "fishbone": {
                "name": "Fishbone (Ishikawa) Diagram",
                "description": "Systematic analysis across multiple categories of potential causes",
                "categories": [
                    {
                        "name": "People",
                        "description": "Human factors, training, communication, experience",
                        "examples": ["Training gaps", "Communication failures", "Skill deficits", "Staffing issues"]
                    },
                    {
                        "name": "Process",
                        "description": "Procedures, workflows, change management, review processes",
                        "examples": ["Missing procedures", "Inadequate reviews", "Change management gaps", "Documentation issues"]
                    },
                    {
                        "name": "Technology",
                        "description": "Systems, tools, architecture, automation",
                        "examples": ["Architecture limitations", "Tool deficiencies", "Automation gaps", "Infrastructure issues"]
                    },
                    {
                        "name": "Environment",
                        "description": "External factors, dependencies, infrastructure",
                        "examples": ["Third-party dependencies", "Network issues", "Hardware failures", "External service outages"]
                    }
                ]
            },
            "timeline": {
                "name": "Timeline Analysis",
                "description": "Chronological analysis of events to identify decision points and missed opportunities",
                "focus_areas": [
                    "Detection timing and effectiveness",
                    "Response time and escalation paths",
                    "Decision points and alternative paths",
                    "Communication effectiveness",
                    "Mitigation strategy effectiveness"
                ]
            },
            "bow_tie": {
                "name": "Bow Tie Analysis",
                "description": "Analysis of both preventive and protective measures around an incident",
                "components": [
                    "Hazards (what could go wrong)",
                    "Top events (what actually went wrong)",
                    "Threats (what caused it)",
                    "Consequences (what was the impact)",
                    "Barriers (what preventive/protective measures exist or could exist)"
                ]
            }
        }
    
    def _load_pir_templates(self) -> Dict[str, str]:
        """Load PIR document templates for different severity levels."""
        return {
            "comprehensive": """# Post-Incident Review: {incident_title}

## Executive Summary
{executive_summary}

## Incident Overview
- **Incident ID:** {incident_id}
- **Date & Time:** {incident_date}
- **Duration:** {duration}
- **Severity:** {severity}
- **Status:** {status}
- **Incident Commander:** {incident_commander}
- **Responders:** {responders}

### Customer Impact
{customer_impact}

### Business Impact  
{business_impact}

## Timeline
{timeline_section}

## Root Cause Analysis
{rca_section}

## What Went Well
{what_went_well}

## What Didn't Go Well
{what_went_wrong}

## Lessons Learned
{lessons_learned}

## Action Items
{action_items}

## Follow-up and Prevention
{prevention_measures}

## Appendix
{appendix_section}

---
*Generated on {generation_date} by PIR Generator*
""",
            "standard": """# Post-Incident Review: {incident_title}

## Summary
{executive_summary}

## Incident Details
- **Date:** {incident_date}
- **Duration:** {duration}  
- **Severity:** {severity}
- **Impact:** {customer_impact}

## Timeline
{timeline_section}

## Root Cause
{rca_section}

## Action Items
{action_items}

## Lessons Learned
{lessons_learned}

---
*Generated on {generation_date}*
""",
            "brief": """# Incident Review: {incident_title}

**Date:** {incident_date} | **Duration:** {duration} | **Severity:** {severity}

## What Happened
{executive_summary}

## Root Cause
{rca_section}

## Actions
{action_items}

---
*{generation_date}*
"""
        }
    
    def _load_severity_guidelines(self) -> Dict[str, Dict]:
        """Load severity-specific PIR guidelines."""
        return {
            "sev1": {
                "required_sections": ["executive_summary", "timeline", "rca", "action_items", "lessons_learned"],
                "required_attendees": ["incident_commander", "technical_leads", "engineering_manager", "product_manager"],
                "timeline_requirement": "Complete timeline with 15-minute intervals",
                "rca_methods": ["five_whys", "fishbone", "timeline"],
                "review_deadline_hours": 24,
                "follow_up_weeks": 4
            },
            "sev2": {
                "required_sections": ["summary", "timeline", "rca", "action_items"],
                "required_attendees": ["incident_commander", "technical_leads", "team_lead"],
                "timeline_requirement": "Key milestone timeline",
                "rca_methods": ["five_whys", "timeline"],
                "review_deadline_hours": 72,
                "follow_up_weeks": 2
            },
            "sev3": {
                "required_sections": ["summary", "rca", "action_items"],
                "required_attendees": ["technical_lead", "team_member"],
                "timeline_requirement": "Basic timeline",
                "rca_methods": ["five_whys"],
                "review_deadline_hours": 168,  # 1 week
                "follow_up_weeks": 1
            },
            "sev4": {
                "required_sections": ["summary", "action_items"],
                "required_attendees": ["assigned_engineer"],
                "timeline_requirement": "Optional",
                "rca_methods": ["brief_analysis"],
                "review_deadline_hours": 336,  # 2 weeks
                "follow_up_weeks": 0
            }
        }
    
    def _load_action_item_types(self) -> Dict[str, Dict]:
        """Load action item categorization and templates."""
        return {
            "immediate_fix": {
                "priority": "P0",
                "timeline": "24-48 hours",
                "description": "Critical bugs or security issues that need immediate attention",
                "template": "Fix {issue_description} to prevent recurrence of {incident_type}",
                "owners": ["engineer", "team_lead"]
            },
            "process_improvement": {
                "priority": "P1",
                "timeline": "1-2 weeks",
                "description": "Process gaps or communication issues identified",
                "template": "Improve {process_area} to address {gap_description}",
                "owners": ["team_lead", "process_owner"]
            },
            "monitoring_alerting": {
                "priority": "P1",
                "timeline": "1 week",
                "description": "Missing monitoring or alerting capabilities",
                "template": "Implement {monitoring_type} for {system_component}",
                "owners": ["sre", "engineer"]
            },
            "documentation": {
                "priority": "P2",
                "timeline": "2-3 weeks", 
                "description": "Documentation gaps or runbook updates",
                "template": "Update {documentation_type} to include {missing_information}",
                "owners": ["technical_writer", "engineer"]
            },
            "training": {
                "priority": "P2",
                "timeline": "1 month",
                "description": "Training needs or knowledge gaps",
                "template": "Provide {training_type} training on {topic}",
                "owners": ["training_coordinator", "subject_matter_expert"]
            },
            "architectural": {
                "priority": "P1-P3",
                "timeline": "1-3 months",
                "description": "System design or architecture improvements",
                "template": "Redesign {system_component} to improve {quality_attribute}",
                "owners": ["architect", "engineering_manager"]
            },
            "tooling": {
                "priority": "P2",
                "timeline": "2-4 weeks",
                "description": "Tool improvements or new tool requirements",
                "template": "Implement {tool_type} to support {use_case}",
                "owners": ["devops", "engineer"]
            }
        }
    
    def _load_lessons_learned_categories(self) -> Dict[str, List[str]]:
        """Load categories for organizing lessons learned."""
        return {
            "detection_and_monitoring": [
                "Monitoring gaps identified",
                "Alert fatigue issues",
                "Detection timing improvements",
                "Observability enhancements"
            ],
            "response_and_escalation": [
                "Response time improvements",
                "Escalation path optimization",
                "Communication effectiveness",
                "Resource allocation lessons"
            ],
            "technical_systems": [
                "Architecture resilience",
                "Failure mode analysis",
                "Performance bottlenecks",
                "Dependency management"
            ],
            "process_and_procedures": [
                "Runbook effectiveness",
                "Change management gaps",
                "Review process improvements",
                "Documentation quality"
            ],
            "team_and_culture": [
                "Training needs identified",
                "Cross-team collaboration",
                "Knowledge sharing gaps",
                "Decision-making processes"
            ]
        }
    
    def generate_pir(self, incident_data: Dict[str, Any], timeline_data: Optional[Dict] = None,
                    rca_method: str = "five_whys", template_type: str = "comprehensive",
                    draft_missing: bool = False) -> Dict[str, Any]:
        """
        Generate a comprehensive PIR document from incident data.
        
        Args:
            incident_data: Core incident information
            timeline_data: Optional timeline reconstruction data
            rca_method: RCA framework to use
            template_type: PIR template type (comprehensive, standard, brief)
            
        Returns:
            Dictionary containing PIR document and metadata
        """
        # Extract incident information
        incident_info = self._extract_incident_info(incident_data)
        
        # Generate root cause analysis
        rca_results = self._perform_rca(incident_data, timeline_data, rca_method)
        
        # Generate lessons learned
        lessons_learned = self._generate_lessons_learned(incident_data, timeline_data, rca_results)
        
        # Generate action items
        action_items = self._generate_action_items(incident_data, rca_results, lessons_learned, draft_missing)
        
        # Create timeline section
        timeline_section = self._create_timeline_section(timeline_data, incident_info["severity"])
        
        # Generate document sections
        sections = self._generate_document_sections(
            incident_info, rca_results, lessons_learned, action_items, timeline_section
        )
        
        # Build final document
        template = self.pir_templates[template_type]
        pir_document = template.format(**sections)
        
        # Generate metadata
        metadata = self._generate_metadata(incident_info, rca_results, action_items)
        
        findings = self._collect_findings(incident_info, rca_results, action_items, draft_missing)
        return {
            "pir_document": pir_document,
            "metadata": metadata,
            "findings": findings,
            "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
            "incident_info": incident_info,
            "rca_results": rca_results,
            "lessons_learned": lessons_learned,
            "action_items": action_items,
            "generation_timestamp": datetime.now(timezone.utc).isoformat()
        }
    
    def _extract_incident_info(self, incident_data: Dict) -> Dict[str, Any]:
        """Extract incident information; fields the input lacks stay "not provided"."""
        def text(key: str, default: str = "not provided") -> str:
            v = incident_data.get(key)
            return str(v).strip() if v not in (None, "", [], {}) else default
        desc = text("description")
        return {
            "incident_id": text("incident_id"),
            "title": text("title", desc[:50] if desc != "not provided" else "not provided"),
            "description": desc,
            "severity": text("severity").lower(),
            "start_time": self._parse_timestamp(str(incident_data.get("start_time", incident_data.get("timestamp", "")))),
            "end_time": self._parse_timestamp(str(incident_data.get("end_time", ""))),
            "duration": self._calculate_duration(incident_data),
            "affected_services": incident_data.get("affected_services") or [],
            "customer_impact": text("customer_impact"),
            "business_impact": text("business_impact"),
            "incident_commander": text("incident_commander"),
            "responders": incident_data.get("responders") or [],
            "status": text("status")
        }

    def _parse_timestamp(self, timestamp_str: str) -> Optional[datetime]:
        """Parse timestamp string to datetime object."""
        if not timestamp_str:
            return None
        
        formats = [
            "%Y-%m-%dT%H:%M:%S.%fZ",
            "%Y-%m-%dT%H:%M:%SZ",
            "%Y-%m-%d %H:%M:%S",
            "%m/%d/%Y %H:%M:%S"
        ]
        
        for fmt in formats:
            try:
                dt = datetime.strptime(timestamp_str, fmt)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt
            except ValueError:
                continue
        
        return None
    
    def _calculate_duration(self, incident_data: Dict) -> str:
        """Calculate incident duration in human-readable format."""
        start_time = self._parse_timestamp(incident_data.get("start_time", ""))
        end_time = self._parse_timestamp(incident_data.get("end_time", ""))
        
        if start_time and end_time:
            duration = end_time - start_time
            total_minutes = int(duration.total_seconds() / 60)
            
            if total_minutes < 60:
                return f"{total_minutes} minutes"
            elif total_minutes < 1440:  # Less than 24 hours
                hours = total_minutes // 60
                minutes = total_minutes % 60
                return f"{hours}h {minutes}m"
            else:
                days = total_minutes // 1440
                hours = (total_minutes % 1440) // 60
                return f"{days}d {hours}h"
        
        return str(incident_data.get("duration") or "not provided")
    
    def _perform_rca(self, incident_data: Dict, timeline_data: Optional[Dict], method: str) -> Dict[str, Any]:
        """Perform root cause analysis using specified method."""
        if method == "five_whys":
            return self._five_whys_analysis(incident_data, timeline_data)
        elif method == "fishbone":
            return self._fishbone_analysis(incident_data, timeline_data)
        elif method == "timeline":
            return self._timeline_analysis(incident_data, timeline_data)
        elif method == "bow_tie":
            return self._bow_tie_analysis(incident_data, timeline_data)
        else:
            return self._five_whys_analysis(incident_data, timeline_data)  # Default
    
    def _stated_causes(self, incident_data: Dict, timeline_data: Optional[Dict]) -> List[Dict]:
        """Root cause and contributing factors exactly as the author supplied them.

        Reads root_cause (or technical_details.root_cause) and contributing_factors (strings or
        {factor, category, likelihood}). A category the author did not give is inferred from keywords
        and marked category_source "keyword-inferred".
        """
        causes: List[Dict] = []
        rc = incident_data.get("root_cause") or (incident_data.get("technical_details") or {}).get("root_cause")
        entries: List[Any] = ([("root_cause", rc)] if rc else [])
        entries += [("contributing_factor", f) for f in (incident_data.get("contributing_factors") or [])]
        for kind, item in entries:
            if isinstance(item, dict):
                text = str(item.get("factor") or item.get("cause") or "").strip()
                cat, like = item.get("category"), item.get("likelihood")
            else:
                text, cat, like = str(item).strip(), None, None
            if not text:
                continue
            ev = self._find_supporting_evidence(text, incident_data, timeline_data)
            causes.append({
                "cause": text, "kind": kind,
                "category": str(cat).title() if cat else self._categorize_root_cause(text),
                "category_source": "provided" if cat else "keyword-inferred",
                "likelihood": like or "not rated",
                "evidence": ev,
                "confidence": "evidence cited" if ev else "stated by author, no matching evidence in timeline/metadata"})
        return causes

    def _five_whys_analysis(self, incident_data: Dict, timeline_data: Optional[Dict]) -> Dict[str, Any]:
        """5 Whys from the author's own chain (five_whys), else the stated root cause as the first answer.

        Questions with no supplied answer stay open and are reported as findings; nothing is guessed.
        """
        problem = incident_data.get("description") or incident_data.get("title") or "not provided"
        questions = [f"Why did this happen: {problem[:100]}?",
                     "Why wasn't this detected earlier?",
                     "Why didn't existing safeguards prevent this?",
                     "Why wasn't there a backup mechanism?",
                     "Why wasn't this scenario anticipated?"]
        supplied = incident_data.get("five_whys") or []
        answers: List[Any] = []
        for item in supplied[:5]:
            if isinstance(item, dict):
                answers.append((item.get("question"), str(item.get("answer") or "").strip()))
            else:
                answers.append((None, str(item).strip()))
        if not answers:
            rc = incident_data.get("root_cause") or (incident_data.get("technical_details") or {}).get("root_cause")
            if rc:
                answers.append((None, str(rc).strip()))
        whys = []
        for i, q in enumerate(questions):
            custom_q, ans = answers[i] if i < len(answers) else (None, "")
            whys.append({
                "question": custom_q or q,
                "answer": ans or "NOT PROVIDED - answer from the investigation (add to five_whys)",
                "answered": bool(ans),
                "evidence": self._find_supporting_evidence(ans, incident_data, timeline_data) if ans else []})
        causes = self._stated_causes(incident_data, timeline_data)
        return {
            "method": "five_whys",
            "problem_statement": problem,
            "why_analysis": whys,
            "root_causes": causes,
            "confidence": self._evidence_summary(causes)
        }

    def _evidence_summary(self, causes: List[Dict]) -> str:
        if not causes:
            return "no causes provided"
        n = sum(1 for c in causes if c.get("evidence"))
        return f"{n} of {len(causes)} stated causes cite evidence from the timeline or metadata"

    def _fishbone_analysis(self, incident_data: Dict, timeline_data: Optional[Dict]) -> Dict[str, Any]:
        """Fishbone: the author's causes and contributing factors grouped by category."""
        problem = incident_data.get("description") or incident_data.get("title") or "not provided"
        causes = self._stated_causes(incident_data, timeline_data)
        categories = {}
        for info in self.rca_frameworks["fishbone"]["categories"]:
            name = info["name"]
            factors = [{"factor": c["cause"], "likelihood": c["likelihood"], "category_source": c["category_source"]}
                       for c in causes if c["category"].lower() == name.lower()]
            categories[name] = {"description": info["description"], "factors": factors, "examples": info["examples"]}
        uncategorised = [c["cause"] for c in causes if c["category"] not in categories]
        primary = [{**f, "category": n} for n, d in categories.items() for f in d["factors"]
                   if f["likelihood"] == "high"]
        return {
            "method": "fishbone",
            "problem_statement": problem,
            "categories": categories,
            "uncategorised": uncategorised,
            "primary_factors": primary,
            "root_causes": causes,
            "confidence": self._evidence_summary(causes)
        }

    def _timeline_analysis(self, incident_data: Dict, timeline_data: Optional[Dict]) -> Dict[str, Any]:
        """Timeline-based analysis from a timeline_reconstructor JSON file; plus the author's stated causes."""
        decision_points = self._extract_decision_points(timeline_data)
        missed = self._identify_missed_opportunities(timeline_data)
        response = self._analyze_response_effectiveness(timeline_data)
        causes = self._stated_causes(incident_data, timeline_data)
        causes += self._extract_timeline_root_causes(decision_points, missed, response)
        return {
            "method": "timeline",
            "decision_points": decision_points,
            "missed_opportunities": missed,
            "response_analysis": response,
            "root_causes": causes,
            "confidence": self._evidence_summary(causes)
        }

    def _bow_tie_analysis(self, incident_data: Dict, timeline_data: Optional[Dict]) -> Dict[str, Any]:
        """Bow tie from the author's data: causes are threats, impact text is consequences,
        detection/resolution details and existing_barriers are barriers, action items are the new barriers."""
        causes = self._stated_causes(incident_data, timeline_data)
        threats = [{"threat": c["cause"], "likelihood": c["likelihood"]} for c in causes]
        consequences = [{"consequence": str(incident_data[k]), "source": k}
                        for k in ("customer_impact", "business_impact") if incident_data.get(k)]
        barriers = [{"barrier": str(b), "type": "provided", "effectiveness": "not rated"}
                    for b in (incident_data.get("existing_barriers") or [])]
        det = incident_data.get("detection_details") or {}
        if det.get("alert_source"):
            barriers.append({"barrier": str(det["alert_source"]), "type": "detective", "effectiveness": "fired"})
        res = (incident_data.get("technical_details") or {}).get("resolution_method")
        if res:
            barriers.append({"barrier": str(res), "type": "corrective", "effectiveness": "used"})
        recommended = [{"barrier": a["title"], "type": a.get("type", "unspecified"), "justification": "from the action items"}
                       for a in self._normalize_action_items(incident_data)]
        return {
            "method": "bow_tie",
            "top_event": incident_data.get("description") or incident_data.get("title") or "not provided",
            "threats": threats,
            "consequences": consequences,
            "existing_barriers": barriers,
            "recommended_barriers": recommended,
            "root_causes": causes,
            "confidence": self._evidence_summary(causes)
        }

    def _find_supporting_evidence(self, answer: str, incident_data: Dict, timeline_data: Optional[Dict]) -> List[str]:
        """Quote timeline events / metadata that share distinctive words with a stated cause."""
        words = {w for w in re.findall(r"[a-z0-9_.-]{5,}", answer.lower())}
        if not words:
            return []
        evidence = []
        if timeline_data and isinstance(timeline_data.get("timeline"), dict):
            for event in timeline_data["timeline"].get("events", []):
                msg = str(event.get("message", ""))
                if len(words & set(re.findall(r"[a-z0-9_.-]{5,}", msg.lower()))) >= 2:
                    evidence.append(f"Timeline event: {msg}")
        for key, value in (incident_data.get("metadata") or {}).items():
            if isinstance(value, str) and len(words & set(re.findall(r"[a-z0-9_.-]{5,}", value.lower()))) >= 2:
                evidence.append(f"Incident metadata: {key} = {value}")
        return evidence[:3]



    def _categorize_root_cause(self, cause: str) -> str:
        """Keyword heuristic category (People, Process, Technology, Environment) when the author gave none."""
        cause_lower = cause.lower()
        if any(k in cause_lower for k in ["process", "procedure", "review", "change management", "testing", "canary", "runbook"]):
            return "Process"
        if any(k in cause_lower for k in ["training", "knowledge", "skill", "experience", "fatigue"]):
            return "People"
        if any(k in cause_lower for k in ["network", "infrastructure", "dependency", "third-party", "provider", "region"]):
            return "Environment"
        if any(k in cause_lower for k in ["system", "architecture", "code", "configuration", "query", "database", "pool", "deploy", "monitor", "alert"]):
            return "Technology"
        return "Unknown"







    def _has_delayed_response(self, timeline_data: Dict) -> bool:
        gaps = (timeline_data or {}).get("gap_analysis", {}).get("gaps", [])
        return any(gap.get("type") == "phase_transition" for gap in gaps)

    def _extract_decision_points(self, timeline_data: Dict) -> List[Dict]:
        """Extract key decision points from timeline."""
        decision_points = []
        
        if "timeline" in timeline_data and "phases" in timeline_data["timeline"]:
            phases = timeline_data["timeline"]["phases"]
            
            for i, phase in enumerate(phases):
                if phase["name"] in ["escalation", "mitigation"]:
                    decision_points.append({
                        "timestamp": phase["start_time"],
                        "decision": f"Initiated {phase['name']} phase",
                        "phase": phase["name"],
                        "duration": phase["duration_minutes"]
                    })
        
        return decision_points
    
    def _identify_missed_opportunities(self, timeline_data: Dict) -> List[Dict]:
        """Identify missed opportunities from gap analysis."""
        missed_opportunities = []
        
        if "gap_analysis" in timeline_data:
            gaps = timeline_data["gap_analysis"].get("gaps", [])
            
            for gap in gaps:
                if gap.get("severity") == "critical":
                    missed_opportunities.append({
                        "opportunity": f"Earlier {gap['type'].replace('_', ' ')}",
                        "gap_minutes": gap["gap_minutes"],
                        "potential_impact": "Could have reduced incident duration"
                    })
        
        return missed_opportunities
    
    def _analyze_response_effectiveness(self, timeline_data: Dict) -> Dict[str, Any]:
        """Compare response times with internal heuristic targets (30 min to mitigate, 120 min to resolve)."""
        eff = {"overall_rating": "unknown", "strengths": [], "weaknesses": [], "metrics": {}, "targets": "internal heuristic: 30 min to mitigation, 120 min to resolution"}
        dm = (timeline_data or {}).get("metrics", {}).get("duration_metrics", {})
        ttm, ttr = dm.get("time_to_mitigation_minutes"), dm.get("time_to_resolution_minutes")
        for label, val, target in (("mitigation", ttm, 30), ("resolution", ttr, 120)):
            if val is None:
                eff["weaknesses"].append(f"No {label} phase found in the timeline, so time to {label} cannot be judged")
            elif val <= target:
                eff["strengths"].append(f"{label.title()} began/completed {val} min after the first event (target {target})")
            else:
                eff["weaknesses"].append(f"Slow {label}: {val} min after the first event (target {target})")
        eff["metrics"] = {"time_to_mitigation": ttm, "time_to_resolution": ttr}
        s_n, w_n = len(eff["strengths"]), len(eff["weaknesses"])
        eff["overall_rating"] = "effective" if s_n > w_n else "needs_improvement" if w_n > s_n else "mixed"
        return eff

    def _extract_timeline_root_causes(self, decision_points: List, missed_opportunities: List,
                                    response_analysis: Dict) -> List[Dict]:
        """Response-side causes that the timeline data itself shows (numbers quoted)."""
        out = []
        for m in missed_opportunities:
            out.append({"cause": f"Delayed response: {m['opportunity']} ({m['gap_minutes']} min gap)", "kind": "timeline",
                        "category": "Process", "category_source": "keyword-inferred", "likelihood": "not rated",
                        "evidence": [f"{m['gap_minutes']} minute critical gap in timeline gap_analysis"],
                        "confidence": "evidence cited"})
        for w in response_analysis.get("weaknesses", []):
            out.append({"cause": w, "kind": "timeline", "category": "Process", "category_source": "keyword-inferred",
                        "likelihood": "not rated", "evidence": ["timeline metrics"], "confidence": "evidence cited"})
        return out









    def _generate_lessons_learned(self, incident_data: Dict, timeline_data: Optional[Dict],
                                rca_results: Dict) -> Dict[str, List[str]]:
        """Lessons: the author's own (lessons_learned / lessons_learned_preview), stated causes, critical gaps."""
        lessons = defaultdict(list)
        provided = incident_data.get("lessons_learned") or incident_data.get("lessons_learned_preview") or []
        if isinstance(provided, list):
            for item in provided:
                lessons["lessons_provided"].append(str(item))
        for rc in rca_results.get("root_causes", []):
            if rc.get("kind") in ("root_cause", "contributing_factor"):
                lessons[self._map_to_lessons_category(rc.get("category", "unknown").lower())].append(f"Identified: {rc['cause']}")
        if timeline_data:
            for gap in timeline_data.get("gap_analysis", {}).get("gaps", []):
                if gap.get("severity") == "critical":
                    lessons["response_and_escalation"].append(
                        f"Response time gap: {gap['type'].replace('_', ' ')} took {gap['gap_minutes']} minutes")
        return dict(lessons)

    def _map_to_lessons_category(self, category: str) -> str:
        """Map RCA category to lessons learned category."""
        mapping = {
            "people": "team_and_culture",
            "process": "process_and_procedures", 
            "technology": "technical_systems",
            "environment": "technical_systems",
            "unknown": "process_and_procedures"
        }
        return mapping.get(category, "technical_systems")
    
    @staticmethod
    def _words(text: str) -> set:
        return set(re.findall(r"[a-z0-9_.-]{5,}", text.lower()))

    def _normalize_action_items(self, incident_data: Dict) -> List[Dict]:
        """Action items exactly as supplied (action_items or preliminary_action_items): strings or dicts.
        Missing owner/deadline stay None and are reported as findings."""
        raw = incident_data.get("action_items") or incident_data.get("preliminary_action_items") or []
        items = []
        if not isinstance(raw, list):
            return items
        for r in raw:
            d = r if isinstance(r, dict) else {"title": str(r)}
            title = str(d.get("title") or d.get("description") or "").strip()
            if not title:
                continue
            items.append({
                "title": title, "description": str(d.get("description") or title),
                "type": d.get("type") or self._determine_action_type({"cause": title, "category": ""}),
                "priority": str(d["priority"]).upper() if d.get("priority") else None,
                "timeline": d.get("deadline") or d.get("timeline"),
                "owner": d.get("owner") or None,
                "success_criteria": d.get("success_criteria"),
                "source": "provided"})
        return items

    def _generate_action_items(self, incident_data: Dict, rca_results: Dict,
                             lessons_learned: Dict, draft_missing: bool = False) -> List[Dict]:
        """The author's action items; with draft_missing (--action-items) also a drafted item,
        labelled "suggested", for every stated cause no supplied item mentions."""
        items = self._normalize_action_items(incident_data)
        if draft_missing:
            for rc in rca_results.get("root_causes", []):
                if rc.get("kind") == "timeline":
                    continue
                cw = self._words(rc["cause"])
                if any(len(cw & self._words(i["title"] + " " + i["description"])) >= 2 for i in items):
                    continue
                atype = self._determine_action_type(rc)
                tpl = self.action_item_types[atype]
                items.append({
                    "title": f"Prevent recurrence: {rc['cause'][:90]}",
                    "description": rc["cause"], "type": atype, "priority": tpl["priority"],
                    "timeline": tpl["timeline"], "owner": None,
                    "success_criteria": f"Name the check, alert or guardrail that would have caught: {rc['cause'][:90]}",
                    "source": "suggested", "related_root_cause": rc["cause"]})
        return items

    def _determine_action_type(self, root_cause: Dict) -> str:
        """Action item type from keywords in the text (heuristic)."""
        text = (root_cause.get("cause", "") + " " + root_cause.get("category", "")).lower()
        if any(k in text for k in ["alert", "monitor", "detect"]):
            return "monitoring_alerting"
        if any(k in text for k in ["bug", "error", "failure", "crash", "fix "]):
            return "immediate_fix"
        if any(k in text for k in ["runbook", "document"]):
            return "documentation"
        if any(k in text for k in ["training", "skill"]):
            return "training"
        if any(k in text for k in ["architecture", "redesign"]):
            return "architectural"
        if any(k in text for k in ["process", "procedure", "review", "test", "pipeline", "ci"]):
            return "process_improvement"
        return "process_improvement"

    def _collect_findings(self, info: Dict, rca: Dict, items: List[Dict], drafted: bool) -> List[Dict]:
        """Gaps the author must close, each with the offending value and a fix."""
        F: List[Dict] = []

        def add(where: str, problem: str, fix: str) -> None:
            F.append({"where": where, "problem": problem, "fix": fix})
        for key, fix in (("severity", 'set "severity": "sev1".."sev4"'),
                         ("incident_commander", 'set "incident_commander": "<name>"'),
                         ("customer_impact", 'set "customer_impact" to who was affected and how many'),
                         ("business_impact", 'set "business_impact" (revenue, SLA, support load)')):
            if info.get(key) == "not provided":
                add(key, "not provided", fix)
        if not info.get("start_time"):
            add("start_time", "missing or not ISO 8601", 'set "start_time": "2026-01-31T14:30:00Z"')
        if not info.get("end_time"):
            add("end_time", "missing or not ISO 8601", 'set "end_time": "2026-01-31T15:35:00Z"')
        open_whys = [w["question"] for w in rca.get("why_analysis", []) if not w["answered"]]
        if open_whys:
            add("five_whys", f"{len(open_whys)} of 5 unanswered, e.g. {open_whys[0]!r}",
                'add the answers to "five_whys" (list of strings or {question, answer})')
        if rca.get("method") in ("five_whys", "fishbone", "bow_tie") and len(
                [c for c in rca.get("root_causes", []) if c.get("kind") == "contributing_factor"]) == 0:
            add("contributing_factors", "none provided; only the root cause is analysed",
                'add "contributing_factors": ["<system or process condition>", ...]')
        if not items:
            add("action_items", "none provided", 'add "action_items" with title, owner, priority, deadline (or rerun with --action-items for drafts)')
        for i in items:
            tag = f"action item {i['title'][:60]!r}" + (" [suggested]" if i["source"] == "suggested" else "")
            miss = [(k, f) for k, f in (("owner", '"owner": "<person or team>"'),
                                        ("deadline", '"deadline": "YYYY-MM-DD"'),
                                        ("priority", '"priority": "P0".."P3"'))
                    if not i["timeline" if k == "deadline" else k]]
            if miss:
                add(tag, "missing " + ", ".join(k for k, _ in miss), "set " + ", ".join(f for _, f in miss))
        if not drafted:
            for rc in rca.get("root_causes", []):
                if rc.get("kind") == "timeline":
                    continue
                cw = self._words(rc["cause"])
                if not any(len(cw & self._words(i["title"] + " " + i["description"])) >= 2 for i in items):
                    add("action_items", f"no item mentions the stated cause: {rc['cause'][:80]!r}",
                        "add an item for it, or rerun with --action-items to draft one")
        return F

    def _create_timeline_section(self, timeline_data: Optional[Dict], severity: str) -> str:
        """Create timeline section for PIR document."""
        if not timeline_data:
            return "No timeline provided (pass --timeline <timeline_reconstructor JSON>)."
        
        timeline_content = []
        
        if "timeline" in timeline_data and "phases" in timeline_data["timeline"]:
            timeline_content.append("### Phase Timeline")
            timeline_content.append("")
            
            phases = timeline_data["timeline"]["phases"]
            for phase in phases:
                timeline_content.append(f"**{phase['name'].title()} Phase**")
                timeline_content.append(f"- Start: {phase['start_time']}")
                timeline_content.append(f"- Duration: {phase['duration_minutes']} minutes")
                timeline_content.append(f"- Events: {phase['event_count']}")
                timeline_content.append("")
        
        if "metrics" in timeline_data:
            metrics = timeline_data["metrics"]
            duration_metrics = metrics.get("duration_metrics", {})
            
            timeline_content.append("### Key Metrics")
            timeline_content.append("")
            def mins(k):
                v = duration_metrics.get(k)
                return "not detected in timeline" if v is None else f"{v} minutes"
            timeline_content.append(f"- Total Duration: {mins('total_duration_minutes')}")
            timeline_content.append(f"- Time to Mitigation: {mins('time_to_mitigation_minutes')}")
            timeline_content.append(f"- Time to Resolution: {mins('time_to_resolution_minutes')}")
            timeline_content.append("")
        
        return "\n".join(timeline_content)
    
    def _generate_document_sections(self, incident_info: Dict, rca_results: Dict, 
                                  lessons_learned: Dict, action_items: List[Dict], 
                                  timeline_section: str) -> Dict[str, str]:
        """Generate all document sections for PIR template."""
        sections = {}
        
        # Basic information
        sections["incident_title"] = incident_info["title"]
        sections["incident_id"] = incident_info["incident_id"]
        sections["incident_date"] = incident_info["start_time"].strftime("%Y-%m-%d %H:%M:%S UTC") if incident_info["start_time"] else "not provided"
        sections["duration"] = incident_info["duration"]
        sections["severity"] = incident_info["severity"].upper()
        sections["status"] = incident_info["status"].title()
        sections["incident_commander"] = incident_info["incident_commander"]
        sections["responders"] = ", ".join(incident_info["responders"]) if incident_info["responders"] else "not provided"
        sections["generation_date"] = datetime.now().strftime("%Y-%m-%d")
        
        # Impact sections
        sections["customer_impact"] = incident_info["customer_impact"]
        sections["business_impact"] = incident_info["business_impact"]
        
        # Executive summary
        sections["executive_summary"] = self._create_executive_summary(incident_info, rca_results)
        
        # Timeline
        sections["timeline_section"] = timeline_section
        
        # RCA section
        sections["rca_section"] = self._create_rca_section(rca_results)
        
        # What went well/wrong
        sections["what_went_well"] = self._create_what_went_well_section(incident_info, rca_results)
        sections["what_went_wrong"] = self._create_what_went_wrong_section(rca_results, lessons_learned)
        
        # Lessons learned
        sections["lessons_learned"] = self._create_lessons_learned_section(lessons_learned)
        
        # Action items
        sections["action_items"] = self._create_action_items_section(action_items)
        
        # Prevention and appendix
        sections["prevention_measures"] = self._create_prevention_section(rca_results, action_items)
        sections["appendix_section"] = self._create_appendix_section(incident_info)
        
        return sections
    
    def _create_executive_summary(self, incident_info: Dict, rca_results: Dict) -> str:
        """Create executive summary section."""
        summary_parts = []
        
        # Incident description
        services = ", ".join(incident_info.get("affected_services") or []) or "our services"
        when = incident_info['start_time'].strftime('%B %d, %Y') if incident_info['start_time'] else None
        sev = incident_info['severity'].upper() + " " if incident_info['severity'] != "not provided" else ""
        summary_parts.append(f"{'On ' + when + ', we' if when else 'We'} experienced a {sev}incident affecting {services}.")
        
        # Duration and impact
        summary_parts.append(f"Duration: {incident_info['duration']}. Customer impact: {incident_info['customer_impact']}")
        
        # Root cause summary
        root_causes = rca_results.get("root_causes", [])
        if root_causes:
            primary_cause = root_causes[0]["cause"]
            summary_parts.append(f"Root cause as stated: {primary_cause}")
        summary_parts.append(f"Status: {incident_info['status']}.")
        
        return " ".join(summary_parts)
    
    def _create_rca_section(self, rca_results: Dict) -> str:
        """Create RCA section content."""
        rca_content = []
        
        method = rca_results.get("method", "unknown")
        rca_content.append(f"### Analysis Method: {self.rca_frameworks.get(method, {}).get('name', method)}")
        rca_content.append("")
        
        if method == "five_whys" and "why_analysis" in rca_results:
            rca_content.append("#### Why Analysis")
            rca_content.append("")
            
            for i, why in enumerate(rca_results["why_analysis"], 1):
                rca_content.append(f"**Why {i}:** {why['question']}")
                rca_content.append(f"**Answer:** {why['answer']}")
                if why["evidence"]:
                    rca_content.append(f"**Evidence:** {', '.join(why['evidence'])}")
                rca_content.append("")
        
        elif method == "fishbone" and "categories" in rca_results:
            rca_content.append("#### Contributing Factor Analysis")
            rca_content.append("")
            
            for category, data in rca_results["categories"].items():
                if data["factors"]:
                    rca_content.append(f"**{category}:**")
                    for factor in data["factors"]:
                        rca_content.append(f"- {factor['factor']} (likelihood: {factor.get('likelihood', 'not rated')})")
                    rca_content.append("")
            if rca_results.get("uncategorised"):
                rca_content.append("**Uncategorised:** " + "; ".join(rca_results["uncategorised"]))
                rca_content.append("")
        
        elif method == "bow_tie":
            top = rca_results.get("top_event")
            rca_content += [f"**Top event:** {top}", ""]
            for title, key, field in (("Threats", "threats", "threat"), ("Consequences", "consequences", "consequence"),
                                      ("Existing barriers", "existing_barriers", "barrier"),
                                      ("Barriers from the action items", "recommended_barriers", "barrier")):
                rows = rca_results.get(key, [])
                rca_content.append(f"**{title}:** " + ("none provided" if not rows else ""))
                rca_content += [f"- {r[field]}" for r in rows]
                rca_content.append("")
        elif method == "timeline":
            ra = rca_results.get("response_analysis", {})
            rca_content += ["#### Response Analysis", "", f"Rating: {ra.get('overall_rating')} (targets: {ra.get('targets')})", ""]
            rca_content += [f"- Strength: {x}" for x in ra.get("strengths", [])]
            rca_content += [f"- Weakness: {x}" for x in ra.get("weaknesses", [])]
            rca_content.append("")
        
        # Root causes summary
        root_causes = rca_results.get("root_causes", [])
        if root_causes:
            rca_content.append("#### Identified Root Causes")
            rca_content.append("")
            
            for i, cause in enumerate(root_causes, 1):
                rca_content.append(f"{i}. **{cause['cause']}**")
                rca_content.append(f"   - Category: {cause.get('category', 'Unknown')} ({cause.get('category_source', 'provided')})")
                rca_content.append(f"   - Support: {cause.get('confidence', 'n/a')}")
                if cause.get("evidence"):
                    ev = cause["evidence"]
                    rca_content.append(f"   - Evidence: {'; '.join(ev) if isinstance(ev, list) else ev}")
                rca_content.append("")
        
        return "\n".join(rca_content)
    
    def _create_what_went_well_section(self, incident_info: Dict, rca_results: Dict) -> str:
        """Create what went well section."""
        positives = []
        
        # Only what the input shows
        if incident_info["status"] == "resolved":
            positives.append("Incident status is resolved")
        if incident_info["incident_commander"] != "not provided":
            positives.append(f"Incident commander named: {incident_info['incident_commander']}")
        n = len(incident_info.get("responders", []))
        if n > 1:
            positives.append(f"{n} responders are listed")
        for s_ in rca_results.get("response_analysis", {}).get("strengths", []):
            positives.append(s_)
        if not positives:
            positives.append("not provided (add what worked, e.g. rollback time)")
        
        return "\n".join([f"- {positive}" for positive in positives])
    
    def _create_what_went_wrong_section(self, rca_results: Dict, lessons_learned: Dict) -> str:
        """Create what went wrong section."""
        issues = []
        
        # Issues from RCA
        root_causes = rca_results.get("root_causes", [])
        for cause in root_causes[:3]:  # Show top 3
            issues.append(cause["cause"])
        
        # Issues from lessons learned
        for category, lessons in lessons_learned.items():
            if lessons:
                issues.append(f"{category.replace('_', ' ').title()}: {lessons[0]}")
        
        if not issues:
            issues.append("not provided")
        
        return "\n".join([f"- {issue}" for issue in issues])
    
    def _create_lessons_learned_section(self, lessons_learned: Dict) -> str:
        """Create lessons learned section."""
        content = []
        
        for category, lessons in lessons_learned.items():
            if lessons:
                content.append(f"### {category.replace('_', ' ').title()}")
                content.append("")
                
                for lesson in lessons:
                    content.append(f"- {lesson}")
                
                content.append("")
        
        if not content:
            content.append("Lessons learned to be documented following detailed analysis.")
        
        return "\n".join(content)
    
    def _create_action_items_section(self, action_items: List[Dict]) -> str:
        """Create action items section."""
        if not action_items:
            return "No action items provided."
        
        content = []
        
        # Group by priority
        priority_groups = defaultdict(list)
        for item in action_items:
            priority_groups[item.get("priority") or "UNPRIORITISED"].append(item)
        
        for priority in ["P0", "P1", "P2", "P3", "UNPRIORITISED"]:
            items = priority_groups.get(priority, [])
            if items:
                content.append(f"### {priority} - {self._get_priority_description(priority)}")
                content.append("")
                
                for item in items:
                    content.append(f"**{item['title']}**" + (" _(suggested draft)_" if item.get("source") == "suggested" else ""))
                    content.append(f"- Owner: {item.get('owner') or 'NOT ASSIGNED'}")
                    content.append(f"- Deadline/timeline: {item.get('timeline') or 'NOT SET'}")
                    content.append(f"- Success Criteria: {item.get('success_criteria') or 'not provided'}")
                    content.append("")
        
        return "\n".join(content)
    
    def _get_priority_description(self, priority: str) -> str:
        """Get human-readable priority description."""
        descriptions = {
            "P0": "Critical - Immediate Action Required",
            "P1": "High Priority - Complete Within 1-2 Weeks", 
            "P2": "Medium Priority - Complete Within 1 Month",
            "P3": "Low Priority - Complete When Capacity Allows"
        }
        return descriptions.get(priority, "No priority set")
    
    def _create_prevention_section(self, rca_results: Dict, action_items: List[Dict]) -> str:
        """Create prevention and follow-up section."""
        content = []
        
        content.append("### Prevention Measures")
        content.append("")
        content.append("Based on the root cause analysis, the following preventive measures have been identified:")
        content.append("")
        
        # Extract prevention-focused action items
        prevention_items = [item for item in action_items if "prevent" in item.get("description", "").lower()]
        
        if prevention_items:
            for item in prevention_items:
                content.append(f"- {item['title']}: {item.get('description', '')}")
        else:
            content.append("- Implement comprehensive testing for similar scenarios")
            content.append("- Improve monitoring and alerting coverage")  
            content.append("- Enhance error handling and resilience patterns")
        
        content.append("")
        content.append("### Follow-up Schedule")
        content.append("")
        content.append("- 1 week: Review action item progress")
        content.append("- 1 month: Evaluate effectiveness of implemented changes")
        content.append("- 3 months: Conduct follow-up assessment and update preventive measures")
        
        return "\n".join(content)
    
    def _create_appendix_section(self, incident_info: Dict) -> str:
        """Create appendix section."""
        content = []
        
        content.append("### Additional Information")
        content.append("")
        content.append(f"- Incident ID: {incident_info['incident_id']}")
        content.append(f"- Severity Classification: {incident_info['severity'].upper()}")
        
        if incident_info.get("affected_services"):
            content.append(f"- Affected Services: {', '.join(incident_info['affected_services'])}")
        
        content.append("")
        content.append("### References")
        content.append("")
        content.append("- Incident tracking ticket: [add link]")
        content.append("- Monitoring dashboards: [add link]")
        content.append("- Communication thread: [add link]")
        
        return "\n".join(content)
    
    def _generate_metadata(self, incident_info: Dict, rca_results: Dict, action_items: List[Dict]) -> Dict[str, Any]:
        """PIR metadata. Counts only; no completeness score (it could not tell a thin review from a full one)."""
        return {
            "pir_id": f"PIR-{incident_info['incident_id']}",
            "incident_severity": incident_info["severity"],
            "rca_method": rca_results.get("method", "unknown"),
            "rca_support": rca_results.get("confidence", "unknown"),
            "total_action_items": len(action_items),
            "critical_action_items": len([i for i in action_items if i.get("priority") == "P0"]),
            "items_without_owner": len([i for i in action_items if not i.get("owner")]),
            "categories_affected": sorted(set(str(i.get("type", "unknown")) for i in action_items)),
        }





def format_json_output(result: Dict) -> str:
    """Format result as pretty JSON."""
    return json.dumps(result, indent=2, ensure_ascii=False, default=str)


def format_markdown_output(result: Dict) -> str:
    """Format result as Markdown PIR document."""
    return result.get("pir_document", "Error: No PIR document generated")


def format_text_output(result: Dict) -> str:
    """Format result as a human-readable summary ending in the verdict line."""
    metadata = result.get("metadata", {})
    info = result.get("incident_info", {})
    rca = result.get("rca_results", {})
    items = result.get("action_items", [])
    out = ["=" * 60, "POST-INCIDENT REVIEW SUMMARY", "=" * 60, "",
           "INCIDENT:",
           f"  PIR ID: {metadata.get('pir_id')}",
           f"  Severity: {str(info.get('severity')).upper()}",
           f"  Duration: {info.get('duration')}",
           f"  Status: {str(info.get('status')).title()}", "",
           "ROOT CAUSE ANALYSIS:",
           f"  Method: {rca.get('method')}",
           f"  Support: {rca.get('confidence')}"]
    for i, c in enumerate(rca.get("root_causes", [])[:5], 1):
        out.append(f"    {i}. [{c.get('category')}] {c.get('cause')}")
    out += ["", "ACTION ITEMS:",
            f"  Total: {len(items)}   P0: {metadata.get('critical_action_items', 0)}   "
            f"Without owner: {metadata.get('items_without_owner', 0)}"]
    for i in items[:5]:
        out.append(f"    - {i.get('title')} (owner: {i.get('owner') or 'NOT ASSIGNED'}, "
                   f"priority: {i.get('priority') or 'none'}, {i.get('source')})")
    out.append("")
    findings = result.get("findings", [])
    if findings:
        out.append("FINDINGS:")
        for n, f in enumerate(findings, 1):
            out.append(f"  {n}. {f['where']}: {f['problem']}")
            out.append(f"     Fix: {f['fix']}")
        out.append("")
    out += ["=" * 60, result.get("verdict", "")]
    return "\n".join(out)


def main():
    """Main function with argument parsing and execution."""
    parser = argparse.ArgumentParser(
        description="Generate a Post-Incident Review from your incident data: organises the root cause, "
                    "contributing factors, five_whys and action items you supply (it does not invent causes). "
                    "Exit codes: 0 no gaps, 1 gaps listed as findings (missing owners, deadlines, answers), "
                    "2 unusable input.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python pir_generator.py --incident incident.json --output pir.md
  python pir_generator.py --incident incident.json --rca-method fishbone
  cat incident.json | python pir_generator.py --format markdown
  
Incident JSON format:
  {
    "incident_id": "INC-2024-001",
    "title": "Database performance degradation",
    "description": "Users experiencing slow response times",
    "severity": "sev2",
    "start_time": "2024-01-01T12:00:00Z",
    "end_time": "2024-01-01T14:30:00Z",
    "customer_impact": "50% of users affected by slow page loads",
    "business_impact": "Moderate user experience degradation",
    "incident_commander": "Alice Smith",
    "responders": ["Bob Jones", "Carol Johnson"]
  }
        """
    )
    
    parser.add_argument(
        "--incident", "-i",
        help="Incident data file (JSON) or '-' for stdin"
    )
    
    parser.add_argument(
        "--timeline", "-t",
        help="Timeline reconstruction file (JSON)"
    )
    
    parser.add_argument(
        "--output", "-o",
        help="Output file path (default: stdout)"
    )
    
    parser.add_argument(
        "--format", "-f",
        choices=["json", "markdown", "text"],
        default="markdown",
        help="Output format (default: markdown)"
    )
    parser.add_argument("--json", dest="format", action="store_const", const="json",
                        help="Alias for --format json")
    
    parser.add_argument(
        "--rca-method",
        choices=["five_whys", "fishbone", "timeline", "bow_tie"],
        default="five_whys",
        help="Root cause analysis method (default: five_whys)"
    )
    
    parser.add_argument(
        "--template-type",
        choices=["comprehensive", "standard", "brief"],
        default="comprehensive",
        help="PIR template type (default: comprehensive)"
    )
    
    parser.add_argument(
        "--action-items",
        action="store_true",
        help="Also draft one action item (labelled 'suggested', no owner) for each stated cause that no "
             "supplied action item mentions"
    )
    parser.add_argument("incident_file", nargs="?", default=None,
                        help="Incident JSON (same as --incident)")
    parser.add_argument("--input", dest="incident", help=argparse.SUPPRESS)

    args = parser.parse_args()
    if args.incident_file and not args.incident:
        args.incident = args.incident_file

    generator = PIRGenerator()

    def fail(msg: str) -> None:
        print(f"Error: {msg}", file=sys.stderr)
        sys.exit(2)

    try:
        if args.incident == "-" or (not args.incident and not sys.stdin.isatty()):
            input_text = sys.stdin.read().strip()
            if not input_text:
                fail("no incident data on stdin")
            incident_data = json.loads(input_text)
        elif args.incident:
            with open(args.incident, 'r') as f:
                incident_data = json.load(f)
        else:
            fail("no incident data. Pass a file (--incident FILE) or pipe JSON on stdin.")

        timeline_data = None
        if args.timeline:
            with open(args.timeline, 'r') as f:
                timeline_data = json.load(f)
            if not isinstance(timeline_data, dict) or not isinstance(timeline_data.get("timeline"), dict):
                fail("--timeline must be the JSON output of timeline_reconstructor.py (an object with 'timeline')")

        if not isinstance(incident_data, dict):
            fail("incident data must be a JSON object")
        if not incident_data.get("description") and not incident_data.get("title"):
            fail("incident data must contain 'description' or 'title'")
        has_cause = bool(incident_data.get("root_cause")
                         or (incident_data.get("technical_details") or {}).get("root_cause")
                         or incident_data.get("contributing_factors") or incident_data.get("five_whys"))
        if args.rca_method == "timeline":
            if timeline_data is None:
                fail("--rca-method timeline needs --timeline <timeline_reconstructor JSON>")
        elif not has_cause:
            fail("no cause data: add 'root_cause' (or technical_details.root_cause), 'contributing_factors' "
                 "or 'five_whys'. The RCA methods organise your causes; they do not invent them.")

        result = generator.generate_pir(
            incident_data=incident_data,
            timeline_data=timeline_data,
            rca_method=args.rca_method,
            template_type=args.template_type,
            draft_missing=args.action_items,
        )

        if args.format == "json":
            output = format_json_output(result)
        elif args.format == "markdown":
            output = format_markdown_output(result)
            if result["findings"]:
                output += "\n\n## Findings\n\n" + "\n".join(
                    f"{n}. **{f['where']}**: {f['problem']}. Fix: {f['fix']}"
                    for n, f in enumerate(result["findings"], 1))
            output += "\n\n" + result["verdict"]
        else:
            output = format_text_output(result)

        if args.output:
            with open(args.output, 'w') as f:
                f.write(output)
                f.write('\n')
            print(f"Wrote {args.output} ({result['verdict']})")
        else:
            print(output)
        sys.exit(0 if not result["findings"] else 1)

    except SystemExit:
        raise
    except FileNotFoundError as e:
        fail(f"file not found - {e}")
    except json.JSONDecodeError as e:
        fail(f"invalid JSON - {e}")
    except Exception as e:
        fail(f"{type(e).__name__}: {e}")


if __name__ == "__main__":
    main()