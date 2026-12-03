#!/usr/bin/env python3
"""
Decision Complexity Scorer - score a decision's complexity and route it.

Reads five factor ratings (0-2 each) from flags or a JSON file, adds optional
modifiers, and prints a routing recommendation (single advisor ... full board).
All five factors are required: a missing factor is reported, never defaulted.
The weights, modifier points and routing bands are an internal heuristic of this
skill (not an external benchmark).

Exit codes: 0 routes to single/dual advisor, 1 routes to multi-advisor or full
board (needs a convened meeting), 2 unusable input.
"""

import argparse
import difflib
import json
import sys

FACTORS = {
    "domain_count": {"weight": 0.25, "flag": "--domains", "scores": {0: "Single domain", 1: "2 domains", 2: "3+ domains"}},
    "reversibility": {"weight": 0.25, "flag": "--reversibility", "scores": {0: "Easily reversed", 1: "Partially reversible", 2: "Irreversible"}},
    "financial_impact": {"weight": 0.20, "flag": "--financial", "scores": {0: "< 5% of budget", 1: "5-20% of budget", 2: "> 20% of budget"}},
    "team_impact": {"weight": 0.15, "flag": "--team", "scores": {0: "Single team", 1: "Multiple teams", 2: "Org-wide"}},
    "time_pressure": {"weight": 0.15, "flag": "--urgency", "scores": {0: "No urgency", 1: "Days to decide", 2: "Hours to decide"}},
}

MODIFIERS = [
    {"id": "cross_functional", "label": "Affects 2+ functional areas", "add": 1},
    {"id": "irreversible_costly", "label": "Decision is irreversible or very costly to reverse", "add": 1},
    {"id": "disagreement", "label": "Expected disagreement between advisors", "add": 1},
    {"id": "team_10_plus", "label": "Direct impact on 10+ team members", "add": 1},
    {"id": "compliance", "label": "Compliance or regulatory dimension", "add": 1},
    {"id": "external_stakeholders", "label": "Involves external stakeholders (board, investors, partners)", "add": 1},
    {"id": "sets_precedent", "label": "Sets precedent for future decisions", "add": 1},
    {"id": "contradicts_previous", "label": "Contradicts a previous logged decision", "add": 1},
]

ROUTING = [
    {"min": 0, "max": 3, "type": "SINGLE ADVISOR", "description": "Route to primary domain expert. Return answer directly."},
    {"min": 4, "max": 6, "type": "DUAL ADVISOR", "description": "Route to primary + secondary. Synthesize before returning."},
    {"min": 7, "max": 8, "type": "MULTI-ADVISOR", "description": "Route to 3-4 relevant roles. Full synthesis with conflict mapping."},
    {"min": 9, "max": 10, "type": "FULL BOARD MEETING", "description": "Invoke board-meeting protocol. All relevant roles contribute independently."},
]


class InputError(Exception):
    pass


def score_complexity(data):
    if not isinstance(data, dict):
        raise InputError("input must be a JSON object with 'factors'")
    factors = data.get("factors")
    if not isinstance(factors, dict):
        raise InputError("missing 'factors' object (need all of: %s)" % ", ".join(FACTORS))
    missing = [f for f in FACTORS if f not in factors]
    if missing:
        raise InputError("missing factor(s): %s (each is 0, 1 or 2)" % ", ".join(missing))
    for name in FACTORS:
        v = factors[name]
        if isinstance(v, bool) or v not in (0, 1, 2):
            raise InputError("factor %s must be 0, 1 or 2, got %r" % (name, v))
    unknown_factors = [k for k in factors if k not in FACTORS]
    mods = data.get("modifiers", [])
    known = {m["id"] for m in MODIFIERS}
    if not isinstance(mods, list) or any(m not in known for m in mods):
        bad = [m for m in mods if m not in known] if isinstance(mods, list) else mods
        raise InputError("unknown modifier(s) %r (valid: %s)" % (bad, ", ".join(sorted(known))))
    topic = data.get("topic")
    if not topic or not str(topic).strip():
        raise InputError("missing 'topic' (one-sentence decision)")

    res = {"topic": str(topic).strip(), "factor_scores": {}, "active_modifiers": []}
    base = 0.0
    for name, cfg in FACTORS.items():
        s = factors[name]
        weighted = s * cfg["weight"] * 5
        base += weighted
        res["factor_scores"][name] = {"score": s, "label": cfg["scores"][s], "weight": cfg["weight"], "weighted": round(weighted, 2)}
    mod_total = 0
    for m in MODIFIERS:
        if m["id"] in mods:
            mod_total += m["add"]
            res["active_modifiers"].append({"id": m["id"], "label": m["label"], "add": m["add"]})
    total = min(10, int(base + mod_total + 0.5))  # round half up
    res.update(base_score=round(base, 1), modifier_score=mod_total, total_score=total)
    for r in ROUTING:
        if r["min"] <= total <= r["max"]:
            res["routing"] = {"type": r["type"], "description": r["description"], "score_range": "%d-%d" % (r["min"], r["max"])}
    res["read"] = {"factors": len(FACTORS), "modifiers": len(res["active_modifiers"])}

    # Findings: what drives the score, each with a concrete action
    findings = []
    for name, d in res["factor_scores"].items():
        if d["score"] == 2:
            findings.append({"input": "%s=2 (%s)" % (name, d["label"]),
                             "rule": "factor at maximum, weight %.2f (internal heuristic)" % d["weight"],
                             "fix": "Name the owner of this dimension and require their written Phase 2 contribution."})
    double = [("domain_count", "cross_functional"), ("reversibility", "irreversible_costly"), ("team_impact", "team_10_plus")]
    ids = {m["id"] for m in res["active_modifiers"]}
    for fac, mod in double:
        if mod in ids and factors[fac] >= 1:
            findings.append({"input": "%s=%d plus modifier %s" % (fac, factors[fac], mod),
                             "rule": "modifier overlaps a factor already scored (possible double count)",
                             "fix": "Drop --modifiers %s unless it adds information beyond %s." % (mod, fac)})
    for k in unknown_factors:
        near = difflib.get_close_matches(k, list(FACTORS), n=1)
        findings.append({"input": "factors.%s = %r" % (k, factors[k]),
                         "rule": "unknown factor name, ignored by the score (valid: %s)" % ", ".join(FACTORS),
                         "fix": ("Rename '%s' to '%s' or remove it." % (k, near[0])) if near else "Remove '%s'; it does not affect the score." % k})
    res["findings"] = findings
    needs_meeting = total >= 7
    res["verdict"] = ("CONVENE: %s (score %d/10)" % (res["routing"]["type"], total)) if needs_meeting else ("ROUTE: %s (score %d/10)" % (res["routing"]["type"], total))
    res["exit"] = 1 if (needs_meeting or unknown_factors) else 0
    res["next_actions"] = (["Convene roles per meeting_simulator.py --type <topic type> --roles ...",
                            "Resolve the factors rated 2 first; they drive the score."] if needs_meeting
                           else ["Send to the primary domain advisor; no meeting needed."])
    return res


def format_text(r):
    lines = ["DECISION COMPLEXITY: %s" % r["topic"],
             "Read: %d factors, %d modifiers" % (r["read"]["factors"], r["read"]["modifiers"]),
             "Score: %d/10 (base %.1f + modifiers %d)" % (r["total_score"], r["base_score"], r["modifier_score"]),
             "Routing: %s - %s" % (r["routing"]["type"], r["routing"]["description"]), "",
             "%-18s %5s  %-22s %8s" % ("Factor", "Score", "Meaning", "Weighted")]
    for n, d in r["factor_scores"].items():
        lines.append("%-18s %4d/2  %-22s %8.2f" % (n, d["score"], d["label"], d["weighted"]))
    for m in r["active_modifiers"]:
        lines.append("  [+%d] %s" % (m["add"], m["label"]))
    if r["findings"]:
        lines += ["", "FINDINGS:"]
        for f in r["findings"]:
            lines.append("  - %s | rule: %s\n    fix: %s" % (f["input"], f["rule"], f["fix"]))
    lines += ["", "NEXT:"] + ["  %d. %s" % (i + 1, a) for i, a in enumerate(r["next_actions"][:3])]
    lines.append(r["verdict"])
    return "\n".join(lines)


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        print("error: %s" % message, file=sys.stderr)
        sys.exit(2)


def main():
    p = _Parser(description="Score decision complexity for routing (all five factors required).")
    p.add_argument("--input", "-i", help="JSON file: {topic, factors:{...}, modifiers:[...]}")
    p.add_argument("--topic", help="Decision, in one sentence")
    for name, cfg in FACTORS.items():
        p.add_argument(cfg["flag"], type=int, choices=[0, 1, 2], help=("%s (%s)" % (name, " / ".join("%d=%s" % kv for kv in cfg["scores"].items()))).replace("%", "%%"))
    p.add_argument("--modifiers", nargs="*", default=[], help="Active modifiers: " + ", ".join(m["id"] for m in MODIFIERS))
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="Alias for --format json")
    a = p.parse_args()
    try:
        if a.input:
            try:
                with open(a.input, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError) as e:
                raise InputError("cannot read %s: %s" % (a.input, e))
        else:
            data = {"topic": a.topic, "factors": {n: getattr(a, c["flag"].lstrip("-")) for n, c in FACTORS.items() if getattr(a, c["flag"].lstrip("-")) is not None},
                    "modifiers": a.modifiers}
        r = score_complexity(data)
    except InputError as e:
        print("error: %s" % e, file=sys.stderr)
        sys.exit(2)
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else format_text(r))
    sys.exit(r["exit"])


if __name__ == "__main__":
    main()
