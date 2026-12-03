#!/usr/bin/env python3
"""Competitor Scorer.

Score competitors on the 12-dimension rubric (1-5) from the analyst's own
scores and evidence notes. Reports unscored dimensions, scores without
evidence and out-of-range values as findings; never fills a missing score.

Input JSON:
  {"competitors": [{"name": "...", "you": true,
                    "scores": {"features": 4, ...},
                    "evidence": {"features": "source or observation", ...}}]}

Exit codes: 0 clean, 1 findings, 2 unusable input.
"""

import argparse
import json
import sys

DIMENSIONS = {
    "features": "Features", "pricing": "Pricing", "ux_design": "UX / Design",
    "performance": "Performance", "documentation": "Documentation",
    "support": "Support", "integrations": "Integrations", "security": "Security",
    "scalability": "Scalability", "brand": "Brand", "community": "Community",
    "innovation": "Innovation",
}
MIN_EVIDENCE_CHARS = 10  # internal heuristic: shorter notes are not evidence


class InputError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        print(f"ERROR: {message}", file=sys.stderr)
        sys.exit(2)


def load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        raise InputError(f"cannot read {path}: {e.strerror or e}")
    except UnicodeDecodeError:
        raise InputError(f"{path} is not UTF-8 text")
    if not text.strip():
        raise InputError(f"{path} is empty")
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise InputError(f"{path} is not valid JSON ({e})")


def parse_weights(raw):
    if raw is None:
        return {d: 1.0 for d in DIMENSIONS}
    try:
        w = json.loads(raw)
    except json.JSONDecodeError:
        raise InputError("--weights is not valid JSON")
    if not isinstance(w, dict) or not w:
        raise InputError("--weights must be a JSON object like {\"pricing\": 2}")
    for k, v in w.items():
        if k not in DIMENSIONS:
            raise InputError(f"--weights: unknown dimension '{k}' (valid: {', '.join(DIMENSIONS)})")
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
            raise InputError(f"--weights: '{k}' must be a number >= 0, got {v!r}")
    full = {d: float(w.get(d, 0.0)) for d in DIMENSIONS}
    if sum(full.values()) <= 0:
        raise InputError("--weights: at least one weight must be > 0")
    return full


def analyse(data, weights):
    if not isinstance(data, dict) or not isinstance(data.get("competitors"), list) or not data["competitors"]:
        raise InputError('expected {"competitors": [ ... ]} with at least one competitor')
    findings = []
    cards = []
    templ = {}
    seen = set()
    for idx, comp in enumerate(data["competitors"]):
        if not isinstance(comp, dict) or not str(comp.get("name", "")).strip():
            raise InputError(f"competitors[{idx}] needs a non-empty \"name\"")
        name = str(comp["name"]).strip()
        if name.lower() in seen:
            raise InputError(f"duplicate competitor name '{name}'")
        seen.add(name.lower())
        scores = comp.get("scores")
        if not isinstance(scores, dict) or not scores:
            raise InputError(f"'{name}' has no \"scores\" object")
        evidence = comp.get("evidence") if isinstance(comp.get("evidence"), dict) else {}
        for k in scores:
            if k not in DIMENSIONS:
                raise InputError(f"'{name}': unknown dimension '{k}' (valid: {', '.join(DIMENSIONS)})")
        dims = []
        unscored = []
        for dim, label in DIMENSIONS.items():
            if dim not in scores or scores[dim] is None:
                unscored.append(label)
                continue
            s = scores[dim]
            if isinstance(s, bool) or not isinstance(s, (int, float)):
                raise InputError(f"'{name}': score for {dim} must be a number, got {s!r}")
            ev = str(evidence.get(dim, "")).strip()
            if s < 1 or s > 5:
                findings.append({
                    "competitor": name, "dimension": label, "rule": "score-range",
                    "quote": f"{dim}: {s}",
                    "detail": "score outside the 1-5 rubric scale; excluded from totals",
                    "fix": f"Re-score {label} for {name} between 1 and 5 using the rubric in SKILL.md."})
                continue
            if len(ev) < MIN_EVIDENCE_CHARS:
                findings.append({
                    "competitor": name, "dimension": label, "rule": "score-needs-evidence",
                    "quote": f"{dim}: {s}" + (f" (evidence: \"{ev}\")" if ev else " (no evidence)"),
                    "detail": f"score has under {MIN_EVIDENCE_CHARS} characters of evidence (internal heuristic)",
                    "fix": f"Add to evidence.{dim} the page, review or doc that justifies {s}/5, e.g. a URL and what it shows."})
            if ev:
                norm = ev.lower().replace(name.lower(), "<name>").replace(dim.lower(), "<dim>").replace(label.lower(), "<dim>")
                templ.setdefault(norm, []).append((name, label, ev))
            dims.append({"dimension": dim, "label": label, "score": s, "evidence": ev})
        if unscored:
            findings.append({
                "competitor": name, "dimension": ", ".join(unscored), "rule": "unscored-dimensions",
                "quote": f"{len(unscored)} of 12 dimensions have no score",
                "detail": "missing scores are left out of totals, not counted as zero",
                "fix": f"Score {', '.join(unscored)} for {name}, or accept that its total covers {12 - len(unscored)} of 12 dimensions."})
        wsum = sum(weights[d["dimension"]] for d in dims)
        if dims and wsum > 0:
            weighted = sum(d["score"] * weights[d["dimension"]] for d in dims) / wsum
        else:
            weighted = None
        cards.append({
            "name": name, "you": bool(comp.get("you", False)), "order": idx,
            "scored_dimensions": len(dims), "unscored": unscored,
            "raw_total": sum(d["score"] for d in dims),
            "max_possible": 5 * len(dims),
            "weighted_average": round(weighted, 2) if weighted is not None else None,
            "dimensions": dims,
        })
    for norm, hits in templ.items():
        if len(hits) >= 3:
            findings.append({
                "competitor": "all", "dimension": "-", "rule": "canned-evidence",
                "quote": f"{len(hits)} entries share one template: \"{hits[0][2]}\"",
                "detail": "the same sentence with only the name or dimension swapped is not an observation",
                "fix": "Replace each with the specific page, review or doc you looked at for that score."})
    yous = [c for c in cards if c["you"]]
    if len(yous) > 1:
        raise InputError('only one competitor may have "you": true')
    me = yous[0] if yous else (cards[0] if len(cards) > 1 else None)
    you_note = None
    if me is not None and not yous:
        you_note = f"no \"you\": true flag; treating the first entry, '{me['name']}', as your product"

    ranked = sorted([c for c in cards if c["weighted_average"] is not None],
                    key=lambda c: (-c["weighted_average"], c["order"]))
    coverage = {c["scored_dimensions"] for c in cards}
    comparable = len(coverage) == 1
    if not comparable:
        findings.append({
            "competitor": "all", "dimension": "-", "rule": "uneven-coverage",
            "quote": ", ".join(f"{c['name']}: {c['scored_dimensions']}/12" for c in cards),
            "detail": "competitors were scored on different numbers of dimensions, so averages are not like for like",
            "fix": "Score the same dimensions for every competitor before ranking."})

    gaps = []
    if me is not None:
        mine = {d["dimension"]: d for d in me["dimensions"]}
        for other in cards:
            if other is me:
                continue
            theirs = {d["dimension"]: d for d in other["dimensions"]}
            rows = []
            for dim in DIMENSIONS:
                if dim in mine and dim in theirs:
                    diff = mine[dim]["score"] - theirs[dim]["score"]
                    if abs(diff) >= 1:
                        rows.append({"dimension": DIMENSIONS[dim], "you": mine[dim]["score"],
                                     "them": theirs[dim]["score"], "gap": diff,
                                     "you_evidence": mine[dim]["evidence"],
                                     "them_evidence": theirs[dim]["evidence"]})
            rows.sort(key=lambda r: abs(r["gap"]), reverse=True)
            gaps.append({"comparison": f"{me['name']} vs {other['name']}", "gaps": rows})

    actions = []
    for g in gaps:
        behind = [r for r in g["gaps"] if r["gap"] < 0]
        for r in behind[:1]:
            actions.append((abs(r["gap"]), f"Close the {r['dimension']} gap vs {g['comparison'].split(' vs ')[1]} "
                            f"({r['you']} vs {r['them']}): their evidence note is \"{r['them_evidence'] or 'none recorded'}\"; "
                            f"decide fix, or counter in positioning."))
    actions.sort(key=lambda a: -a[0])
    next_actions = [a[1] for a in actions[:3]]

    return {"sample": data.get("sample") is True, "cards": cards, "ranking": ranked, "gaps": gaps, "findings": findings,
            "comparable": comparable, "you_note": you_note, "next_actions": next_actions,
            "weights_note": "equal weights" if len(set(weights.values())) == 1 else "custom weights"}


def render_text(r):
    L = []
    if r["sample"]:
        L.append("SAMPLE DATA: fictional companies, scores and evidence for demonstration. Nothing here was observed.")
    L.append("COMPETITOR SCORECARD (rubric 1-5, analyst-supplied scores)")
    L.append(f"Read: {len(r['cards'])} competitors, {r['weights_note']}")
    if r["you_note"]:
        L.append(f"Note: {r['you_note']}")
    L.append("")
    L.append("Ranking by weighted average (1-5):")
    for i, c in enumerate(r["ranking"], 1):
        L.append(f"  {i}. {c['name']:<24} {c['weighted_average']:.2f}  "
                 f"({c['raw_total']}/{c['max_possible']} over {c['scored_dimensions']} dims)")
    if not r["comparable"]:
        L.append("  (not like for like: dimension coverage differs)")
    for c in r["cards"]:
        L.append(f"\n{c['name']}" + ("  [you]" if c["you"] else ""))
        for d in c["dimensions"]:
            L.append(f"  {d['label']:<14} {d['score']:g}/5  {d['evidence'][:60]}")
        if c["unscored"]:
            L.append(f"  Unscored: {', '.join(c['unscored'])}")
    for g in r["gaps"]:
        L.append(f"\nGaps, {g['comparison']}:")
        if not g["gaps"]:
            L.append("  none of 1 point or more on shared dimensions")
        for x in g["gaps"][:6]:
            L.append(f"  {x['dimension']:<14} {x['you']:g} vs {x['them']:g} ({x['gap']:+g})")
    if r["findings"]:
        L.append("\nFindings:")
        for f in r["findings"]:
            L.append(f"  [{f['rule']}] {f['competitor']} / {f['dimension']}: {f['quote']}")
            L.append(f"      Fix: {f['fix']}")
    if r["next_actions"]:
        L.append("\nNext actions:")
        for i, a in enumerate(r["next_actions"], 1):
            L.append(f"  {i}. {a}")
    n = len(r["findings"])
    L.append("")
    L.append(f"FIX {n} issue{'s' if n != 1 else ''}" if n else "PASS: every score has evidence and no dimension is missing")
    return "\n".join(L)


def main():
    p = _Parser(description="Score competitors on the 12-dimension rubric from your own scores and evidence.")
    p.add_argument("input", help="JSON file with competitors, scores and evidence")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--weights", default=None, help='JSON object of dimension weights, e.g. \'{"pricing": 2}\' (unlisted dimensions get 0)')
    a = p.parse_args()
    try:
        weights = parse_weights(a.weights)
        result = analyse(load_json(a.input), weights)
    except InputError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    if a.json or a.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print(render_text(result))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
