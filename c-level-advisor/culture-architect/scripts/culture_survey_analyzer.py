#!/usr/bin/env python3
"""Culture Survey Analyzer - score a culture survey across 8 dimensions.

Reads respondent-level scores (0-100 per dimension, optional 0-10 eNPS answer, optional
department/tenure), reports what it parsed and what it skipped, and lists findings with a fix each.
Thresholds are internal heuristics (see SKILL.md), not external benchmarks.

Usage:
    python3 culture_survey_analyzer.py survey.json [--format text|json]

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""
import argparse
import sys
from statistics import mean

from culture_common import Unusable, add_format_args, is_num, resolve_input, run

DIMENSIONS = ["psychological_safety", "clarity", "fairness", "growth",
              "trust_in_leadership", "recognition", "belonging", "autonomy"]
LABELS = {d: d.replace("_", " ").capitalize() for d in DIMENSIONS}
MIN_RESPONSES = 5      # heuristic: below this, averages are anecdotes and anonymity is at risk
MIN_SEGMENT = 5        # heuristic: smaller segments identify individuals
FIX = {
    "psychological_safety": "Run a 45-minute 'what would you not say in a meeting' session per team, then publicly credit the first person who disagrees with a leader.",
    "clarity": "Have each team lead write one sentence linking the team's top goal to a company goal and review it in the next all-hands.",
    "fairness": "Publish the criteria and decision-maker for the last three promotions or reassignments.",
    "growth": "Book a 30-minute growth conversation for every person this month; record one stretch assignment each.",
    "trust_in_leadership": "Leaders answer the five most-voted anonymous questions in writing within 14 days, including the uncomfortable ones.",
    "recognition": "Add a 5-minute 'who did great work' slot to the weekly team meeting, naming the specific behaviour.",
    "belonging": "Audit who speaks in the last four all-hands and meetings; rotate facilitators so every team hosts one.",
    "autonomy": "List three decisions managers currently approve and delegate each with a stated limit (budget, scope).",
}


def band(score):  # internal heuristic bands from SKILL.md
    if score >= 80:
        return "Healthy", "maintain"
    if score >= 65:
        return "Warning", "30 days"
    if score >= 50:
        return "Damaged", "14 days"
    return "Crisis", "immediately"


def enps_from(values):
    n = len(values)
    prom = sum(1 for s in values if s >= 9) / n * 100
    det = sum(1 for s in values if s <= 6) / n * 100
    return {"score": round(prom - det, 1), "promoters_pct": round(prom, 1),
            "detractors_pct": round(det, 1), "passives_pct": round(100 - prom - det, 1),
            "answers": n}


def analyze(data):
    responses = data.get("responses")
    if not isinstance(responses, list) or not responses:
        raise Unusable("'responses' must be a non-empty list of objects with a 'scores' map")
    skipped = []   # (where, reason)
    per_dim = {d: [] for d in DIMENSIONS}
    enps_vals = []
    usable = []
    for i, r in enumerate(responses):
        if not isinstance(r, dict) or not isinstance(r.get("scores"), dict):
            skipped.append((f"responses[{i}]", "no 'scores' object"))
            continue
        got = False
        for d, v in r["scores"].items():
            if d not in per_dim:
                skipped.append((f"responses[{i}].scores.{d}", f"unknown dimension (expected one of {', '.join(DIMENSIONS)})"))
            elif not is_num(v) or not 0 <= v <= 100:
                skipped.append((f"responses[{i}].scores.{d}={v!r}", "not a number in 0-100"))
            else:
                per_dim[d].append(v)
                got = True
        e = r.get("enps_score")
        if e is not None:
            if is_num(e) and 0 <= e <= 10:
                enps_vals.append(e)
            else:
                skipped.append((f"responses[{i}].enps_score={e!r}", "not a number in 0-10"))
        if got:
            usable.append(r)
    if len(usable) < MIN_RESPONSES:
        raise Unusable(f"only {len(usable)} usable responses; need at least {MIN_RESPONSES} "
                       "(fewer makes averages anecdotal and risks identifying people)")

    dims = {}
    for d in DIMENSIONS:
        vals = per_dim[d]
        if not vals:
            dims[d] = {"label": LABELS[d], "score": None, "answers": 0}
            continue
        s = round(mean(vals), 1)
        b, t = band(s)
        dims[d] = {"label": LABELS[d], "score": s, "band": b, "act_within": t,
                   "answers": len(vals), "min": min(vals), "max": max(vals)}
    scored = [v["score"] for v in dims.values() if v["score"] is not None]
    overall = round(mean(scored), 1)
    findings = []

    for d, v in sorted(((d, v) for d, v in dims.items() if v["score"] is not None and v["score"] < 65),
                       key=lambda x: x[1]["score"]):
        findings.append({"rule": "dimension below 65 (internal heuristic)", "quote": f"{v['label']} = {v['score']}/100 from {v['answers']} answers",
                         "severity": v["band"], "fix": f"{FIX[d]} Act within {v['act_within']}."})
    part = data.get("participation_rate_pct")
    if part is not None and not is_num(part):
        skipped.append((f"participation_rate_pct={part!r}", "not a number"))
        part = None
    if part is not None and part < 50:
        findings.append({"rule": "participation below 50% (internal heuristic)", "quote": f"participation_rate_pct = {part}",
                         "severity": "Warning", "fix": "State in writing who can see raw answers, set a minimum group size of 5 for any cut, and re-send the survey with that promise."})
    enps = enps_from(enps_vals) if enps_vals else None
    if enps and enps["score"] <= 10:
        findings.append({"rule": "eNPS at or below 10 (internal heuristic)", "quote": f"eNPS = {enps['score']} (promoters {enps['promoters_pct']}%, detractors {enps['detractors_pct']}%)",
                         "severity": "Warning", "fix": "Hold 30-minute skip-level conversations with 5 detractors and publish the top two themes with an owner each."})

    segments = {}
    for key in ("department", "tenure"):
        groups = {}
        for r in usable:
            if r.get(key):
                groups.setdefault(str(r[key]), []).append(r)
        if not groups:
            continue
        segments[key] = {}
        for name, rs in groups.items():
            vals = [v for r in rs for k, v in r["scores"].items() if k in per_dim and is_num(v) and 0 <= v <= 100]
            if len(rs) < MIN_SEGMENT:
                segments[key][name] = {"respondents": len(rs), "score": None, "note": f"suppressed: fewer than {MIN_SEGMENT} respondents"}
                continue
            sc = round(mean(vals), 1)
            segments[key][name] = {"respondents": len(rs), "score": sc, "band": band(sc)[0]}
            if sc < 50:
                findings.append({"rule": f"{key} score below 50 (internal heuristic)", "quote": f"{key} '{name}' = {sc}/100 from {len(rs)} respondents",
                                 "severity": "Crisis", "fix": f"Have the {name} lead and one skip-level meet the team within 14 days; share this score and agree two changes."})

    sev = {"Crisis": 0, "Damaged": 1, "Warning": 2}
    findings.sort(key=lambda f: sev.get(f["severity"], 3))
    return {
        "organization": data.get("organization"), "survey_date": data.get("survey_date"),
        "read": {"responses_total": len(responses), "responses_usable": len(usable),
                 "enps_answers": len(enps_vals), "skipped": [{"where": w, "reason": r} for w, r in skipped]},
        "overall_score": overall, "overall_band": band(overall)[0],
        "dimensions": dims, "enps": enps, "segments": segments, "findings": findings,
        "next_actions": [f["fix"] for f in findings[:3]],
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
    }


def render(r):
    L = [f"CULTURE SURVEY: {r['organization'] or 'organization not named'} ({r['survey_date'] or 'date not given'})",
         f"Read: {r['read']['responses_usable']} of {r['read']['responses_total']} responses usable, "
         f"{r['read']['enps_answers']} eNPS answers, {len(r['read']['skipped'])} values skipped",
         f"Overall (mean of {sum(1 for v in r['dimensions'].values() if v['score'] is not None)} scored dimensions): {r['overall_score']}/100 ({r['overall_band']})", ""]
    for d, v in r["dimensions"].items():
        L.append(f"  {v['label']}: " + (f"{v['score']}/100 ({v['band']}, n={v['answers']})" if v["score"] is not None else "NO DATA"))
    if r["enps"]:
        e = r["enps"]
        L.append(f"\neNPS {e['score']} (promoters {e['promoters_pct']}%, passives {e['passives_pct']}%, detractors {e['detractors_pct']}%, n={e['answers']})")
    for key, groups in r["segments"].items():
        L.append(f"\nBy {key}:")
        for n, g in sorted(groups.items()):
            L.append(f"  {n}: " + (f"{g['score']}/100 ({g['respondents']} respondents)" if g["score"] is not None else f"{g['note']} ({g['respondents']})"))
    if r["read"]["skipped"]:
        L.append("\nSkipped:")
        L += [f"  {s['where']}: {s['reason']}" for s in r["read"]["skipped"][:10]]
    if r["findings"]:
        L.append("\nFindings:")
        for f in r["findings"]:
            L.append(f"  [{f['severity']}] {f['quote']}  -- rule: {f['rule']}\n      Fix: {f['fix']}")
        L.append("\nNext actions:")
        L += [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L.append(f"\n{r['verdict']}")
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="Analyze culture survey results across 8 dimensions. Reads a JSON file path; stdin (-) is not supported. Exit 0 clean, 1 findings, 2 unusable input.")
    add_format_args(p, "JSON survey file: {\"responses\":[{\"scores\":{\"clarity\":72,...},\"enps_score\":8,\"department\":\"Eng\"}]}")
    a = p.parse_args()
    sys.exit(run(a, resolve_input(p, a), analyze, render))


if __name__ == "__main__":
    main()
