#!/usr/bin/env python3
"""Feature Prioritizer - rank a backlog with RICE, ICE or caller-supplied weights.

Reads a JSON file: {"company": "...", "features": [{"name", "reach", "impact",
"confidence", "effort", ...}]}. Features missing a required field are listed as
skipped, never scored with a default. Findings flag scoring anomalies.

Usage:
    python3 feature_prioritizer.py features.json
    python3 feature_prioritizer.py --input features.json --method ice --format json

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import sys

from cpo_common import InputError, add_common_args, number, run

REQUIRED = {
    "rice": ["reach", "impact", "confidence", "effort"],
    "ice": ["impact", "confidence", "effort"],
}
HEURISTIC = "internal heuristic"


def score(method, f, weights):
    conf = f["confidence"] / 100
    if method == "rice":
        return round(f["reach"] * f["impact"] * conf / f["effort"], 1)
    if method == "ice":
        # ease is effort inverted on a 10-point scale
        return round(f["impact"] * conf * (10 / f["effort"]), 1)
    return round(sum(f[d] * w for d, w in weights.items()), 1)


def analyze(data, args):
    method = args.method
    raw = data.get("features")
    if not isinstance(raw, list) or not raw:
        raise InputError('"features" must be a non-empty list')
    weights = {}
    required = REQUIRED.get(method)
    if method == "weighted":
        weights = data.get("weights")
        if not isinstance(weights, dict) or not weights:
            raise InputError('method "weighted" needs a "weights" object in the input, e.g. {"impact": 0.6, "reach": 0.4}')
        for d, w in weights.items():
            number(w, f'weights["{d}"]')
        required = list(weights)

    scored, skipped, findings = [], [], []
    seen = set()
    for i, f in enumerate(raw, 1):
        if isinstance(f, dict) and isinstance(f.get("name"), str):
            key = f["name"].strip().lower()
            if key in seen:
                findings.append({
                    "feature": f["name"], "rule": "duplicate_name",
                    "quote": f'features[{i}] name "{f["name"]}" appears more than once',
                    "threshold": "feature names must be unique",
                    "fix": f'merge the duplicate "{f["name"]}" entries or rename one so each backlog item is ranked once',
                })
            seen.add(key)
        if not isinstance(f, dict):
            raise InputError(f"features[{i}] must be an object")
        name = f.get("name")
        if not isinstance(name, str) or not name.strip():
            raise InputError(f"features[{i}] has no \"name\"")
        missing = [k for k in required if k not in f]
        if missing:
            skipped.append({"name": name, "missing": missing})
            findings.append({
                "feature": name, "rule": "missing_field",
                "quote": f"missing: {', '.join(missing)}",
                "threshold": f"{method} needs {', '.join(required)}",
                "fix": f'add {", ".join(chr(34) + m + chr(34) for m in missing)} to "{name}" or drop it from the backlog',
            })
            continue
        for k in required:
            number(f[k], f'"{name}".{k}')
        number(f.get("confidence", 100), f'"{name}".confidence', 0, 100)
        if "effort" in f and f["effort"] <= 0:
            raise InputError(f'"{name}".effort = {f["effort"]} must be greater than 0')
        entry = {"name": name, "category": f.get("category", "uncategorized"),
                 "owner": f.get("owner"), "inputs": {k: f[k] for k in required}}
        entry["score"] = score(method, f, weights)
        entry["effort"] = f.get("effort")
        entry["confidence"] = f.get("confidence")
        entry["impact"] = f.get("impact")
        scored.append(entry)

    if not scored:
        raise InputError("no feature has all required fields for method " + method)

    scored.sort(key=lambda e: (-e["score"], e["name"]))
    for r, e in enumerate(scored, 1):
        e["rank"] = r

    avg = sum(e["score"] for e in scored) / len(scored)
    if len(scored) >= 3:
        for e in scored:
            if avg > 0 and e["score"] > 3 * avg:
                findings.append({
                    "feature": e["name"], "rule": "outlier_high",
                    "quote": f'score {e["score"]} vs average {avg:.1f}',
                    "threshold": f"> 3x average ({HEURISTIC})",
                    "fix": f're-check the inputs for "{e["name"]}"; if reach or impact is an estimate, lower confidence and re-run',
                })
    confs = [e["confidence"] for e in scored if e["confidence"] is not None]
    if len(scored) > 3 and len(confs) == len(scored) and len(set(confs)) == 1:
        findings.append({
            "feature": "ALL", "rule": "uniform_confidence",
            "quote": f"every feature has confidence {confs[0]}%",
            "threshold": f"more than 3 features with one identical value ({HEURISTIC})",
            "fix": "score confidence per feature from evidence (interviews, usage data, prototype test); 100 = measured, 50 = one signal, 20 = a hunch",
        })
    for e in scored:
        if e["impact"] is not None and e["confidence"] is not None and e["impact"] >= 8 and e["confidence"] < 50:
            findings.append({
                "feature": e["name"], "rule": "risky_bet",
                "quote": f'impact {e["impact"]}, confidence {e["confidence"]}%',
                "threshold": f"impact >= 8 with confidence < 50% ({HEURISTIC})",
                "fix": f'run a cheap test for "{e["name"]}" (prototype or fake door) before committing the full effort',
            })

    cats = {}
    for e in scored:
        c = cats.setdefault(e["category"], {"count": 0, "avg_score": 0.0, "features": []})
        c["count"] += 1
        c["features"].append(e["name"])
        c["avg_score"] += e["score"]
    for c in cats.values():
        c["avg_score"] = round(c["avg_score"] / c["count"], 1)

    actions = []
    for f in findings:
        if f["fix"] not in actions:
            actions.append(f["fix"])
    return {
        "company": data.get("company"),
        "method": method,
        "read": {"features_in_file": len(raw), "scored": len(scored), "skipped": len(skipped)},
        "ranked_features": scored,
        "skipped": skipped,
        "by_category": cats,
        "findings": findings,
        "next_actions": actions[:3],
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
    }


def render(r):
    L = [f"{r['verdict']}  method={r['method'].upper()}  company={r['company'] or 'not given'}",
         f"Read: {r['read']['features_in_file']} features, {r['read']['scored']} scored, {r['read']['skipped']} skipped (missing fields)",
         "", "## Ranked backlog", "", "| # | Feature | Score | Category |", "|---|---|---|---|"]
    for e in r["ranked_features"]:
        L.append(f"| {e['rank']} | {e['name']} | {e['score']} | {e['category']} |")
    if r["findings"]:
        L += ["", "## Findings"]
        for f in r["findings"]:
            L.append(f"- [{f['rule']}] {f['feature']}: {f['quote']} (rule: {f['threshold']})")
            L.append(f"  Fix: {f['fix']}")
    if r["next_actions"]:
        L += ["", "## Next actions"] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="Rank features with RICE, ICE or weighted scoring. Exit 0 clean, 1 findings, 2 bad input.")
    add_common_args(p, "a features file")
    p.add_argument("--method", choices=["rice", "ice", "weighted"], default="rice", help="scoring method (default rice; weighted needs a weights object in the input)")
    run(p, analyze, render)


if __name__ == "__main__":
    main()
