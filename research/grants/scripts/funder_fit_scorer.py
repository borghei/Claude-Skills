#!/usr/bin/env python3
"""funder_fit_scorer.py - score funder fit across 7 dimensions before writing.

Reads a JSON file of the user's own fit judgments (funder, topic, alignment
levels, acceptance rate). The score summarizes those judgments; it does not
check them against the funder. Missing required fields are reported, never
defaulted.

Usage:
    python3 funder_fit_scorer.py funder_fit.json
    python3 funder_fit_scorer.py --input funder_fit.json --format json

Exit codes: 0 fit is good or strong, 1 fit is marginal/poor or topic out of
scope, 2 unusable input (missing, unreadable, not JSON, missing fields).

Required fields: funder, topic_in_scope (true/false), mechanism_alignment,
stage_alignment, geo_alignment, team_profile_alignment, budget_envelope_match
(high|medium|low|none), estimated_acceptance_rate_pct (0-100).
Optional: program, project, topic_in_active_rfp, pi_track_record
(strong|moderate|weak|none), prior_funding_from_this_funder.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

LEVELS = ("high", "medium", "low", "none")
LEVEL_FIELDS = ["mechanism_alignment", "stage_alignment", "geo_alignment",
                "team_profile_alignment", "budget_envelope_match"]
PI_LEVELS = ("strong", "moderate", "weak", "none")
POINTS = {"high": 15, "medium": 10, "low": 4, "none": 0}
GEO_POINTS = {"high": 10, "medium": 7, "low": 3, "none": 0}
# Internal heuristic weights (maxima sum to 100); not a funder-published rubric.
MAXES = {"topic": 20, "mechanism": 15, "stage": 15, "geography": 10,
         "team": 20, "budget": 15, "competition": 5}
FIXES = {
    "mechanism_alignment": "Read the program's description of funded work types; if yours is a different kind (research vs services vs scale-up), pick another program or reframe the aims.",
    "stage_alignment": "Compare your project stage with the last 3 awards the funder lists; adjust scope or choose a program for your stage.",
    "geo_alignment": "Check the eligibility text for your region; if ineligible, add an eligible lead partner or drop this funder.",
    "team_profile_alignment": "Add a co-investigator or partner who matches the funder's stated applicant profile.",
    "budget_envelope_match": "Resize the request toward the funder's typical award (see its award database) or split the scope.",
}


class InputError(Exception):
    pass


def validate(state: Any) -> dict[str, Any]:
    if not isinstance(state, dict) or not state:
        raise InputError("input must be a non-empty JSON object")
    missing = [k for k in ["funder", "topic_in_scope", "estimated_acceptance_rate_pct"] + LEVEL_FIELDS
               if state.get(k) in (None, "")]
    if missing:
        raise InputError("missing required field(s): " + ", ".join(missing))
    s = dict(state)
    if not isinstance(s["funder"], str):
        raise InputError("funder must be a string")
    for k in ("topic_in_scope", "topic_in_active_rfp", "prior_funding_from_this_funder"):
        if s.get(k) is not None and not isinstance(s[k], bool):
            raise InputError(f"{k}: {s[k]!r} must be true or false")
    for k in LEVEL_FIELDS + ["pi_track_record"]:
        v = s.get(k)
        if v is None or v == "":
            continue
        allowed = PI_LEVELS if k == "pi_track_record" else LEVELS
        if not isinstance(v, str) or v.strip().lower() not in allowed:
            raise InputError(f"{k}: {v!r} is not one of {', '.join(allowed)}")
        s[k] = v.strip().lower()
    try:
        rate = float(str(s["estimated_acceptance_rate_pct"]).strip().rstrip("%"))
    except ValueError:
        raise InputError(f"estimated_acceptance_rate_pct: {s['estimated_acceptance_rate_pct']!r} is not a number") from None
    if not 0 <= rate <= 100:
        raise InputError(f"estimated_acceptance_rate_pct: {rate:g} is outside 0-100")
    s["estimated_acceptance_rate_pct"] = rate
    return s


def assess(s: dict[str, Any]) -> dict[str, Any]:
    dims: list[dict[str, Any]] = []
    findings: list[dict[str, str]] = []

    def add(name, key, score, note):
        dims.append({"dimension": name, "score": score, "max": MAXES[key], "note": note})

    # topic (gate)
    if not s["topic_in_scope"]:
        add("topic alignment", "topic", 0, "topic_in_scope = false")
        findings.append({"dimension": "topic alignment", "input": "topic_in_scope: false",
                         "fix": "Skip this funder, or reframe the project into a topic the program lists as in scope."})
    elif s.get("topic_in_active_rfp") is True:
        add("topic alignment", "topic", 20, "in scope and matches an active RFP")
    elif s.get("topic_in_active_rfp") is False:
        add("topic alignment", "topic", 12, "in scope but not in an active RFP")
        findings.append({"dimension": "topic alignment", "input": "topic_in_active_rfp: false",
                         "fix": "Wait for a call that names the topic, or email the program officer to ask whether an unsolicited application is accepted."})
    else:
        add("topic alignment", "topic", 12, "in scope; active-RFP match not stated (scored as not matched)")
        findings.append({"dimension": "topic alignment", "input": "topic_in_active_rfp: (missing)",
                         "fix": "Set topic_in_active_rfp to true or false after reading the current call."})
    for field, key, label in [("mechanism_alignment", "mechanism", "mechanism alignment"),
                              ("stage_alignment", "stage", "stage alignment"),
                              ("geo_alignment", "geography", "geographic alignment"),
                              ("budget_envelope_match", "budget", "budget envelope match")]:
        v = s[field]
        pts = (GEO_POINTS if key == "geography" else POINTS)[v]
        add(label, key, pts, f"{field} = {v}")
        if v in ("low", "none"):
            findings.append({"dimension": label, "input": f"{field}: {v}", "fix": FIXES[field]})
    # team
    v = s["team_profile_alignment"]
    pts = POINTS[v]
    notes = [f"team_profile_alignment = {v}"]
    pi = s.get("pi_track_record")
    if pi is None:
        notes.append("pi_track_record not stated (no bonus)")
    else:
        pts += {"strong": 10, "moderate": 5, "weak": 0, "none": 0}[pi]
        notes.append(f"pi_track_record = {pi}")
        if pi in ("weak", "none"):
            findings.append({"dimension": "team alignment", "input": f"pi_track_record: {pi}",
                             "fix": "Add a co-PI or mentor with funded work in this funder's area, or apply to a smaller early-career mechanism first."})
    if s.get("prior_funding_from_this_funder") is True:
        pts += 5
        notes.append("prior funding from this funder")
    if v in ("low", "none"):
        findings.append({"dimension": "team alignment", "input": f"team_profile_alignment: {v}", "fix": FIXES["team_profile_alignment"]})
    add("team alignment", "team", min(20, pts), "; ".join(notes))
    # competition: internal heuristic bands
    r = s["estimated_acceptance_rate_pct"]
    pts, band = (5, "favorable") if r >= 30 else (3, "typical") if r >= 15 else (2, "competitive") if r >= 8 else (1, "very competitive")
    add("competitive density", "competition", pts, f"acceptance {r:g}% ({band}; heuristic bands 30/15/8)")
    if r < 8:
        findings.append({"dimension": "competitive density", "input": f"estimated_acceptance_rate_pct: {r:g}",
                         "fix": "Plan a resubmission cycle and a backup funder; confirm the rate in the funder's published statistics."})

    total = sum(d["score"] for d in dims)
    mx = sum(d["max"] for d in dims)
    pct = round(total / mx * 100, 1)
    if not s["topic_in_scope"]:
        rec = "SKIP: topic not in funder scope"
    elif pct >= 80:
        rec = "STRONG FIT: proceed with high priority"
    elif pct >= 65:
        rec = "GOOD FIT: proceed; address weakest dimensions"
    elif pct >= 50:
        rec = "MARGINAL FIT: consider an alternative funder first"
    else:
        rec = "POOR FIT: find a better-aligned funder"
    order = sorted(dims, key=lambda d: d["score"] / d["max"])
    actions = [f"Raise {d['dimension']} ({d['score']}/{d['max']}): {d['note']}" for d in order[:3] if d["score"] < d["max"]]
    return {"funder": s["funder"], "program": s.get("program", ""), "project": s.get("project", ""),
            "read": {"fields_used": len(dims), "note": "scores summarize user-entered judgments"},
            "total_score": total, "max_score": mx, "fit_pct": pct, "recommendation": rec,
            "exit_code": 0 if pct >= 65 and s["topic_in_scope"] else 1,
            "dimensions": dims, "findings": findings, "next_actions": actions}


def render_text(r: dict[str, Any]) -> str:
    L = [f"# Funder fit: {r['funder']} {r['program']}".rstrip()]
    if r["project"]:
        L.append(f"Project: {r['project']}")
    L.append(f"Score: {r['total_score']}/{r['max_score']} ({r['fit_pct']}%), from user-entered judgments")
    L.append("")
    L.append("| Dimension | Score | Max | Basis |")
    L.append("|---|---|---|---|")
    for d in r["dimensions"]:
        L.append(f"| {d['dimension']} | {d['score']} | {d['max']} | {d['note']} |")
    if r["findings"]:
        L.append("\nFindings:")
        for f in r["findings"]:
            L.append(f"- {f['dimension']} [{f['input']}] -> {f['fix']}")
    if r["next_actions"]:
        L.append("\nNext actions:")
        for i, a in enumerate(r["next_actions"], 1):
            L.append(f"{i}. {a}")
    L.append(f"\n{'PASS' if r['exit_code'] == 0 else 'FIX'}: {r['recommendation']}")
    return "\n".join(L)


def main() -> int:
    p = argparse.ArgumentParser(description="Score funder fit across 7 dimensions", epilog=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("path", nargs="?", help="JSON file of funder + project + team judgments")
    p.add_argument("--input", dest="input_opt", help="same as the positional path")
    p.add_argument("--format", choices=["text", "json", "markdown"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write to file instead of stdout")
    a = p.parse_args()
    path = a.input_opt or a.path
    if not path:
        print("error: no input file given", file=sys.stderr)
        return 2
    try:
        state = validate(json.loads(Path(path).read_text(encoding="utf-8")))
    except OSError as e:
        print(f"error: cannot read input: {e}", file=sys.stderr)
        return 2
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        print(f"error: input is not valid JSON: {e}", file=sys.stderr)
        return 2
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    r = assess(state)
    out = json.dumps(r, indent=2) if (a.json or a.format == "json") else render_text(r)
    if a.output:
        Path(a.output).write_text(out, encoding="utf-8")
        print(f"wrote {a.output}", file=sys.stderr)
    else:
        print(out)
    return r["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
