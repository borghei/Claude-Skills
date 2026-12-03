#!/usr/bin/env python3
"""
SWOT Analyzer - rank SWOT items by impact x confidence and pair them into SO/WO/ST/WT moves.

Input shape (impact and confidence are required, 1-10 each):
  {"entity": "Acme",
   "strengths":     [{"description": "...", "impact": 8, "confidence": 9}],
   "weaknesses":    [...], "opportunities": [...], "threats": [...]}

Usage:
    python3 swot_analyzer.py --input swot.json [--format text|json]

Exit codes: 0 no findings, 1 findings (empty quadrant, critical weakness/threat, shaky evidence),
2 unusable input.
"""

import argparse
import json
import sys

QUADS = ["strengths", "weaknesses", "opportunities", "threats"]
CRITICAL = 7      # heuristic: priority = impact*confidence/10 >= 7 is critical, >= 4 important
IMPORTANT = 4
LOW_CONF = 4      # heuristic: high-impact item with confidence below this needs evidence first


class InputError(Exception):
    pass


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read {path}: {e}")
    if not text.strip():
        raise InputError(f"{path} is empty")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise InputError(f"{path} is not valid JSON: {e}")
    if not isinstance(data, dict) or not any(q in data for q in QUADS):
        raise InputError("top level must be an object with at least one of: " + ", ".join(QUADS))
    n = 0
    for q in QUADS:
        items = data.get(q, [])
        if not isinstance(items, list):
            raise InputError(f"'{q}' must be a list")
        for i, it in enumerate(items):
            where = f"{q}[{i}]"
            if not isinstance(it, dict) or not isinstance(it.get("description"), str) or not it["description"].strip():
                raise InputError(f"{where}: needs a 'description' string")
            for k in ("impact", "confidence"):
                v = it.get(k)
                if not is_num(v) or not 1 <= v <= 10:
                    raise InputError(f"{where} ({it['description'][:40]}): {k}={v!r} must be a number 1-10 (no default is assumed)")
            n += 1
    if n == 0:
        raise InputError("no SWOT items found")
    return data


def score(items):
    out = [{"description": i["description"], "impact": i["impact"], "confidence": i["confidence"],
            "priority_score": round(i["impact"] * i["confidence"] / 10, 1)} for i in items]
    out.sort(key=lambda x: -x["priority_score"])
    return out


def label(s):
    return "Critical" if s >= CRITICAL else "Important" if s >= IMPORTANT else "Monitor"


def analyze(data):
    q = {k: score(data.get(k, [])) for k in QUADS}
    findings = []
    for k in QUADS:
        if not q[k]:
            findings.append({"rule": "empty-quadrant", "quote": f"{k}: 0 items",
                             "fix": f"list at least 2 {k} with impact and confidence; cross-impact strategies involving {k} cannot be built without them"})
    for k, noun in (("weaknesses", "weakness"), ("threats", "threat")):
        for i in q[k]:
            if i["priority_score"] >= CRITICAL:
                findings.append({"rule": f"critical-{noun}", "quote": f"{i['description']} (impact={i['impact']}, confidence={i['confidence']}, score={i['priority_score']})",
                                 "fix": f"name an owner and a date for closing or mitigating this {noun}; score >= {CRITICAL} is the heuristic cut-off for critical"})
    for k in QUADS:
        for i in q[k]:
            if i["impact"] >= 7 and i["confidence"] < LOW_CONF:
                findings.append({"rule": "weak-evidence", "quote": f"{i['description']} (impact={i['impact']}, confidence={i['confidence']})",
                                 "fix": "collect one piece of evidence (win/loss note, customer quote, data point) before acting on it, then re-rate confidence"})
    strat = {"SO": [], "WO": [], "ST": [], "WT": []}
    spec = [("SO", "strengths", "opportunities", "Use '{a}' to capture '{b}'"),
            ("WO", "weaknesses", "opportunities", "Fix '{a}' to unlock '{b}'"),
            ("ST", "strengths", "threats", "Use '{a}' to defend against '{b}'"),
            ("WT", "weaknesses", "threats", "Close '{a}' before '{b}' materialises")]
    for code, ka, kb, tpl in spec:
        for a in q[ka][:3]:
            for b in q[kb][:3]:
                strat[code].append({"strategy": tpl.format(a=a["description"], b=b["description"]),
                                    "combined_score": round((a["priority_score"] + b["priority_score"]) / 2, 1)})
        strat[code].sort(key=lambda x: -x["combined_score"])
        strat[code] = strat[code][:3]
    top = sorted(({"quadrant": c, **s} for c, ss in strat.items() for s in ss), key=lambda x: -x["combined_score"])[:3]

    def avg(k):
        return round(sum(i["priority_score"] for i in q[k]) / len(q[k]), 1) if q[k] else None
    s, w, o, t = (avg(k) for k in QUADS)
    pos = None
    if None not in (s, w, o, t):
        internal, external = round(s - w, 1), round(o - t, 1)
        posture = ("offensive (strengths and opportunities dominate)" if internal > 1 and external > 1 else
                   "defensive-diversify (strong inside, hostile outside)" if internal > 1 else
                   "turnaround (weak inside, open market)" if external > 1 else
                   "defensive (weak inside, hostile outside)")
        pos = {"internal": internal, "external": external, "posture": posture,
               "basis": "average priority of strengths minus weaknesses, opportunities minus threats; +/-1 is a heuristic band"}
    return {"entity": data.get("entity") or "Unnamed entity",
            "items_read": {k: len(q[k]) for k in QUADS}, "quadrants": q, "position": pos,
            "strategies": strat, "top_actions": top, "findings": findings,
            "next_actions": [f"{x['quadrant']}: {x['strategy']}" for x in top]}


def render(r):
    ir = r["items_read"]
    L = [f"SWOT: {r['entity']} - read {sum(ir.values())} items ({', '.join(f'{k} {v}' for k, v in ir.items())})", ""]
    if r["position"]:
        p = r["position"]
        L += [f"Position: internal {p['internal']:+}, external {p['external']:+} -> {p['posture']}", f"  basis: {p['basis']}", ""]
    else:
        L += ["Position: not computed (a quadrant is empty)", ""]
    for k in QUADS:
        L.append(k.upper())
        for i in r["quadrants"][k]:
            L.append(f"  [{label(i['priority_score'])}] {i['description']} (impact={i['impact']}, confidence={i['confidence']}, score={i['priority_score']})")
        if not r["quadrants"][k]:
            L.append("  (none provided)")
    L += ["", "STRATEGIES (pairings of your top items; each is a prompt to turn into an owned action)"]
    for code in ("SO", "WO", "ST", "WT"):
        for s in r["strategies"][code][:2]:
            L.append(f"  [{code} {s['combined_score']}] {s['strategy']}")
    if r["findings"]:
        L += ["", "FINDINGS"]
        for f in r["findings"]:
            L += [f"  [{f['rule']}] {f['quote']}", f"    fix: {f['fix']}"]
    if r["next_actions"]:
        L += ["", "NEXT ACTIONS"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", f"FIX {len(r['findings'])} issues" if r["findings"] else "PASS: all four quadrants filled, no critical weakness or threat"]
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="SWOT ranking by impact x confidence with cross-impact strategy pairings")
    p.add_argument("input_pos", nargs="?", help="path to the JSON file (same as --input)")
    p.add_argument("--input", help="path to the JSON SWOT file")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.input or a.input_pos
    if not path:
        print("error: give an input file (--input swot.json)", file=sys.stderr)
        return 2
    try:
        r = analyze(load(path))
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else render(r))
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
