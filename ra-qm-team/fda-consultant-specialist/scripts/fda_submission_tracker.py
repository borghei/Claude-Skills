#!/usr/bin/env python3
"""FDA submission tracker for 510(k), De Novo and PMA.

Reads `fda_submission.json` (or regulatory/fda_submission.json, .fda/submission.json)
from the project folder, compares the milestone dates you recorded with FDA review
goals, and checks that the core submission documents exist. Nothing is assumed: a
missing config, submission type or date is an error, not a default.

Usage:
    python3 fda_submission_tracker.py <project_dir> [--type de_novo] [--as-of YYYY-MM-DD] [--format text|json]
    python3 fda_submission_tracker.py <project_dir> --init --type 510k_traditional

Exit codes: 0 on track with documents present, 1 findings, 2 unusable input.
"""

import argparse
import json
import sys
from datetime import date, datetime, timedelta

from fda_common import (DOC_EXTS, InputError, emit, fail, iter_files, name_matches,
                        resolve_dir, verdict_line)

# Review goals in FDA days (clock stops while FDA waits for your Additional Information
# response). Source: MDUFA V performance goals, FY2023-2027 (FDA, 2022): 510(k) Traditional
# and Abbreviated 90 FDA days, Special 30, De Novo 150, PMA original 180. The 180-day AI
# response window is from FDA's 510(k) program guidance (2014); confirm against your letter.
FDA_TIMELINES = {
    "510k_traditional": {"total_goal": 90, "ai_response": 180},
    "510k_special": {"total_goal": 30, "ai_response": 180},
    "510k_abbreviated": {"total_goal": 90, "ai_response": 180},
    "de_novo": {"total_goal": 150, "ai_response": 180},
    "pma": {"total_goal": 180, "ai_response": 180},
    "pma_supplement": {"total_goal": 180, "ai_response": 180},
}
TYPE_ALIASES = {"510k": "510k_traditional"}

# Submission milestones by type
MILESTONES = {
    "510k": [
        {"id": "predicate_identified", "name": "Predicate Device Identified", "phase": "planning"},
        {"id": "testing_complete", "name": "Performance Testing Complete", "phase": "preparation"},
        {"id": "documentation_complete", "name": "Submission Documentation Complete", "phase": "preparation"},
        {"id": "submission_sent", "name": "Submission Sent to FDA", "phase": "submission"},
        {"id": "acknowledgment_received", "name": "FDA Acknowledgment Received", "phase": "review"},
        {"id": "acceptance_decision", "name": "Acceptance Review Complete", "phase": "review"},
        {"id": "ai_request", "name": "Additional Information Request", "phase": "review", "optional": True},
        {"id": "ai_response", "name": "AI Response Submitted", "phase": "review", "optional": True},
        {"id": "se_decision", "name": "Substantial Equivalence Decision", "phase": "decision"},
        {"id": "clearance_letter", "name": "510(k) Clearance Letter Received", "phase": "decision"}
    ],
    "de_novo": [
        {"id": "classification_determined", "name": "Classification Determination", "phase": "planning"},
        {"id": "special_controls_defined", "name": "Special Controls Defined", "phase": "preparation"},
        {"id": "risk_assessment_complete", "name": "Risk Assessment Complete", "phase": "preparation"},
        {"id": "testing_complete", "name": "Performance Testing Complete", "phase": "preparation"},
        {"id": "submission_sent", "name": "Submission Sent to FDA", "phase": "submission"},
        {"id": "acknowledgment_received", "name": "FDA Acknowledgment Received", "phase": "review"},
        {"id": "acceptance_decision", "name": "Acceptance Review Complete", "phase": "review"},
        {"id": "ai_request", "name": "Additional Information Request", "phase": "review", "optional": True},
        {"id": "ai_response", "name": "AI Response Submitted", "phase": "review", "optional": True},
        {"id": "classification_decision", "name": "De Novo Classification Decision", "phase": "decision"}
    ],
    "pma": [
        {"id": "ide_approved", "name": "IDE Approval (if required)", "phase": "planning", "optional": True},
        {"id": "clinical_complete", "name": "Clinical Study Complete", "phase": "preparation"},
        {"id": "clinical_report_complete", "name": "Clinical Study Report Complete", "phase": "preparation"},
        {"id": "documentation_complete", "name": "PMA Documentation Complete", "phase": "preparation"},
        {"id": "submission_sent", "name": "PMA Submission Sent to FDA", "phase": "submission"},
        {"id": "acknowledgment_received", "name": "FDA Acknowledgment Received", "phase": "review"},
        {"id": "filing_decision", "name": "Filing Decision", "phase": "review"},
        {"id": "ai_request", "name": "Major Deficiency Letter", "phase": "review", "optional": True},
        {"id": "ai_response", "name": "Deficiency Response Submitted", "phase": "review", "optional": True},
        {"id": "panel_meeting", "name": "Advisory Committee Meeting", "phase": "review", "optional": True},
        {"id": "approval_decision", "name": "PMA Approval Decision", "phase": "decision"}
    ]
}



REQUIRED_DOCS = {
    "510k": [
        ("Device Description", ["device_description*", "device_desc*"], True),
        ("Indications for Use", ["indications*", "ifu*"], True),
        ("Substantial Equivalence", ["substantial_equiv*", "se_comparison*", "predicate*"], True),
        ("Performance Testing", ["performance*", "test_report*", "bench_test*"], True),
        ("Biocompatibility", ["biocompat*", "iso_10993*"], True),
        ("Labeling", ["label*", "instructions*"], True),
        ("Software Documentation", ["software*", "iec_62304*"], False),
        ("Sterilization Validation", ["steriliz*", "sterility*"], False),
    ],
    "de_novo": [
        ("Device Description", ["device_description*", "device_desc*"], True),
        ("Risk Assessment", ["risk*", "hazard*"], True),
        ("Special Controls", ["special_control*"], True),
        ("Performance Testing", ["performance*", "test_report*"], True),
        ("Labeling", ["label*", "ifu*"], True),
    ],
    "pma": [
        ("Device Description", ["device_description*"], True),
        ("Manufacturing Information", ["manufacturing*", "production*"], True),
        ("Clinical Study Report", ["clinical*", "csr*"], True),
        ("Nonclinical Testing", ["nonclinical*", "bench*", "preclinical*"], True),
        ("Risk Analysis", ["risk*", "fmea*"], True),
        ("Labeling", ["label*", "ifu*"], True),
    ],
}
CONFIG_PATHS = ["fda_submission.json", "regulatory/fda_submission.json", ".fda/submission.json"]
DECISIONS = ("se_decision", "approval_decision", "classification_decision")


def family(sub_type):
    return "de_novo" if sub_type == "de_novo" else "pma" if sub_type.startswith("pma") else "510k"


def load_config(root):
    for rel in CONFIG_PATHS:
        p = root / rel
        if p.is_file():
            try:
                cfg = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                raise InputError(f"{rel} is not valid JSON: {e}")
            if not isinstance(cfg, dict):
                raise InputError(f"{rel} must contain a JSON object")
            return rel, cfg
    return None, None


def parse_date(label, value):
    try:
        return datetime.strptime(str(value), "%Y-%m-%d").date()
    except ValueError:
        raise InputError(f"milestone '{label}' has date '{value}'; expected YYYY-MM-DD")


def check_documents(root, sub_type):
    files = [rel for rel, _ in iter_files(root, DOC_EXTS | {".json", ".xlsx", ".csv"})]
    out = []
    for name, pats, required in REQUIRED_DOCS[family(sub_type)]:
        hit = next((f for f in files if name_matches(f, pats)), None)
        out.append({"name": name, "required": required, "found": hit is not None, "path": hit,
                    "expected_names": [p.rstrip("*") for p in pats]})
    return out, len(files)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Track FDA submission milestones against FDA review goals.")
    ap.add_argument("project_dir", help="folder containing fda_submission.json and regulatory documents")
    ap.add_argument("--type", choices=sorted(set(FDA_TIMELINES) | set(TYPE_ALIASES)),
                    help="submission type (overrides the config file)")
    ap.add_argument("--as-of", help="evaluate as of this date, YYYY-MM-DD (default today)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--init", action="store_true", help="write an empty fda_submission.json template and exit")
    args = ap.parse_args(argv)
    fmt = "json" if args.json else args.format

    try:
        root = resolve_dir(args.project_dir)
        if args.init:
            path = root / "fda_submission.json"
            if path.exists():
                raise InputError(f"{path.name} already exists; not overwriting")
            t = TYPE_ALIASES.get(args.type, args.type)
            path.write_text(json.dumps({"submission_type": t or "", "device_name": "", "product_code": "",
                                        "predicate_device": {"name": "", "k_number": ""},
                                        "milestones": {}}, indent=2) + "\n", encoding="utf-8")
            print(f"Created empty template {path}. Fill in submission_type and add YYYY-MM-DD milestone dates.")
            return 0
        as_of = parse_date("--as-of", args.as_of) if args.as_of else date.today()
        cfg_path, cfg = load_config(root)
        raw_type = args.type or (cfg or {}).get("submission_type")
        if not raw_type:
            raise InputError("no submission type: pass --type or set submission_type in fda_submission.json")
        sub_type = TYPE_ALIASES.get(raw_type, raw_type)
        if sub_type not in FDA_TIMELINES:
            raise InputError(f"unknown submission_type '{raw_type}'; choose from {', '.join(sorted(FDA_TIMELINES))}")
        ms = (cfg or {}).get("milestones", {})
        if not isinstance(ms, dict):
            raise InputError("'milestones' must be an object of id -> YYYY-MM-DD")
        dates = {k: parse_date(k, v) for k, v in ms.items() if v}
    except InputError as e:
        return fail(str(e))

    goal = FDA_TIMELINES[sub_type]
    findings = []
    ms_defs = MILESTONES[family(sub_type)]
    ms_rows = [{"id": m["id"], "name": m["name"], "phase": m["phase"], "optional": m.get("optional", False),
                "completed": m["id"] in dates, "date": dates[m["id"]].isoformat() if m["id"] in dates else None}
               for m in ms_defs]
    known = {m["id"] for m in ms_defs}
    for k in dates:
        if k not in known:
            findings.append({"area": "milestones", "evidence": f"milestone '{k}' is not a {family(sub_type)} milestone",
                             "fix": f"Rename it to one of: {', '.join(sorted(known))}."})
        if dates[k] > as_of:
            findings.append({"area": "milestones", "evidence": f"'{k}' is dated {dates[k]}, after {as_of}",
                             "fix": f"Correct the date of '{k}' or remove it until it has happened."})

    status, days_review, remaining, projected, on_track = "not_submitted", None, None, None, None
    sent = dates.get("submission_sent")
    if sent:
        hold = 0
        req, resp = dates.get("ai_request"), dates.get("ai_response")
        if req and resp:
            hold = (resp - req).days
        elif req:
            hold = (as_of - req).days
            status = "ai_hold"
            if hold > goal["ai_response"]:
                findings.append({"area": "timeline", "evidence": f"ai_request {req} is {hold} days old with no ai_response (limit {goal['ai_response']})",
                                 "fix": "FDA may treat the submission as withdrawn; send the response or ask the lead reviewer for status now."})
        elapsed = (as_of - sent).days
        days_review = elapsed - hold
        if any(d in dates for d in DECISIONS):
            status = "complete"
        elif status != "ai_hold":
            status = "substantive_review" if "acceptance_decision" in dates else \
                     "acceptance_review" if "acknowledgment_received" in dates else "submitted"
            remaining = max(0, goal["total_goal"] - days_review)
            projected = (sent + timedelta(days=goal["total_goal"] + hold)).isoformat()
            on_track = days_review <= goal["total_goal"]
            if not on_track:
                findings.append({"area": "timeline", "evidence": f"{days_review} FDA days used against a {goal['total_goal']}-day goal (sent {sent})",
                                 "fix": "Ask the lead reviewer for a status update through the CDRH Division, quoting the submission number."})
        prep = [m["id"] for m in ms_defs if m["phase"] in ("planning", "preparation") and not m.get("optional") and m["id"] not in dates]
        if prep:
            findings.append({"area": "milestones", "evidence": f"submission_sent is {sent} but no date for: {', '.join(prep)}",
                             "fix": f"Add the completion dates for {', '.join(prep)} to fda_submission.json, or confirm they were skipped."})

    docs, nfiles = check_documents(root, sub_type)
    if cfg is None and nfiles == 0:
        return fail(f"nothing to read: no fda_submission.json and no documents under {args.project_dir}")
    for d in docs:
        if d["required"] and not d["found"]:
            findings.append({"area": "documents", "evidence": f"no file named like {', '.join(d['expected_names'])} among {nfiles} files read",
                             "fix": f"Create regulatory/{d['expected_names'][0].rstrip('_')}.md for {d['name']}."})
    order = {"timeline": 0, "documents": 1, "milestones": 2}
    findings.sort(key=lambda f: order[f["area"]])
    actions = [f["fix"] for f in findings[:3]]
    req_docs = [d for d in docs if d["required"]]

    result = {"project_dir": str(root), "config": cfg_path, "as_of": as_of.isoformat(), "submission_type": sub_type,
              "device_name": (cfg or {}).get("device_name") or None, "product_code": (cfg or {}).get("product_code") or None,
              "timeline": {"status": status, "review_days_used": days_review, "goal_days": goal["total_goal"],
                           "days_remaining": remaining, "projected_decision_date": projected, "on_track": on_track,
                           "source": "MDUFA V performance goals FY2023-2027; goals are FDA days, clock stops during AI hold"},
              "milestones": ms_rows,
              "documents": {"files_read": nfiles, "required_found": sum(1 for d in req_docs if d["found"]),
                            "required_total": len(req_docs), "items": docs},
              "findings": findings, "next_actions": actions}

    lines = [f"FDA submission tracker ({sub_type}) as of {as_of}",
             f"Config: {cfg_path or 'none found (type from --type; no milestone dates)'}; read {nfiles} project files."]
    t = result["timeline"]
    lines.append(f"Status: {status}" + (f"; {days_review} of {goal['total_goal']} FDA days used" if days_review is not None else "")
                 + (f"; projected decision {projected}" if projected else ""))
    for m in ms_rows:
        lines.append(f"  [{'X' if m['completed'] else ' '}] {m['name']}{' (optional)' if m['optional'] else ''}" + (f" - {m['date']}" if m["date"] else ""))
    lines.append(f"Required documents: {result['documents']['required_found']}/{result['documents']['required_total']} found")
    for f in findings:
        lines += [f"  [{f['area'].upper()}] {f['evidence']}", f"      fix: {f['fix']}"]
    if actions:
        lines.append("Next actions:")
        lines += [f"  {i}. {a}" for i, a in enumerate(actions, 1)]
    lines.append(verdict_line(len(findings)))
    return emit(result, fmt, lines, len(findings))


if __name__ == "__main__":
    sys.exit(main())
