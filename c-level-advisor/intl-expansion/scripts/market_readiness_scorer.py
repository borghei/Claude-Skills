#!/usr/bin/env python3
"""Market Readiness Scorer - rank candidate markets on a 6-factor weighted framework.

You supply a 1-5 score per factor (5 = favourable) for each market, as a JSON or CSV file or as
flags for one market. The tool does the weighting, ranks the markets, flags every factor scored 1-2
and gives a concrete next step for each. The weights and the verdict cut-offs are an internal
heuristic of this skill (not an external benchmark); the scores are your judgement, so quote the
evidence behind them (optional "evidence" object per market in JSON) and it is repeated in the output.

Input shapes:
    JSON  [{"market": "Germany", "market_size": 4, "competition": 3, "regulatory": 2,
            "cultural_distance": 3, "traction": 4, "operational": 3,
            "evidence": {"traction": "3 inbound demos in Q3"}}]      (or {"markets": [...]})
    CSV   header: market,market_size,competition,regulatory,cultural_distance,traction,operational

Usage:
    python3 market_readiness_scorer.py markets.json
    python3 market_readiness_scorer.py markets.csv --format json
    python3 market_readiness_scorer.py --market Germany --market-size 4 --competition 3 --regulatory 2 \
        --cultural-distance 3 --traction 4 --operational 3

Exit codes: 0 every market is GO or STRONG GO with no factor at 1-2; 1 at least one market is
CONDITIONAL / NO GO or has a factor at 1-2; 2 unusable input (missing, unreadable, wrong shape,
missing or out-of-range score).
"""

import argparse
import csv
import io
import json
import sys

FACTORS = {
    "market_size": ("Market size (addressable)", 0.25),
    "competition": ("Competitive intensity (5 = favourable)", 0.20),
    "regulatory": ("Regulatory complexity (5 = easy)", 0.20),
    "cultural_distance": ("Cultural distance (5 = close)", 0.15),
    "traction": ("Existing traction", 0.10),
    "operational": ("Operational complexity (5 = easy)", 0.10),
}

GUIDE = {
    "market_size": {5: "very large addressable market with proven willingness to pay", 4: "large market with good growth", 3: "medium market, adequate for a regional presence", 2: "small market, niche only", 1: "minimal addressable market"},
    "competition": {5: "few competitors, clear gap", 4: "moderate competition, differentiable", 3: "several competitors, room for entrants", 2: "strong incumbents with share", 1: "dominant incumbents, very hard to penetrate"},
    "regulatory": {5: "minimal barriers", 4: "light regulation", 3: "moderate, needs counsel", 2: "heavy, significant compliance investment", 1: "extreme: data localisation or licensing, long timeline"},
    "cultural_distance": {5: "very similar culture, English business norm", 4: "low distance, English common", 3: "moderate adaptation, local language helpful", 2: "significant differences, local language required", 1: "very high distance, local partner essential"},
    "traction": {5: "strong inbound demand, several customers", 4: "some inbound interest, 1-2 customers", 3: "partnership signals or adjacent-market success", 2: "minimal traction, push-driven", 1: "no traction or signals"},
    "operational": {5: "easy: good timezone overlap, strong infrastructure", 4: "manageable, minor adjustments", 3: "moderate: timezone gaps, some infrastructure needs", 2: "significant operational challenges", 1: "very challenging: extreme timezone, poor infrastructure, thin talent pool"},
}

FIX = {
    "market_size": "Re-size on SAM, not TAM: count reachable accounts x your price from {m}; if SAM is below one regional team's cost, do not enter.",
    "competition": "List the top 3 local incumbents in {m} with price and win/loss reasons from 10 prospect calls; enter only on a gap you can name.",
    "regulatory": "Run `python3 scripts/regulatory_mapper.py` for the region and get a counsel memo on licensing and data residency in {m} before any spend.",
    "cultural_distance": "Hire or contract a local advisor for {m}; localise messaging (not just translate) and plan a partner-led or longer sales cycle.",
    "traction": "Sell remotely only: run 20 discovery calls in {m} and require named inbound demand before any local hire.",
    "operational": "Fix the blocking item in {m} first (timezone coverage, local payment method, tax invoicing) and budget it before launch.",
}

# (min overall score, label, advice) - heuristic cut-offs of this skill
VERDICTS = [
    (4.0, "STRONG GO", "Strong signals. Plan entry; the entry mode depends on ARR already won from the market."),
    (3.2, "GO", "Viable. Validate demand by selling remotely before committing local resources."),
    (2.5, "CONDITIONAL", "Real potential but material risk. Run 20+ discovery calls and set written exit criteria before any investment."),
    (0.0, "NO GO", "Does not justify investment now. Put the resources into a higher-scoring market."),
]


class InputError(Exception):
    pass


def to_score(market, key, raw):
    if raw is None or raw == "":
        raise InputError(f"{market}: missing score '{key}' (1-5)")
    try:
        val = float(raw)
    except (TypeError, ValueError):
        raise InputError(f"{market}: '{key}' = {raw!r} is not a number")
    if val != int(val) or not 1 <= val <= 5:
        raise InputError(f"{market}: '{key}' = {raw!r} must be a whole number 1-5")
    return int(val)


def parse_rows(text, path):
    text = text.strip()
    if not text:
        raise InputError(f"{path}: file is empty")
    if text[0] in "[{":
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise InputError(f"{path}: invalid JSON ({exc.msg} at line {exc.lineno})")
        if isinstance(data, dict):
            data = data.get("markets", [data] if "market" in data else None)
        if not isinstance(data, list) or not data or not all(isinstance(r, dict) for r in data):
            raise InputError(f"{path}: expected a JSON list of market objects (or {{\"markets\": [...]}})")
        return data
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames or "market" not in [f.strip() for f in reader.fieldnames]:
        raise InputError(f"{path}: not JSON, and CSV needs a header row with 'market' and the six factor columns")
    rows = [{(k or "").strip(): (v or "").strip() for k, v in r.items()} for r in reader]
    if not rows:
        raise InputError(f"{path}: CSV has a header but no markets")
    return rows


def score_market(row):
    name = str(row.get("market") or "").strip()
    if not name:
        raise InputError("a market row has no 'market' name")
    scores = {k: to_score(name, k, row.get(k)) for k in FACTORS}
    evidence = row.get("evidence", {})
    if evidence is None:
        evidence = {}
    if not isinstance(evidence, dict):
        raise InputError(f"market '{name}': 'evidence' must be an object keyed by factor, got {type(evidence).__name__}")
    overall = round(sum(scores[k] * FACTORS[k][1] for k in FACTORS), 2)
    label, advice = next((l, a) for lo, l, a in VERDICTS if overall >= lo)
    findings = []
    for k, s in scores.items():
        if s <= 2:
            findings.append({
                "factor": FACTORS[k][0], "key": k, "score": s,
                "quote": f"{k} = {s} ({GUIDE[k][s]})",
                "evidence": evidence.get(k, "none supplied"),
                "rule": "score of 1-2 = blocking risk (heuristic threshold)",
                "fix": FIX[k].format(m=name),
            })
    # entry mode follows the skill's graduation path, driven by the traction score
    t = scores["traction"]
    entry = ("Local hire via EOR once ARR from the market passes $200K; legal entity past $500K (graduation path in SKILL.md, a heuristic)" if t >= 4
             else "Remote sales for 3-6 months, then re-score" if t == 3
             else "Remote sales only until demand is proven")
    return {
        "market": name, "overall_score": overall, "max_possible": 5.0, "verdict": label, "advice": advice,
        "entry_mode": entry, "scores": scores, "findings": findings,
        "strengths": [FACTORS[k][0] for k, s in scores.items() if s >= 4],
    }


def build(rows):
    results = sorted((score_market(r) for r in rows), key=lambda r: -r["overall_score"])
    blocked = [r for r in results if r["verdict"] in ("CONDITIONAL", "NO GO") or r["findings"]]
    n_find = sum(len(r["findings"]) for r in results)
    best = results[0]
    actions = []
    if best["findings"]:
        actions.append(best["findings"][0]["fix"])
    if len(results) > 1:
        actions.append(f"Take {best['market']} ({best['overall_score']}/5) into discovery first; park the markets below CONDITIONAL.")
    actions.append("Write exit criteria (revenue and cost thresholds, 12-month review date) before spending in the top market.")
    verdict = ("PASS: %d market(s) scored, none blocked" % len(results)) if not blocked else \
        "FIX %d issue(s): %d of %d market(s) not clear to proceed" % (n_find + sum(1 for r in blocked if not r["findings"]), len(blocked), len(results))
    return {"verdict": verdict, "read": f"{len(results)} market(s), 6 factors each", "weights_note": "weights and cut-offs are an internal heuristic of this skill",
            "markets": results, "next_actions": actions[:3]}, (1 if blocked else 0)


def print_text(out):
    print(out["verdict"])
    print(f"Read: {out['read']} ({out['weights_note']})")
    for i, r in enumerate(out["markets"], 1):
        print(f"\n{i}. {r['market']}: {r['overall_score']}/5  {r['verdict']}")
        print(f"   {r['advice']}")
        print(f"   Entry mode: {r['entry_mode']}")
        for k, (label, w) in FACTORS.items():
            s = r["scores"][k]
            print(f"   {label:<42s} {s}/5 [{'#' * s}{'.' * (5 - s)}] w={w}")
        for f in r["findings"]:
            print(f"   [!] {f['quote']}; evidence: {f['evidence']}")
            print(f"       Fix: {f['fix']}")
    print("\nNext actions:")
    for a in out["next_actions"]:
        print(f"  - {a}")


def main():
    p = argparse.ArgumentParser(description="Score and rank target markets (JSON/CSV file, or flags for one market)")
    p.add_argument("input", nargs="?", help="JSON or CSV file of markets, or - for stdin")
    p.add_argument("--market")
    for k in FACTORS:
        p.add_argument("--" + k.replace("_", "-"), dest=k, help="score 1-5")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    fmt = "json" if a.json else a.format
    try:
        if a.input:
            try:
                text = sys.stdin.read() if a.input == "-" else open(a.input, encoding="utf-8").read()
            except (OSError, UnicodeDecodeError) as exc:
                raise InputError(f"cannot read {a.input}: {exc.__class__.__name__}")
            rows = parse_rows(text, a.input)
        elif a.market:
            rows = [{"market": a.market, **{k: getattr(a, k) for k in FACTORS}}]
        else:
            raise InputError("no input: pass a JSON/CSV file or --market with all six factor scores")
        out, code = build(rows)
    except InputError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(out, indent=2) if fmt == "json" else "", end="" if fmt != "json" else "\n")
    if fmt == "text":
        print_text(out)
    sys.exit(code)


if __name__ == "__main__":
    main()
