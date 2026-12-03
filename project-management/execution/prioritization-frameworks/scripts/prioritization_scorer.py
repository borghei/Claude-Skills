#!/usr/bin/env python3
"""Prioritization Scorer - rank items with RICE, ICE, Opportunity, MoSCoW or a weighted matrix.

Reads a JSON file of items, scores them, ranks them and checks the inputs for the
mistakes that make a ranking untrustworthy (padded confidence, uniform impact, ties,
Must-Haves over 60% of effort, one dominant weight). Nothing is defaulted: a missing or
out-of-range field is an error naming the item and the field.

Usage:
    python3 prioritization_scorer.py --input items.json --framework rice
    python3 prioritization_scorer.py --input items.json --framework weighted --format json
    python3 prioritization_scorer.py --demo --framework ice      # labelled DEMO DATA

Exit codes: 0 ranked, no findings; 1 ranked, with findings; 2 unusable input.

Standard library only. No network.
"""

import argparse
import json
import math
import sys
import textwrap

SUPPORTED_FRAMEWORKS = ["rice", "ice", "opportunity", "moscow", "weighted"]
TOP_SHARE_LIMIT = 0.30   # heuristic from this skill's anti-patterns, not an external benchmark
MUST_EFFORT_LIMIT = 0.60  # MoSCoW rule of thumb (DSDM guidance): Musts <= 60% of effort


class InputError(Exception):
    """Unusable input; message is shown to the user as-is."""


def where(idx: int, item: dict) -> str:
    return f"item {idx + 1} ({item.get('name')!r})"


def get_name(idx: int, item: dict) -> str:
    name = item.get("name")
    if not isinstance(name, str) or not name.strip():
        raise InputError(f"item {idx + 1}: 'name' is required (non-empty text), got {name!r}")
    return name.strip()


def get_num(idx: int, item: dict, key: str, lo: float, hi: float | None = None, lo_open: bool = False) -> float:
    if key not in item:
        raise InputError(f"{where(idx, item)}: missing '{key}'")
    v = item[key]
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise InputError(f"{where(idx, item)}: '{key}' must be a number, got {v!r}")
    if not math.isfinite(v):
        raise InputError(f"{where(idx, item)}: '{key}' = {v} is not a finite number")
    bad_lo = v <= lo if lo_open else v < lo
    if bad_lo or (hi is not None and v > hi):
        rng = f"{'>' if lo_open else '>='} {lo}" + (f" and <= {hi}" if hi is not None else "")
        raise InputError(f"{where(idx, item)}: '{key}' = {v} is out of range (must be {rng})")
    return float(v)


def finding(item: str, rule: str, message: str, fix: str) -> dict:
    return {"item": item, "rule": rule, "message": message, "fix": fix}


def tie_findings(results: list[dict]) -> list[dict]:
    out = []
    for a, b in zip(results, results[1:]):
        if a["score"] == b["score"]:
            out.append(finding(
                f"{a['name']} / {b['name']}", "tie",
                f"'{a['name']}' and '{b['name']}' both score {a['score']}; their order is arbitrary",
                f"break the tie with a named criterion (e.g. strategic fit) and record it, or re-estimate one of: {a['name']}, {b['name']}"))
    return out


def uniform_top_findings(items: list[dict], key: str, framework: str) -> list[dict]:
    """More than 30% of items sharing the top value of `key` ranks nothing (heuristic)."""
    if len(items) < 4:
        return []
    vals = [i[key] for i in items]
    top = max(vals)
    share = vals.count(top) / len(vals)
    if share > TOP_SHARE_LIMIT:
        names = ", ".join(i["name"] for i in items if i[key] == top)
        return [finding(
            names, "uniform-impact",
            f"{vals.count(top)} of {len(vals)} items ({share:.0%}) share the top {key} = {top:g} ({names}); limit is {TOP_SHARE_LIMIT:.0%} (heuristic)",
            f"keep {key} = {top:g} only for items with behavioural or revenue evidence; lower the rest by one step")]
    return []


# ============================================================
# Framework Implementations
# ============================================================

def score_rice(items: list[dict], extra: dict) -> tuple[list[dict], list[dict]]:
    """RICE: (Reach * Impact * Confidence) / Effort. Confidence 0-1 fraction or 1-100 percent."""
    results, findings, unsourced = [], [], []
    for idx, item in enumerate(items):
        name = get_name(idx, item)
        reach = get_num(idx, item, "reach", 0)
        impact = get_num(idx, item, "impact", 0, 3, lo_open=True)
        conf = get_num(idx, item, "confidence", 0, 100, lo_open=True)
        effort = get_num(idx, item, "effort", 0, lo_open=True)
        if conf > 1:
            conf /= 100.0
        score = reach * impact * conf / effort
        src = item.get("confidence_source")
        if conf > 0.5 and not (isinstance(src, str) and src.strip()):
            unsourced.append((name, conf))
        results.append({"name": name, "score": round(score, 2), "impact": impact,
                        "details": {"reach": reach, "impact": impact, "confidence": round(conf, 4), "effort": effort},
                        "formula": f"({reach:g} * {impact:g} * {conf:.2f}) / {effort:g} = {score:.2f}"})
    results.sort(key=lambda x: x["score"], reverse=True)
    if unsourced:
        listed = ", ".join(f"'{n}' ({c:.0%})" for n, c in unsourced)
        findings.append(finding(
            ", ".join(n for n, _ in unsourced), "confidence-unsourced",
            f"{len(unsourced)} item(s) claim confidence above 50% with no 'confidence_source': {listed}; this skill caps unsourced confidence at 50%",
            "add \"confidence_source\" (the data or research behind it) to each, or set its confidence to 50"))
    findings += uniform_top_findings(results, "impact", "rice") + tie_findings(results)
    return results, findings


def score_ice(items: list[dict], extra: dict) -> tuple[list[dict], list[dict]]:
    """ICE: Impact * Confidence * Ease, each on a 1-10 scale."""
    results = []
    for idx, item in enumerate(items):
        name = get_name(idx, item)
        i = get_num(idx, item, "impact", 1, 10)
        c = get_num(idx, item, "confidence", 1, 10)
        e = get_num(idx, item, "ease", 1, 10)
        results.append({"name": name, "score": round(i * c * e, 2), "impact": i,
                        "details": {"impact": i, "confidence": c, "ease": e},
                        "formula": f"{i:g} * {c:g} * {e:g} = {i * c * e:.2f}"})
    results.sort(key=lambda x: x["score"], reverse=True)
    return results, uniform_top_findings(results, "impact", "ice") + tie_findings(results)


def score_opportunity(items: list[dict], extra: dict) -> tuple[list[dict], list[dict]]:
    """Opportunity: Importance (0-10) * (1 - Satisfaction). Satisfaction scale is top-level
    'satisfaction_scale': 1 (default, 0-1 fraction) or 10 (0-10 survey scale)."""
    scale = extra.get("satisfaction_scale", 1)
    if scale not in (1, 10) or isinstance(scale, bool):
        raise InputError(f"'satisfaction_scale' must be 1 or 10, got {scale!r}")
    results = []
    for idx, item in enumerate(items):
        name = get_name(idx, item)
        imp = get_num(idx, item, "importance", 0, 10)
        sat_raw = get_num(idx, item, "satisfaction", 0, scale)
        sat = sat_raw / scale
        score = imp * (1 - sat)
        results.append({"name": name, "score": round(score, 2),
                        "details": {"importance": imp, "satisfaction": round(sat, 4), "gap": round(1 - sat, 4)},
                        "formula": f"{imp:g} * (1 - {sat:.2f}) = {score:.2f}"})
    results.sort(key=lambda x: x["score"], reverse=True)
    findings = tie_findings(results)
    for r in results:
        if r["details"]["satisfaction"] >= 1 and r["details"]["importance"] > 0:
            findings.append(finding(
                r["name"], "fully-satisfied",
                f"'{r['name']}' has satisfaction 100%, so its opportunity score is 0 whatever its importance ({r['details']['importance']:g})",
                f"confirm the need is fully served; if satisfaction was entered on a 0-10 scale, add \"satisfaction_scale\": 10"))
    return results, findings


MOSCOW = {"must": "Must Have", "should": "Should Have", "could": "Could Have", "wont": "Won't Have"}


def score_moscow(items: list[dict], extra: dict) -> tuple[list[dict], list[dict]]:
    """MoSCoW: category is required and must be must/should/could/wont; effort optional, positive."""
    results = []
    for idx, item in enumerate(items):
        name = get_name(idx, item)
        raw = item.get("category")
        if not isinstance(raw, str):
            raise InputError(f"{where(idx, item)}: missing 'category' (must|should|could|wont)")
        key = raw.lower().replace("'", "").replace(" ", "").replace("have", "").replace("-", "")
        if key not in MOSCOW:
            raise InputError(f"{where(idx, item)}: 'category' = {raw!r} is not one of must, should, could, wont")
        effort = item.get("effort")
        if effort is not None:
            effort = get_num(idx, item, "effort", 0, lo_open=True)
        results.append({"name": name, "category": MOSCOW[key], "sort_order": list(MOSCOW).index(key),
                        "effort": effort, "details": {"category": key, "effort": effort}})
    results.sort(key=lambda x: (x["sort_order"], -(x["effort"] or 0)))
    findings = []
    no_effort = [r["name"] for r in results if r["effort"] is None]
    if no_effort:
        findings.append(finding(
            ", ".join(no_effort), "effort-missing",
            f"{len(no_effort)} item(s) have no effort ({', '.join(no_effort)}), so the Must-Have effort share cannot be checked",
            "add an \"effort\" estimate (same unit for every item) to each"))
    else:
        total = sum(r["effort"] for r in results)
        must = sum(r["effort"] for r in results if r["details"]["category"] == "must")
        if total and must / total > MUST_EFFORT_LIMIT:
            musts = ", ".join(r["name"] for r in results if r["details"]["category"] == "must")
            findings.append(finding(
                musts, "must-over-60",
                f"Must Haves are {must:g} of {total:g} effort ({must / total:.0%}); the rule of thumb is at most {MUST_EFFORT_LIMIT:.0%}",
                f"move the lowest-evidence Must (of: {musts}) to Should until Musts are <= {MUST_EFFORT_LIMIT:.0%} of effort"))
    if len(results) >= 4 and len({r["category"] for r in results}) == 1:
        findings.append(finding(
            "all items", "single-bucket",
            f"all {len(results)} items are '{results[0]['category']}'; MoSCoW sorted nothing",
            "force at least one item into each of Should, Could and Won't"))
    return results, findings


def score_weighted(items: list[dict], extra: dict) -> tuple[list[dict], list[dict]]:
    """Weighted matrix: top-level 'criteria' (name, weight > 0) is required; item 'scores' 0-10 for each."""
    criteria = extra.get("criteria")
    if not isinstance(criteria, list) or not criteria:
        raise InputError("weighted needs a top-level non-empty 'criteria' list of {\"name\", \"weight\"} (no defaults are assumed)")
    names, weights = [], []
    for n, c in enumerate(criteria):
        if not isinstance(c, dict) or not isinstance(c.get("name"), str) or not c["name"].strip():
            raise InputError(f"criterion {n + 1}: needs a text 'name'")
        w = c.get("weight")
        if isinstance(w, bool) or not isinstance(w, (int, float)) or w <= 0:
            raise InputError(f"criterion {c['name']!r}: 'weight' must be a number > 0, got {w!r}")
        if c["name"] in names:
            raise InputError(f"criterion {c['name']!r} is listed twice")
        names.append(c["name"])
        weights.append(float(w))
    total_w = sum(weights)
    norm = [w / total_w for w in weights]
    results = []
    for idx, item in enumerate(items):
        name = get_name(idx, item)
        sc = item.get("scores")
        if not isinstance(sc, dict):
            raise InputError(f"{where(idx, item)}: missing 'scores' object")
        total, breakdown = 0.0, {}
        for cname, w in zip(names, norm):
            if cname not in sc:
                raise InputError(f"{where(idx, item)}: 'scores' has no '{cname}'")
            raw = sc[cname]
            if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not 0 <= raw <= 10:
                raise InputError(f"{where(idx, item)}: scores.{cname} = {raw!r} must be a number from 0 to 10")
            total += raw * w
            breakdown[cname] = {"raw": raw, "weight": round(w, 4), "weighted": round(raw * w, 4)}
        results.append({"name": name, "score": round(total, 2), "details": breakdown})
    results.sort(key=lambda x: x["score"], reverse=True)
    findings = tie_findings(results)
    for cname, w in zip(names, norm):
        if w > 0.5 and len(names) > 1:
            findings.append(finding(
                cname, "dominant-weight",
                f"criterion '{cname}' carries {w:.0%} of the total weight; the other criteria cannot change the order much (heuristic: > 50%)",
                f"lower the weight of '{cname}' below half of the total, or drop the other criteria and rank on it alone"))
    return results, findings


# ============================================================
# Demo Data
# ============================================================

DEMO_DATA = {
    "rice": {
        "items": [
            {"name": "Advanced search", "reach": 5000, "impact": 2, "confidence": 80, "confidence_source": "demo: search logs", "effort": 3},
            {"name": "Mobile app", "reach": 8000, "impact": 3, "confidence": 50, "effort": 8},
            {"name": "SSO integration", "reach": 1200, "impact": 2, "confidence": 90, "confidence_source": "demo: 12 customer requests", "effort": 2},
            {"name": "Dashboard redesign", "reach": 6000, "impact": 1, "confidence": 70, "confidence_source": "demo: usability test", "effort": 4},
            {"name": "API rate limiting", "reach": 300, "impact": 2, "confidence": 95, "confidence_source": "demo: incident reports", "effort": 1},
        ],
    },
    "ice": {
        "items": [
            {"name": "Advanced search", "impact": 8, "confidence": 7, "ease": 5},
            {"name": "Mobile app", "impact": 9, "confidence": 5, "ease": 3},
            {"name": "SSO integration", "impact": 6, "confidence": 9, "ease": 7},
            {"name": "Dashboard redesign", "impact": 5, "confidence": 6, "ease": 6},
            {"name": "API rate limiting", "impact": 7, "confidence": 9, "ease": 8},
        ],
    },
    "opportunity": {
        "items": [
            {"name": "Finding products quickly", "importance": 9, "satisfaction": 0.3},
            {"name": "Comparing prices", "importance": 7, "satisfaction": 0.8},
            {"name": "Tracking order status", "importance": 8, "satisfaction": 0.6},
            {"name": "Managing returns", "importance": 6, "satisfaction": 0.4},
            {"name": "Saving favorites", "importance": 5, "satisfaction": 0.7},
        ],
    },
    "moscow": {
        "items": [
            {"name": "User authentication", "category": "must", "effort": 3},
            {"name": "Data export", "category": "should", "effort": 2},
            {"name": "Dark mode", "category": "could", "effort": 1},
            {"name": "Payment processing", "category": "must", "effort": 5},
            {"name": "Social login", "category": "could", "effort": 2},
            {"name": "Blockchain integration", "category": "wont", "effort": 8},
            {"name": "Search functionality", "category": "must", "effort": 4},
            {"name": "Email notifications", "category": "should", "effort": 2},
        ],
    },
    "weighted": {
        "items": [
            {
                "name": "Advanced search",
                "scores": {"customer_impact": 9, "revenue_potential": 7, "feasibility": 6, "strategic_alignment": 8},
            },
            {
                "name": "Mobile app",
                "scores": {"customer_impact": 8, "revenue_potential": 9, "feasibility": 4, "strategic_alignment": 7},
            },
            {
                "name": "SSO integration",
                "scores": {"customer_impact": 5, "revenue_potential": 8, "feasibility": 8, "strategic_alignment": 6},
            },
            {
                "name": "Dashboard redesign",
                "scores": {"customer_impact": 7, "revenue_potential": 4, "feasibility": 7, "strategic_alignment": 5},
            },
        ],
        "criteria": [
            {"name": "customer_impact", "weight": 0.3},
            {"name": "revenue_potential", "weight": 0.25},
            {"name": "feasibility", "weight": 0.25},
            {"name": "strategic_alignment", "weight": 0.2},
        ],
    },
}


# ============================================================
# Formatting
# ============================================================

def format_text_report(results: list[dict], findings: list[dict], framework: str, demo: bool) -> str:
    lines = []
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    lines.append(f"{verdict}: {framework.upper()} ranking of {len(results)} items")
    if demo:
        lines.append("DEMO DATA: built-in sample, not your input")
    lines.append(f"Read: {len(results)} items, all parsed")
    lines.append("")
    if framework == "moscow":
        current = None
        for i, r in enumerate(results, 1):
            if r["category"] != current:
                current = r["category"]
                lines.append(f"  [{current}]")
            eff = f"  (effort: {r['effort']:g})" if r.get("effort") is not None else ""
            lines.append(f"    {i}. {r['name']}{eff}")
    else:
        for i, r in enumerate(results, 1):
            lines.append(f"  {i}. {r['name']}  score {r['score']}")
            if "formula" in r:
                lines.append(f"     {r['formula']}")
            if framework == "weighted":
                for crit, v in r["details"].items():
                    lines.append(f"       {crit}: {v['raw']:g} x {v['weight']} = {v['weighted']}")
    lines.append("")
    if findings:
        lines.append("Findings:")
        for f in findings:
            lines.append(f"  [{f['rule']}] {f['message']}")
            lines.append(f"      fix: {f['fix']}")
        lines.append("")
        lines.append("Next actions:")
        for n, f in enumerate(findings[:3], 1):
            lines.append(f"  {n}. {f['fix']}")
        lines.append("")
    lines.append(verdict)
    return "\n".join(lines)


# ============================================================
# CLI
# ============================================================

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Score and rank items using prioritization frameworks.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent("""\
            Supported frameworks:
              rice         (Reach * Impact * Confidence) / Effort
              ice          Impact * Confidence * Ease
              opportunity  Importance * (1 - Satisfaction)
              moscow       Must/Should/Could/Won't categorization
              weighted     Weighted Decision Matrix with custom criteria

            Exit codes: 0 ranked clean, 1 ranked with findings, 2 unusable input.

            Examples:
              python prioritization_scorer.py --demo --framework rice
              python prioritization_scorer.py --demo --framework opportunity --format json
              python prioritization_scorer.py --input items.json --framework ice
        """),
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--input",
        help="Path to JSON file containing items to score",
    )
    group.add_argument(
        "--demo",
        action="store_true",
        help="Score built-in sample data for the selected framework (output labelled DEMO DATA)",
    )
    parser.add_argument(
        "--framework",
        required=True,
        choices=SUPPORTED_FRAMEWORKS,
        help="Prioritization framework to use",
    )
    parser.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
        help="Output format: text (default) or json",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if args.demo:
        data = DEMO_DATA[args.framework]
    else:
        try:
            with open(args.input, "r", encoding="utf-8") as f:
                data = json.load(f)
        except OSError as e:
            print(f"error: cannot read {args.input}: {e.strerror or e}", file=sys.stderr)
            return 2
        except ValueError as e:
            print(f"error: invalid JSON in {args.input}: {e}", file=sys.stderr)
            return 2

    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list) or not items or not all(isinstance(i, dict) for i in items):
        print("error: input must be a JSON object with a non-empty 'items' list of objects", file=sys.stderr)
        return 2

    scorers = {"rice": score_rice, "ice": score_ice, "opportunity": score_opportunity,
               "moscow": score_moscow, "weighted": score_weighted}
    try:
        results, findings = scorers[args.framework](items, data)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    if args.format == "json":
        for r in results:
            r.pop("impact", None)
        print(json.dumps({"framework": args.framework, "demo": args.demo,
                          "verdict": "PASS" if not findings else f"FIX {len(findings)} issues",
                          "items_read": len(results), "results": results, "findings": findings}, indent=2))
    else:
        print(format_text_report(results, findings, args.framework, args.demo))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
