#!/usr/bin/env python3
"""
rubric_scorer.py - score LLM/agent outputs against a weighted rubric.

Reads a JSON file of per-criterion scores that you (or your judges) already
collected, then computes per-item weighted totals, per-criterion means,
pass/fail vs thresholds, and where graders disagree. It does NOT call a model.

Input JSON shape:
{
  "criteria": [
    {"name": "accuracy", "weight": 0.5, "threshold": 3.0, "scale_max": 5}
  ],
  "pass_threshold": 3.5,
  "items": [
    {"id": "item-1", "scores": {"accuracy": {"judgeA": 4, "judgeB": 5}}}
  ]
}

Rules:
  * "name" and "scale_max" are required; "weight" defaults to 1.0 (normalized to sum 1).
  * every score must be a number in [0, scale_max].
  * an item missing a criterion is INCOMPLETE: no weighted total, reported as a finding.
  * a cell whose graders differ by >= 40% of scale_max is flagged (internal heuristic,
    2 points on a 1-5 scale).

Exit codes: 0 all items pass, no findings; 1 findings; 2 unusable input.
"""
import argparse
import json
import sys
from statistics import mean

DISAGREE_FRACTION = 0.4  # heuristic


class InputError(Exception):
    pass


def _num(v, where):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise InputError(f"{where}: score {v!r} is not a number")
    return float(v)


def _grader_values(cell, where):
    if isinstance(cell, dict):
        pairs = [(str(k), _num(v, f"{where}/{k}")) for k, v in cell.items()]
    elif isinstance(cell, (list, tuple)):
        pairs = [(f"grader{i + 1}", _num(v, where)) for i, v in enumerate(cell)]
    else:
        pairs = [("grader", _num(cell, where))]
    if not pairs:
        raise InputError(f"{where}: no scores")
    return pairs


def validate(data):
    if not isinstance(data, dict):
        raise InputError("input JSON must be an object with 'criteria' and 'items'")
    crit = data.get("criteria")
    items = data.get("items")
    if not isinstance(crit, list) or not crit:
        raise InputError("'criteria' must be a non-empty list")
    if not isinstance(items, list) or not items:
        raise InputError("'items' must be a non-empty list (nothing to score)")
    seen = set()
    for i, c in enumerate(crit):
        if not isinstance(c, dict) or not isinstance(c.get("name"), str) or not c["name"]:
            raise InputError(f"criteria[{i}]: needs a text 'name'")
        if c["name"] in seen:
            raise InputError(f"criteria[{i}]: duplicate criterion {c['name']!r}")
        seen.add(c["name"])
        if "scale_max" not in c:
            raise InputError(f"criterion {c['name']!r}: 'scale_max' is required")
        sm = _num(c["scale_max"], f"criterion {c['name']!r} scale_max")
        if sm <= 0:
            raise InputError(f"criterion {c['name']!r}: scale_max must be > 0")
        w = _num(c.get("weight", 1.0), f"criterion {c['name']!r} weight")
        if w < 0:
            raise InputError(f"criterion {c['name']!r}: weight must be >= 0")
        if c.get("threshold") is not None:
            _num(c["threshold"], f"criterion {c['name']!r} threshold")
    if sum(float(c.get("weight", 1.0)) for c in crit) <= 0:
        raise InputError("weights sum to 0")
    if data.get("pass_threshold") is not None:
        _num(data["pass_threshold"], "pass_threshold")
    ids = set()
    for i, it in enumerate(items):
        if not isinstance(it, dict) or not isinstance(it.get("scores"), dict):
            raise InputError(f"items[{i}]: needs a 'scores' object")
        iid = it.get("id", f"item-{i + 1}")
        if iid in ids:
            raise InputError(f"items[{i}]: duplicate id {iid!r}")
        ids.add(iid)
        known = {c["name"]: float(c["scale_max"]) for c in crit}
        for n, cell in it["scores"].items():
            if n not in known:
                raise InputError(f"item {iid!r}: score for unknown criterion {n!r}")
            for g, v in _grader_values(cell, f"item {iid!r}/{n}"):
                if v < 0 or v > known[n]:
                    raise InputError(f"item {iid!r}/{n}/{g}: score {v:g} outside 0..{known[n]:g}")


def score(data):
    criteria = data["criteria"]
    names = [c["name"] for c in criteria]
    raw_w = {c["name"]: float(c.get("weight", 1.0)) for c in criteria}
    wsum = sum(raw_w.values())
    weights = {k: v / wsum for k, v in raw_w.items()}
    thresholds = {c["name"]: c.get("threshold") for c in criteria}
    scale = {c["name"]: float(c["scale_max"]) for c in criteria}
    pass_threshold = data.get("pass_threshold")

    items_out, findings = [], []
    agree_cells = exact_cells = 0
    spreads = []
    crit_means = {n: [] for n in names}
    single_grader = 0

    for idx, item in enumerate(data["items"]):
        iid = item.get("id", f"item-{idx + 1}")
        scores = item["scores"]
        per_crit, crit_pass, missing = {}, {}, []
        weighted = 0.0
        for n in names:
            if n not in scores:
                missing.append(n)
                continue
            pairs = _grader_values(scores[n], "")
            vals = [v for _, v in pairs]
            m = mean(vals)
            per_crit[n] = round(m, 4)
            crit_means[n].append(m)
            weighted += weights[n] * m
            thr = thresholds[n]
            if thr is not None:
                crit_pass[n] = m >= float(thr)
                if not crit_pass[n]:
                    findings.append({
                        "item": iid, "rule": "criterion-below-threshold", "criterion": n,
                        "quote": f"{n} = {m:g} (threshold {float(thr):g})",
                        "fix": f"raise {n} on {iid} from {m:g} to >= {float(thr):g}: rewrite the output so it meets the {n} anchor, then re-grade",
                    })
            if len(vals) == 1:
                single_grader += 1
            else:
                agree_cells += 1
                if max(vals) == min(vals):
                    exact_cells += 1
                spread = max(vals) - min(vals)
                spreads.append(spread / scale[n])
                if spread >= DISAGREE_FRACTION * scale[n]:
                    hi = max(pairs, key=lambda p: p[1])
                    lo = min(pairs, key=lambda p: p[1])
                    findings.append({
                        "item": iid, "rule": "judge-disagreement", "criterion": n,
                        "quote": f"{n}: {hi[0]}={hi[1]:g} vs {lo[0]}={lo[1]:g} (spread {spread:g} of {scale[n]:g})",
                        "fix": f"add a written anchor example for {n} at {lo[1]:g} and {hi[1]:g}, have a third grader adjudicate {iid}, then re-score",
                    })

        complete = not missing
        total = round(weighted, 4) if complete else None
        overall = None
        if not complete:
            findings.append({
                "item": iid, "rule": "incomplete-item", "criterion": ",".join(missing),
                "quote": f"no score for: {', '.join(missing)}",
                "fix": f"grade {', '.join(missing)} for {iid}; the item is left unscored until then",
            })
        else:
            if pass_threshold is not None:
                overall = weighted >= float(pass_threshold)
                if not overall:
                    findings.append({
                        "item": iid, "rule": "below-pass-threshold", "criterion": "",
                        "quote": f"weighted total {weighted:.2f} < pass_threshold {float(pass_threshold):g}",
                        "fix": f"lift the weakest weighted criterion on {iid} by {(float(pass_threshold) - weighted):.2f} points (weighted) or review the output",
                    })
            if any(v is False for v in crit_pass.values()):
                overall = False
        items_out.append({"id": iid, "complete": complete, "weighted_total": total,
                          "per_criterion": per_crit, "criterion_pass": crit_pass, "pass": overall})

    scored = [i for i in items_out if i["weighted_total"] is not None]
    judged = [i for i in items_out if i["pass"] is not None]
    summary = {
        "n_items": len(items_out),
        "n_complete": len(scored),
        "weights_normalized": {k: round(v, 4) for k, v in weights.items()},
        "mean_weighted_total": round(mean(i["weighted_total"] for i in scored), 4) if scored else None,
        "per_criterion_mean": {n: round(mean(v), 4) for n, v in crit_means.items() if v},
        "pass_rate": round(mean(1.0 if i["pass"] else 0.0 for i in judged), 4) if judged else None,
        "inter_rater_agreement": {
            "multi_grader_cells": agree_cells,
            "single_grader_cells": single_grader,
            "exact_agreement_rate": round(exact_cells / agree_cells, 4) if agree_cells else None,
            "mean_spread_fraction_of_scale": round(mean(spreads), 4) if spreads else None,
        },
    }
    return {"summary": summary, "items": items_out, "findings": findings}


def _next_actions(findings):
    rank = ["incomplete-item", "criterion-below-threshold", "judge-disagreement", "below-pass-threshold"]
    out, seen = [], set()
    for r in rank:
        for f in findings:
            if f["rule"] == r and r not in seen:
                seen.add(r)
                out.append(f["fix"])
    return out[:3]


def _print_human(result):
    s = result["summary"]
    print("== Rubric Scoring ==")
    print(f"read: {s['n_items']} items ({s['n_complete']} complete), {len(s['weights_normalized'])} criteria")
    print(f"mean weighted total : {s['mean_weighted_total']}")
    if s["pass_rate"] is not None:
        print(f"pass rate           : {s['pass_rate'] * 100:.1f}%")
    print("per-criterion mean  :")
    for k, v in s["per_criterion_mean"].items():
        print(f"    {k:<16} {v}  (weight {s['weights_normalized'][k]})")
    ira = s["inter_rater_agreement"]
    if ira["multi_grader_cells"]:
        print(f"agreement: {ira['multi_grader_cells']} multi-grader cells, exact {ira['exact_agreement_rate']}, "
              f"mean spread {ira['mean_spread_fraction_of_scale']} of scale")
    else:
        print("agreement: n/a (need >= 2 graders per cell)")
    if ira["single_grader_cells"]:
        print(f"note: {ira['single_grader_cells']} cells have one grader; agreement is unchecked there")
    print("per-item:")
    for it in result["items"]:
        flag = "INCOMPLETE" if not it["complete"] else ("" if it["pass"] is None else ("PASS" if it["pass"] else "FAIL"))
        tot = "n/a" if it["weighted_total"] is None else it["weighted_total"]
        print(f"    {str(it['id']):<20} total={str(tot):<8} {flag}")
    f = result["findings"]
    if f:
        print("\nfindings:")
        for x in f:
            print(f"  [{x['rule']}] {x['item']}: {x['quote']}\n      fix: {x['fix']}")
        print("\nnext actions:")
        for i, a in enumerate(_next_actions(f), 1):
            print(f"  {i}. {a}")
        print(f"\nFIX {len(f)} issue{'s' if len(f) != 1 else ''}")
    else:
        print("\nPASS")


def main(argv=None):
    p = argparse.ArgumentParser(description="Score outputs against a weighted rubric. Exit 0 clean, 1 findings, 2 unusable input.")
    p.add_argument("input", nargs="?", help="rubric scores JSON (or use --data)")
    p.add_argument("--data", help="rubric scores JSON (alias for the positional argument)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    args = p.parse_args(argv)
    path = args.data or args.input
    if not path:
        print("error: give a rubric scores JSON file", file=sys.stderr)
        return 2
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        validate(data)
    except (OSError, UnicodeDecodeError) as exc:
        print(f"error: could not read {path}: {exc}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print(f"error: {path} is not valid JSON: {exc}", file=sys.stderr)
        return 2
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    result = score(data)
    result["verdict"] = "PASS" if not result["findings"] else f"FIX {len(result['findings'])} issues"
    result["next_actions"] = _next_actions(result["findings"])
    if args.json or args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        _print_human(result)
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
