#!/usr/bin/env python3
"""Lead Scoring Simulator - score leads against a model and validate it against outcomes.

Reads a JSON list of leads (or {"leads": [...]}). Signals are fields on each lead
(title_match, company_size_fit, industry_fit, pricing_page_visit, ...). If leads carry a
boolean "converted", the model is checked: do high-scored leads convert more than low-scored?
The built-in point values and thresholds are internal heuristics; pass --model to use yours.

Usage:
    python lead_scoring_simulator.py leads.json
    python lead_scoring_simulator.py leads.json --model model.json --format json
    python lead_scoring_simulator.py --demo            # labelled DEMO DATA

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import difflib
import json
import re
import sys

DEFAULT_MODEL = {
    "demographic": {
        "title_match": {"values": ["vp", "director", "head", "manager", "lead", "chief"], "score": 20},
        "company_size_fit": {"min": 50, "max": 5000, "score": 15},
        "industry_fit": {"values": ["saas", "technology", "fintech", "software"], "score": 15},
    },
    "behavioral": {
        "pricing_page_visit": {"score": 25}, "demo_requested": {"score": 30},
        "case_study_viewed": {"score": 15}, "emails_opened_3plus": {"score": 10},
        "content_downloaded": {"score": 10}, "webinar_attended": {"score": 15},
        "trial_started": {"score": 30}, "feature_used": {"score": 20},
    },
    "negative": {
        "competitor_employee": {"score": -50}, "student_email": {"score": -40},
        "unsubscribed": {"score": -30}, "bounced_email": {"score": -20},
    },
    "thresholds": {"hot": 76, "sql": 51, "mql": 26},
}
META = {"name", "email", "converted"}
MIN_OUTCOMES = 50  # validation needs this many labelled leads to mean much (heuristic)


class Unusable(Exception):
    pass


def check_model(m):
    if not isinstance(m, dict):
        raise Unusable("model must be a JSON object")
    for sec in ("demographic", "behavioral", "negative"):
        s = m.get(sec, {})
        if not isinstance(s, dict):
            raise Unusable(f"model.{sec} must be an object")
        for sig, cfg in s.items():
            if not isinstance(cfg, dict) or isinstance(cfg.get("score"), bool) or not isinstance(cfg.get("score"), (int, float)):
                raise Unusable(f"model.{sec}.{sig} needs a numeric 'score'")
    th = m.get("thresholds", DEFAULT_MODEL["thresholds"])
    if not isinstance(th, dict) or not all(isinstance(th.get(k), (int, float)) for k in ("hot", "sql", "mql")):
        raise Unusable("model.thresholds needs numeric hot, sql and mql")
    if not th["hot"] > th["sql"] > th["mql"]:
        raise Unusable("model.thresholds must satisfy hot > sql > mql")
    return m


def signals(model):
    return {s for sec in ("demographic", "behavioral", "negative") for s in model.get(sec, {})}


def word_match(values, text):
    t = text.lower()
    return any(re.search(r"\b" + re.escape(v.lower()) + r"\b", t) for v in values)


def score_lead(lead, model):
    total, det = 0, []
    for sig, cfg in model.get("demographic", {}).items():
        v = lead.get(sig)
        if v is None:
            continue
        ok = False
        if "values" in cfg and isinstance(v, str):
            ok = word_match(cfg["values"], v)
        elif "values" in cfg and isinstance(v, bool):
            ok = v
        elif "min" in cfg and "max" in cfg and not isinstance(v, bool):
            try:
                ok = cfg["min"] <= float(v) <= cfg["max"]
            except (TypeError, ValueError):
                ok = False
        if ok:
            total += cfg["score"]
            det.append({"signal": sig, "type": "demographic", "score": cfg["score"], "value": v})
    for kind in ("behavioral", "negative"):
        for sig, cfg in model.get(kind, {}).items():
            if lead.get(sig) is True:
                total += cfg["score"]
                det.append({"signal": sig, "type": kind, "score": cfg["score"]})
    th = model.get("thresholds", DEFAULT_MODEL["thresholds"])
    seg = "hot" if total >= th["hot"] else "sql" if total >= th["sql"] else "mql" if total >= th["mql"] else "nurture"
    return {"lead": str(lead.get("name") or lead.get("email") or "unnamed"), "total_score": total, "segment": seg,
            "details": det, "negative_signals": [d["signal"] for d in det if d["type"] == "negative"],
            "converted": lead.get("converted")}


def parse(data):
    leads = data if isinstance(data, list) else (data.get("leads") if isinstance(data, dict) else None)
    if not isinstance(leads, list) or not leads:
        raise Unusable('expected a non-empty JSON list of leads (or {"leads": [...]})')
    for i, l in enumerate(leads, 1):
        if not isinstance(l, dict):
            raise Unusable(f"lead #{i} is not an object: {json.dumps(l)[:60]}")
        if "converted" in l and not isinstance(l["converted"], bool):
            raise Unusable(f"lead #{i}: 'converted' must be true or false, got {json.dumps(l['converted'])}")
    return leads


def simulate(leads, model):
    known = signals(model) | META
    if not any(k in known - META for l in leads for k in l):
        raise Unusable("no lead has any field the model scores (e.g. " + ", ".join(sorted(signals(model))[:4]) + "); nothing to read")
    findings = []
    seen = {}
    for l in leads:
        for k in l:
            if k not in known:
                seen.setdefault(k, str(l.get("name") or l.get("email") or "unnamed"))
    ignored = sorted(seen)
    for k, who in seen.items():
        close = difflib.get_close_matches(k, sorted(signals(model)), n=1, cutoff=0.75)
        if close:
            findings.append({"severity": "high", "rule": "unrecognized-signal", "lead": who,
                             "quote": f"field '{k}' on lead '{who}' is not in the model and was ignored",
                             "fix": f"Rename '{k}' to '{close[0]}' in the lead data; those points are currently not counted."})
    results = [score_lead(l, model) for l in leads]
    segs = {s: sum(1 for r in results if r["segment"] == s) for s in ("hot", "sql", "mql", "nurture")}
    if len(results) >= 5:
        for s, c in segs.items():
            if c == len(results):
                findings.append({"severity": "medium", "rule": "no-discrimination", "lead": "(all)",
                                 "quote": f"all {c} leads landed in '{s}'",
                                 "fix": "Scores do not separate these leads. Check that signal fields are populated, then move thresholds so that segments split."})
    for r in results:
        if r["negative_signals"] and r["segment"] in ("hot", "sql"):
            findings.append({"severity": "high", "rule": "negative-signal-routed", "lead": r["lead"],
                             "quote": f"{r['lead']}: score {r['total_score']} ({r['segment']}) with {', '.join(r['negative_signals'])}",
                             "fix": f"Route {r['lead']} to nurture or suppress: add a rule that caps the segment at 'mql' when a negative signal fires."})
    validation = None
    labelled = [r for r in results if r["converted"] is not None]
    if labelled:
        hi = [r for r in labelled if r["segment"] in ("hot", "sql")]
        lo = [r for r in labelled if r["segment"] in ("mql", "nurture")]
        validation = {"labelled_leads": len(labelled), "high_segment_leads": len(hi), "low_segment_leads": len(lo),
                      "min_recommended_outcomes": MIN_OUTCOMES, "computable": bool(hi and lo)}
        if hi and lo:
            hr = sum(r["converted"] for r in hi) / len(hi) * 100
            lr = sum(r["converted"] for r in lo) / len(lo) * 100
            validation.update(high_conversion_pct=round(hr, 1), low_conversion_pct=round(lr, 1),
                              lift=round(hr / lr, 1) if lr > 0 else None)
            q = (f"hot+sql: {sum(r['converted'] for r in hi)}/{len(hi)} converted ({hr:.0f}%); "
                 f"mql+nurture: {sum(r['converted'] for r in lo)}/{len(lo)} ({lr:.0f}%)")
            if hr <= lr:
                findings.append({"severity": "high", "rule": "model-not-predictive", "lead": "(model)", "quote": q,
                                 "fix": "High scores do not convert better than low ones. Re-weight: raise points for signals common to converters (compare each signal's rate among converted vs not), lower the rest."})
            elif lr > 0 and hr / lr < 2:
                findings.append({"severity": "medium", "rule": "weak-lift", "lead": "(model)", "quote": q,
                                 "fix": f"Lift is {hr/lr:.1f}x, under the 2x working target (heuristic). Re-weight the signals that separate converters, then re-run."})
        else:
            findings.append({"severity": "medium", "rule": "validation-not-computable", "lead": "(model)",
                             "quote": f"{len(hi)} labelled leads in hot+sql, {len(lo)} in mql+nurture",
                             "fix": "Validation needs labelled leads on both sides of the 51-point line; add more outcomes or lower thresholds.sql."})
    order = {"high": 0, "medium": 1}
    findings.sort(key=lambda f: order[f["severity"]])
    results.sort(key=lambda r: r["total_score"], reverse=True)
    return {"read": {"leads": len(leads), "labelled_with_outcome": len(labelled), "ignored_fields": ignored},
            "segments": segs, "leads": results, "validation": validation, "findings": findings,
            "model_note": "point values and thresholds are internal heuristics unless you passed --model"}


def table(res):
    L = ["| Lead | Score | Segment | Signals |", "|---|---:|---|---|"]
    for r in res["leads"]:
        L.append(f"| {r['lead']} | {r['total_score']} | {r['segment']} | {', '.join(d['signal'] for d in r['details']) or '-'} |")
    return "\n".join(L)


def render(res, demo):
    n = len(res["findings"])
    r = res["read"]
    L = []
    if demo:
        L.append("DEMO DATA - not your leads")
    L.append(f"Read {r['leads']} leads ({r['labelled_with_outcome']} with outcome)."
             + (f" Ignored fields: {', '.join(r['ignored_fields'])}." if r["ignored_fields"] else ""))
    L.append("Segments: " + ", ".join(f"{k}={v}" for k, v in res["segments"].items()))
    v = res["validation"]
    if v and v["computable"]:
        lift = f"{v['lift']}x" if v["lift"] is not None else "undefined (low segment had 0 conversions)"
        L.append(f"Validation: high {v['high_conversion_pct']}% vs low {v['low_conversion_pct']}%, lift {lift}"
                 + (f"; only {v['labelled_leads']} labelled leads (want {v['min_recommended_outcomes']}+), directional only"
                    if v["labelled_leads"] < v["min_recommended_outcomes"] else ""))
    L.append("")
    L.append(table(res))
    L.append("")
    for f in res["findings"]:
        L.append(f"[{f['severity'].upper()}] {f['rule']}: {f['lead']}")
        L.append(f"  input: {f['quote']}")
        L.append(f"  fix:   {f['fix']}")
    if res["findings"]:
        L.append("")
        L.append("Next actions:")
        for i, a in enumerate(res["next_actions"], 1):
            L.append(f"  {i}. {a}")
    L.append("")
    L.append(f"({res['model_note']})")
    L.append("PASS: no findings" if not n else f"FIX {n} issue{'s' if n != 1 else ''}")
    return "\n".join(L)


def demo_data():
    return [
        {"name": "Alice VP", "title_match": "VP of Marketing", "company_size_fit": 200, "industry_fit": "saas", "pricing_page_visit": True, "demo_requested": True, "converted": True},
        {"name": "Carol Dev", "title_match": "Developer", "company_size_fit": 100, "industry_fit": "saas", "trial_started": True, "feature_used": True, "converted": False},
        {"name": "Dan Student", "title_match": "Student", "company_size_fit": 5, "student_email": True, "content_downloaded": True, "converted": False},
        {"name": "Frank Lead", "title_match": "Team Lead", "company_size_fit": 80, "industry_fit": "retail", "emails_opened_3plus": True, "converted": False},
    ]


def main():
    p = argparse.ArgumentParser(description="Score leads against a model and validate it against outcomes (JSON input)")
    p.add_argument("input", nargs="?", help="JSON file with leads")
    p.add_argument("--model", help="custom scoring model JSON (default: built-in heuristic model)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", dest="json_alias", help="alias for --format json")
    p.add_argument("--demo", action="store_true", help="run on built-in DEMO DATA")
    a = p.parse_args()
    fmt = "json" if a.json_alias else a.format

    def load(path):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, UnicodeDecodeError) as e:
            raise Unusable(f"cannot read {path}: {e.__class__.__name__}")
        except json.JSONDecodeError as e:
            raise Unusable(f"{path} is not valid JSON ({e.msg} at line {e.lineno})")
    try:
        model = check_model(load(a.model)) if a.model else DEFAULT_MODEL
        if a.demo:
            leads = parse(demo_data())
        elif a.input:
            leads = parse(load(a.input))
        else:
            raise Unusable("no input: pass a JSON file (or --demo)")
        res = simulate(leads, model)
    except Unusable as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)
    rules = [f["rule"] for f in res["findings"]]
    acts = []
    if "model-not-predictive" in rules or "weak-lift" in rules:
        acts.append("Re-weight the model against conversion outcomes and re-run this check.")
    if "unrecognized-signal" in rules:
        acts.append("Fix misspelled signal fields so their points count.")
    if "negative-signal-routed" in rules:
        acts.append("Cap segment at mql when a negative signal fires.")
    res["next_actions"] = acts[:3]
    res["artifact_markdown"] = table(res)
    res["verdict"] = "PASS" if not res["findings"] else f"FIX {len(res['findings'])} issues"
    if a.demo:
        res["demo"] = True
    print(json.dumps(res, indent=2) if fmt == "json" else render(res, a.demo))
    sys.exit(1 if res["findings"] else 0)


if __name__ == "__main__":
    main()
