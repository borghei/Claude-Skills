#!/usr/bin/env python3
"""voc_program_designer.py - assess the VoC program you describe and plan a 12-month rollout.

Reads a JSON file (or stdin) with instruments_in_use, action_loop and governance.
Only fields you supply are judged; fields left out are reported as "not stated",
never scored as absent. Point values and thresholds are internal heuristics.

Exit codes: 0 no gaps, 1 gaps found, 2 unusable input.

Usage:
    python3 voc_program_designer.py voc_state.json
    python3 voc_program_designer.py --input voc_state.json --format json

Input (see assets/sample_voc_state.json):
{
  "org_name": "Acme", "as_of": "2026-05-27",
  "instruments_in_use": {"nps_relationship": true, "churn_interviews": false, ...},
  "action_loop": {"closed_loop_pct": 0-100, "synthesis_cadence_months": 1-12,
                  "synthesis_recipients_count": n, "detractor_followup_sla_days": n,
                  "external_response_cadence_months": 1-12},
  "governance": {"owner_named": bool, "monthly_committee_active": bool,
                 "instrument_review_cadence_months": 1-12}
}
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

STARTER = ["nps_relationship", "nps_transactional", "csat_post_ticket",
           "churn_interviews", "win_loss_interviews", "product_analytics"]
MATURE = ["ces", "in_app_micro_surveys", "renewal_interviews", "behavioral_voc",
          "support_ticket_taxonomy", "community_listening", "advisory_board"]
ALL_INST = STARTER + MATURE
FIX_INST = {
    "nps_relationship": "Send a relationship NPS survey each quarter to decision makers and users, split by segment.",
    "nps_transactional": "Trigger a 1-question survey at onboarding completion and first renewal.",
    "csat_post_ticket": "Add a 1-click CSAT to the closing email of every support ticket.",
    "churn_interviews": "Interview 5 churned customers a month within 30 days of cancellation; tag the driver.",
    "win_loss_interviews": "Interview 3 won and 3 lost deals a month, run by someone outside the deal team.",
    "product_analytics": "Track activation and weekly-active use per account and join it to the VoC review.",
    "ces": "Add a customer-effort question to the top 2 support or onboarding flows.",
    "in_app_micro_surveys": "Add a one-question in-app prompt after a key feature is used twice.",
    "renewal_interviews": "Ask every renewing enterprise account 3 questions at the 60-day mark.",
    "behavioral_voc": "Review top search terms, rage clicks and ticket themes monthly.",
    "support_ticket_taxonomy": "Tag every ticket with one of 10-15 reasons and review the top 3 monthly.",
    "community_listening": "Assign one person to log public mentions weekly into the same tracker.",
    "advisory_board": "Recruit 8-12 customers for a twice-yearly advisory board.",
}
# field, section, weight, ok-test description, fix
LOOP = {
    "closed_loop_pct": ("0-100, ok at 80 or more", "Reply to every detractor and log the result; report the closed-loop rate weekly."),
    "synthesis_cadence_months": ("ok at 1-3 months", "Publish a one-page VoC synthesis every quarter."),
    "synthesis_recipients_count": ("ok at 10 or more", "Send the synthesis to at least 10 named leaders across product, GTM and support."),
    "detractor_followup_sla_days": ("ok at 5 days or fewer", "Set a 5-business-day follow-up SLA for detractors and alert on breaches."),
    "external_response_cadence_months": ("ok at 1-6 months", "Publish a 'you said, we did' note to customers at least twice a year."),
}
GOV = {
    "owner_named": ("must be true", "Name one VoC program owner who reports into the CCO."),
    "monthly_committee_active": ("must be true", "Hold a monthly VoC committee with CCO, CPO, CMO and head of support."),
    "instrument_review_cadence_months": ("ok at 6-12 months", "Review the instrument set once a year: sunset what nobody acts on."),
}
BANDS = [(0, 24, "Ad hoc"), (25, 49, "Emerging"), (50, 74, "Defined"), (75, 89, "Managed"), (90, 100, "Optimizing")]
MIN_COVERAGE = 0.5


class BadInput(Exception):
    pass


def number(v: Any, path: str, lo: float, hi: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise BadInput(f"{path} must be a number, got {v!r}")
    if not lo <= v <= hi:
        raise BadInput(f"{path} must be between {lo} and {hi}, got {v!r}")
    return float(v)


def loop_ok(k: str, v: float) -> tuple[float, bool]:
    if k == "closed_loop_pct":
        return v / 100, v >= 80
    if k == "synthesis_cadence_months":
        return (1.0, True) if 1 <= v <= 3 else ((0.5, False) if v > 0 else (0.0, False))
    if k == "synthesis_recipients_count":
        return min(1.0, v / 10), v >= 10
    if k == "detractor_followup_sla_days":
        return (1.0, True) if v <= 5 else ((0.5, False) if v <= 10 else (0.0, False))
    return (1.0, True) if 1 <= v <= 6 else (0.0, False)  # external_response_cadence_months


def design(state: dict[str, Any]) -> dict[str, Any]:
    sections = ("instruments_in_use", "action_loop", "governance")
    if not any(isinstance(state.get(s), dict) and state.get(s) for s in sections):
        raise BadInput("expected at least one non-empty section of: " + ", ".join(sections))
    for s in sections:
        if s in state and not isinstance(state[s], dict):
            raise BadInput(f"{s} must be an object")
    inst = state.get("instruments_in_use") or {}
    loop = state.get("action_loop") or {}
    gov = state.get("governance") or {}
    for k in inst:
        if k not in ALL_INST:
            raise BadInput(f"instruments_in_use.{k} is not a known instrument; known: {', '.join(ALL_INST)}")
    for k in loop:
        if k not in LOOP:
            raise BadInput(f"action_loop.{k} is not a known field; known: {', '.join(LOOP)}")
    for k in gov:
        if k not in GOV:
            raise BadInput(f"governance.{k} is not a known field; known: {', '.join(GOV)}")

    findings: list[dict[str, Any]] = []
    have, absent, unstated = [], [], []
    e_i = p_i = 0.0
    for k in ALL_INST:
        w = 5 if k in STARTER else 3
        if k not in inst or inst[k] is None:
            unstated.append(k)
            continue
        if not isinstance(inst[k], bool):
            raise BadInput(f"instruments_in_use.{k} must be true or false, got {inst[k]!r}")
        p_i += w
        if inst[k]:
            e_i += w
            have.append(k)
        else:
            absent.append(k)
            findings.append({"section": "instruments_in_use", "field": k, "value": False,
                             "rule": "starter instrument" if k in STARTER else "mature instrument",
                             "fix": FIX_INST[k], "weight": w})
    e_l = p_l = 0.0
    for k, (rule, fix) in LOOP.items():
        if k not in loop or loop[k] is None:
            continue
        v = number(loop[k], f"action_loop.{k}", 0, 100 if k != "synthesis_recipients_count" else 10000)
        frac, ok = loop_ok(k, v)
        w = {"closed_loop_pct": 12, "synthesis_cadence_months": 8, "synthesis_recipients_count": 5,
             "detractor_followup_sla_days": 8, "external_response_cadence_months": 5}[k]
        e_l += w * frac
        p_l += w
        if not ok:
            findings.append({"section": "action_loop", "field": k, "value": loop[k], "rule": rule, "fix": fix, "weight": w})
    e_g = p_g = 0.0
    for k, (rule, fix) in GOV.items():
        if k not in gov or gov[k] is None:
            continue
        if k == "instrument_review_cadence_months":
            v = number(gov[k], f"governance.{k}", 0, 60)
            frac, ok, w = ((1.0, True, 4) if 6 <= v <= 12 else ((0.5, False, 4) if v > 0 else (0.0, False, 4)))
        else:
            if not isinstance(gov[k], bool):
                raise BadInput(f"governance.{k} must be true or false, got {gov[k]!r}")
            frac, ok, w = (1.0, True, 5) if gov[k] else (0.0, False, 5)
        e_g += w * frac
        p_g += w
        if not ok:
            findings.append({"section": "governance", "field": k, "value": gov[k], "rule": rule, "fix": fix, "weight": w})

    answered = len(have) + len(absent) + sum(1 for k in loop if loop[k] is not None) + sum(1 for k in gov if gov[k] is not None)
    total = len(ALL_INST) + len(LOOP) + len(GOV)
    coverage = answered / total
    # Share-of-available-points score, so unstated fields do not count as zero.
    pts_e, pts_p = e_i + e_l + e_g, p_i + p_l + p_g
    score = round(100 * pts_e / pts_p) if pts_p and coverage >= MIN_COVERAGE else None
    findings.sort(key=lambda f: -f["weight"])
    gap_loop = [f for f in findings if f["section"] == "action_loop"]
    gap_gov = [f for f in findings if f["section"] == "governance"]
    starter_missing = [k for k in absent if k in STARTER]
    adv_missing = [k for k in absent if k not in STARTER]
    rollout = [
        {"phase": "Months 0-3, foundation", "actions": [FIX_INST[k] for k in starter_missing[:3]] + [f["fix"] for f in gap_loop[:2]]},
        {"phase": "Months 3-6, action discipline", "actions": [FIX_INST[k] for k in starter_missing[3:]] + [f["fix"] for f in gap_gov[:3]] + [FIX_INST[k] for k in adv_missing[:2]]},
        {"phase": "Months 6-12, maturation", "actions": [FIX_INST[k] for k in adv_missing[2:6]]},
    ]
    verdict = "PASS: no VoC gaps in the fields supplied" if not findings else f"FIX {len(findings)} gaps"
    if score is None:
        verdict += f" (INSUFFICIENT DATA: {answered}/{total} fields supplied, score withheld below {int(MIN_COVERAGE*100)}%)"
    return {"org_name": state.get("org_name", ""), "as_of": state.get("as_of", ""), "verdict": verdict,
            "fields_read": answered, "fields_total": total,
            "score": score, "band": next(b for lo, hi, b in BANDS if lo <= score <= hi) if score is not None else None,
            "score_note": "share of available heuristic points; not a benchmark",
            "instruments_in_use": have, "instruments_absent": absent, "instruments_not_stated": unstated,
            "findings": findings, "rollout_plan": rollout,
            "next_actions": [f["fix"] for f in findings[:3]]}


def render_text(r: dict[str, Any]) -> str:
    L = [f"# VoC program - {r['org_name'] or '(unnamed)'} {('as of ' + r['as_of']) if r['as_of'] else ''}".rstrip(),
         f"Read {r['fields_read']} of {r['fields_total']} fields.",
         "Score: " + (f"{r['score']}/100 ({r['band']}), heuristic" if r["score"] is not None else "withheld (too little data)"), "",
         f"In use: {', '.join(r['instruments_in_use']) or '(none)'}",
         f"Absent: {', '.join(r['instruments_absent']) or '(none)'}",
         f"Not stated: {', '.join(r['instruments_not_stated']) or '(none)'}", "", "## Findings"]
    for f in r["findings"]:
        L.append(f"- {f['section']}.{f['field']} = {f['value']!r} (rule: {f['rule']}). Fix: {f['fix']}")
    if not r["findings"]:
        L.append("- none")
    L += ["", "## 12-month rollout"]
    for ph in r["rollout_plan"]:
        L.append(f"### {ph['phase']}")
        L += [f"- {a}" for a in ph["actions"]] or ["- (nothing to add)"]
    L += ["", "## Next actions"] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", r["verdict"]]
    return "\n".join(L)


def main() -> int:
    p = argparse.ArgumentParser(description="Assess a VoC program and plan a 12-month rollout.")
    p.add_argument("input_pos", nargs="?", metavar="INPUT", help="JSON file (or - for stdin)")
    p.add_argument("--input", dest="input_opt", help="JSON file (or - for stdin)")
    p.add_argument("--format", choices=["text", "json", "markdown"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write result to this file")
    a = p.parse_args()
    src = a.input_opt or a.input_pos
    if not src:
        print("error: no input given (pass a JSON file or --input -)", file=sys.stderr)
        return 2
    try:
        text = sys.stdin.read() if src == "-" else Path(src).read_text(encoding="utf-8")
        state = json.loads(text)
        if not isinstance(state, dict):
            raise BadInput("top level must be a JSON object")
        r = design(state)
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read input: {e}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as e:
        print(f"error: invalid JSON: {e}", file=sys.stderr)
        return 2
    except BadInput as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out = json.dumps(r, indent=2) if (a.json or a.format == "json") else render_text(r)
    if a.output:
        Path(a.output).write_text(out, encoding="utf-8")
    else:
        print(out)
    if r["findings"]:
        return 1
    if r["score"] is None:
        print("error: too few fields supplied to judge", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
