#!/usr/bin/env python3
"""
Survey Analyzer - engagement survey results: category scores, drivers, segments, prior-period change.

Long-format CSV, one row per answer. Scores are Likert 1-5; anything else is counted as invalid
and reported. There are no external benchmarks: categories are compared with the survey's own
overall mean and, with --prior, with the previous period. Segments with fewer than 5 respondents
are suppressed. Driver analysis (correlation of each category with the average of the OTHER
categories, per respondent) runs only with at least 30 respondents.

Usage:
    python3 survey_analyzer.py survey.csv
    python3 survey_analyzer.py --file survey.csv --prior last.csv --segment department --format json
    python3 survey_analyzer.py survey.csv --total-employees 120

Columns: respondent_id, category, score (required); question, department, level,
         tenure_band, location (optional).

Exit codes: 0 no findings, 1 findings (weak categories, declines, weak segments, low response
            rate), 2 unusable input.
"""

import argparse
import json
import math
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from people_common import MIN_GROUP, add_format, die, num, read_csv, want_json  # noqa: E402

MIN_DRIVER_N = 30       # heuristic: correlations on fewer respondents are unstable
GAP = 0.30              # heuristic: a category/segment this far below the overall mean is a finding
DECLINE = 0.20          # heuristic: a drop of this size vs the prior period is a finding
RESP_RATE_LINE = 60     # heuristic response-rate floor in percent

ACTIONS = {
    "manager": "Train managers on 1:1s and run a skip-level listening round on this item",
    "growth": "Publish a career ladder and book development conversations for the affected group",
    "compensation": "Run a compa-ratio review for the affected group before the next cycle",
    "workload": "Audit workload and staffing for the affected group; remove or defer one commitment",
    "culture": "Hold a 45-minute facilitated session on this item and agree two team norms",
    "recognition": "Start a weekly peer-recognition routine owned by the team lead",
    "communication": "Add a fixed monthly leadership update with Q&A covering this item",
}
DEFAULT_ACTION = "Hold a 45-minute listening session on this item and agree one owner and one change within 30 days"


def parse_rows(rows):
    ok, invalid = [], 0
    for r in rows:
        v, st = num(r.get("score"))
        cat = (r.get("category") or "").strip().lower()
        rid = (r.get("respondent_id") or "").strip()
        if st != "ok" or not (1 <= v <= 5) or not cat or not rid:
            invalid += 1
            continue
        ok.append({**r, "_s": v, "_cat": cat, "_rid": rid})
    return ok, invalid


def mean(xs):
    return sum(xs) / len(xs)


def category_scores(ok, overall):
    by, qs = defaultdict(list), defaultdict(lambda: defaultdict(list))
    for r in ok:
        by[r["_cat"]].append(r["_s"])
        q = r.get("question", "")
        if q:
            qs[r["_cat"]][q].append(r["_s"])
    out = []
    for c, s in by.items():
        low_q = None
        if qs[c]:
            q, v = min(qs[c].items(), key=lambda kv: mean(kv[1]))
            low_q = {"question": q, "avg": round(mean(v), 2), "n": len(v)}
        out.append({"category": c, "avg_score": round(mean(s), 2),
                    "favorable_pct": round(sum(1 for x in s if x >= 4) / len(s) * 100, 1),
                    "responses": len(s), "vs_overall": round(mean(s) - overall, 2), "lowest_question": low_q})
    out.sort(key=lambda x: x["avg_score"])
    return out


def drivers(ok):
    per = defaultdict(lambda: defaultdict(list))
    for r in ok:
        per[r["_rid"]][r["_cat"]].append(r["_s"])
    n = len(per)
    if n < MIN_DRIVER_N:
        return [], f"driver analysis skipped: {n} respondents (< {MIN_DRIVER_N} needed for stable correlations)"
    cats = sorted({c for d in per.values() for c in d})
    if len(cats) < 4:
        return [], f"driver analysis skipped: {len(cats)} categories (< 4 needed)"
    res = []
    for c in cats:
        xs, ys = [], []
        for d in per.values():
            if c not in d or len(d) < 2:
                continue
            others = [mean(v) for k, v in d.items() if k != c]
            xs.append(mean(d[c]))
            ys.append(mean(others))
        if len(xs) < MIN_DRIVER_N:
            continue
        mx, my = mean(xs), mean(ys)
        sx = math.sqrt(sum((x - mx) ** 2 for x in xs))
        sy = math.sqrt(sum((y - my) ** 2 for y in ys))
        if sx == 0 or sy == 0:
            continue
        r = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sx * sy)
        res.append({"category": c, "impact_r": round(r, 3), "avg_score": round(mean(xs), 2), "n": len(xs)})
    if len(res) < 4:
        return [], "driver analysis skipped: fewer than 4 categories with enough paired answers"
    mi = sorted(d["impact_r"] for d in res)[len(res) // 2]
    ms = sorted(d["avg_score"] for d in res)[len(res) // 2]
    for d in res:
        hi, hs = d["impact_r"] >= mi, d["avg_score"] >= ms
        d["quadrant"] = ("MAINTAIN" if hs else "PRIORITY_ACTION") if hi else ("CELEBRATE" if hs else "MONITOR")
    res.sort(key=lambda d: d["impact_r"], reverse=True)
    return res, None


def segments(ok, field, overall):
    by, people = defaultdict(list), defaultdict(set)
    for r in ok:
        v = (r.get(field) or "").strip()
        if v:
            by[v].append(r["_s"])
            people[v].add(r["_rid"])
    out = []
    for seg, s in sorted(by.items()):
        if len(people[seg]) < MIN_GROUP:
            out.append({"segment": seg, "suppressed": True, "respondents": None,
                        "reason": f"fewer than {MIN_GROUP} respondents (anonymity)"})
        else:
            out.append({"segment": seg, "suppressed": False, "respondents": len(people[seg]),
                        "avg_score": round(mean(s), 2), "favorable_pct": round(sum(1 for x in s if x >= 4) / len(s) * 100, 1),
                        "vs_overall": round(mean(s) - overall, 2)})
    out.sort(key=lambda x: x.get("avg_score", 99))
    return out


def main():
    p = argparse.ArgumentParser(description="Analyze engagement survey results (1-5 Likert, long format).")
    p.add_argument("input", nargs="?", help="survey CSV (or --file / --input); '-' reads stdin")
    p.add_argument("--file", "--input", dest="file", help="survey CSV")
    p.add_argument("--prior", help="prior-period survey CSV for comparison")
    p.add_argument("--segment", default="department", help="segment column (default department)")
    p.add_argument("--total-employees", type=int, default=None, help="headcount invited, for the response rate")
    add_format(p)
    a = p.parse_args()

    path = a.file or a.input
    if not path:
        die("no input file: pass survey.csv or --file survey.csv")
    rows, header = read_csv(path, ["respondent_id", "category", "score"], "survey CSV")
    ok, invalid = parse_rows(rows)
    if not ok or invalid > len(rows) / 2:
        die(f"{invalid} of {len(rows)} rows have no usable respondent_id, category and score between 1 and 5")
    if a.segment.lower() not in header:
        die(f"--segment column {a.segment!r} not in file (columns: {', '.join(header)})")
    seg_field = a.segment.lower()
    respondents = len({r["_rid"] for r in ok})
    if a.total_employees is not None and a.total_employees < respondents:
        die(f"--total-employees {a.total_employees} is smaller than the {respondents} respondents found")

    scores = [r["_s"] for r in ok]
    overall = mean(scores)
    overall_d = {"avg_score": round(overall, 2), "favorable_pct": round(sum(1 for s in scores if s >= 4) / len(scores) * 100, 1),
                 "answers": len(scores), "respondents": respondents}
    cats = category_scores(ok, overall)
    prior_note = None
    if a.prior:
        prows, _ = read_csv(a.prior, ["respondent_id", "category", "score"], "prior survey CSV")
        pok, _ = parse_rows(prows)
        if not pok:
            die("prior survey has no usable rows")
        pc = defaultdict(list)
        for r in pok:
            pc[r["_cat"]].append(r["_s"])
        for c in cats:
            if c["category"] in pc:
                c["prior_score"] = round(mean(pc[c["category"]]), 2)
                c["change"] = round(c["avg_score"] - c["prior_score"], 2)
            else:
                c["prior_score"] = c["change"] = None
    drv, drv_note = drivers(ok)
    segs = segments(ok, seg_field, overall)
    rate = round(respondents / a.total_employees * 100, 1) if a.total_employees else None

    findings = []
    for c in cats:
        if c["vs_overall"] <= -GAP:
            lq = c["lowest_question"]
            quote = f" Lowest item: \"{lq['question']}\" (avg {lq['avg']}, n={lq['n']})." if lq else ""
            findings.append({"type": "weak_category", "subject": c["category"],
                             "finding": f"{c['category'].title()} averages {c['avg_score']} vs overall {overall_d['avg_score']} ({c['vs_overall']:+.2f}; line -{GAP}).{quote}",
                             "fix": ACTIONS.get(c["category"], DEFAULT_ACTION) + (f": start with \"{lq['question']}\"" if lq else "")})
        if c.get("change") is not None and c["change"] <= -DECLINE:
            findings.append({"type": "decline", "subject": c["category"],
                             "finding": f"{c['category'].title()} fell {c['prior_score']} -> {c['avg_score']} ({c['change']:+.2f}; line -{DECLINE}).",
                             "fix": f"Ask the team what changed since the last survey and name one owner for {c['category']} this quarter"})
    for s in segs:
        if not s["suppressed"] and s["vs_overall"] <= -GAP:
            findings.append({"type": "weak_segment", "subject": s["segment"],
                             "finding": f"{a.segment.title()} '{s['segment']}' averages {s['avg_score']} vs overall {overall_d['avg_score']} ({s['vs_overall']:+.2f}; n={s['respondents']}).",
                             "fix": f"Share results with the {s['segment']} lead and run a listening session on its two lowest categories within 30 days"})
    if rate is not None and rate < RESP_RATE_LINE:
        findings.append({"type": "low_response", "subject": "response rate",
                         "finding": f"Response rate {rate}% ({respondents}/{a.total_employees}) is under {RESP_RATE_LINE}% (heuristic floor).",
                         "fix": "Re-open the survey for one week with a leader reminder and restate the anonymity rules"})
    actions = [f["fix"] for f in findings][:3]
    verdict = f"FIX {len(findings)} issue(s) found" if findings else "PASS: no category, segment, decline or response-rate issue"
    table = ["| Category | Avg | Favorable % | vs overall |", "|---|---|---|---|"]
    table += [f"| {c['category']} | {c['avg_score']} | {c['favorable_pct']} | {c['vs_overall']:+.2f} |" for c in cats]
    table_md = "\n".join(table)

    if want_json(a):
        print(json.dumps({"verdict": verdict, "exit_code": 1 if findings else 0,
                          "read": {"rows": len(rows), "usable": len(ok), "invalid_rows": invalid, "respondents": respondents},
                          "method": "benchmarks are internal (survey overall mean, prior period); thresholds are heuristics",
                          "overall": overall_d, "response_rate_pct": rate, "categories": cats, "drivers": drv,
                          "drivers_note": drv_note, "segments": segs, "findings": findings,
                          "next_actions": actions, "artifact": {"category_table_markdown": table_md}}, indent=2))
    else:
        out = [f"Read {len(rows)} rows: {len(ok)} usable, {invalid} invalid; {respondents} respondents", verdict, "",
               f"Overall {overall_d['avg_score']}/5, favorable {overall_d['favorable_pct']}%"
               + (f", response rate {rate}%" if rate is not None else ", response rate n/a (no --total-employees)"), "",
               "Categories (lowest first):", table_md]
        if drv:
            out += ["", "Drivers (r with the average of the other categories):"]
            out += [f"  {d['category']:<15} r={d['impact_r']:>6.3f}  avg {d['avg_score']}  {d['quadrant']}" for d in drv]
        else:
            out += ["", drv_note]
        out += ["", f"Segments by {seg_field}:"]
        for s in segs:
            out.append(f"  {s['segment']:<20} [suppressed: {s['reason']}]" if s["suppressed"]
                       else f"  {s['segment']:<20} avg {s['avg_score']}  fav {s['favorable_pct']}%  n={s['respondents']}")
        if findings:
            out.append("\nFindings:")
            for f in findings:
                out += [f"  - {f['finding']}", f"    fix: {f['fix']}"]
        if actions:
            out += ["", "Next actions:"] + [f"  {i}. {x}" for i, x in enumerate(actions, 1)]
        out += ["", verdict]
        print("\n".join(out))
    sys.exit(1 if findings else 0)


if __name__ == "__main__":
    main()
