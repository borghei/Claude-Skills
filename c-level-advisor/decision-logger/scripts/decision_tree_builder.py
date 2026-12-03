#!/usr/bin/env python3
"""Decision Tree Builder - expected value of a decision tree you supply.

Node types: "decision" (options), "chance" (outcomes with probabilities),
"outcome" (terminal, has a value). Option cost is subtracted at decision nodes.
Optional "sensitivity_variable" names an outcome node or an outcome label to vary
by +/-20% (probabilities are re-normalised across siblings).

Usage:
    python3 decision_tree_builder.py tree.json
    python3 decision_tree_builder.py --input tree.json --format json

Exit codes: 0 clean, 1 findings, 2 unusable input.
"""

import argparse
import copy
import json
import sys

PROB_TOL = 0.01
CLOSE_PCT = 5.0  # best option within this % of runner-up is called close (heuristic)
TYPES = ("decision", "chance", "outcome")


class InputError(Exception):
    pass


def num(v, where):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise InputError(f"{where}: expected a number, got {v!r}")
    return v


def build(node, findings, path="", depth=0):
    if not isinstance(node, dict):
        raise InputError(f"{path or 'root'}: node must be an object")
    t = node.get("type")
    name = node.get("name") or node.get("label") or f"node-{depth}"
    here = f"{path}/{name}" if path else name
    if t not in TYPES:
        raise InputError(f'{here}: "type" must be one of {", ".join(TYPES)}, got {t!r}')
    r = {"name": name, "type": t, "path": here}
    if t == "outcome":
        r["expected_value"] = num(node.get("value"), f"{here}.value")
        return r
    if t == "chance":
        outs = node.get("outcomes")
        if not isinstance(outs, list) or not outs:
            raise InputError(f'{here}: chance node needs a non-empty "outcomes" list')
        kids, ev, total = [], 0.0, 0.0
        for i, o in enumerate(outs):
            if not isinstance(o, dict):
                raise InputError(f"{here}.outcomes[{i}] must be an object")
            p = num(o.get("probability"), f"{here}.outcomes[{i}].probability")
            if not 0 <= p <= 1:
                raise InputError(f"{here}.outcomes[{i}].probability = {p} is outside 0..1")
            label = o.get("label", f"outcome-{i + 1}")
            child_src = o.get("node")
            if child_src is None:
                child_src = {"type": "outcome", "name": label, "value": o.get("value")}
            c = build(child_src, findings, here, depth + 1)
            c["probability"], c["outcome_label"] = p, label
            c["weighted_value"] = round(p * c["expected_value"], 2)
            ev += p * c["expected_value"]
            total += p
            kids.append(c)
        if abs(total - 1) > PROB_TOL:
            findings.append({"rule": "probabilities-not-1", "node": here,
                             "quote": "probabilities " + " + ".join(str(o.get("probability")) for o in outs) + f" = {round(total, 4)}",
                             "threshold": f"sum must be 1 +/- {PROB_TOL}",
                             "fix": "rescale to " + ", ".join(f'{o.get("label", "outcome")}={round(o["probability"] / total, 3)}' for o in outs) if total > 0
                             else "give at least one outcome a probability above 0"})
        r.update(children=kids, expected_value=round(ev, 2), probability_sum=round(total, 4))
        return r
    opts = node.get("options")
    if not isinstance(opts, list) or not opts:
        raise InputError(f'{here}: decision node needs a non-empty "options" list')
    if len(opts) < 2:
        findings.append({"rule": "single-option", "node": here, "quote": f"only option: {opts[0].get('name') if isinstance(opts[0], dict) else opts[0]!r}",
                         "threshold": "a decision compares >= 2 options",
                         "fix": 'add the alternative you rejected, including "do nothing" with its value'})
    kids = []
    for o in opts:
        c = build(o, findings, here, depth + 1)
        cost = num(o.get("cost", 0), f"{c['path']}.cost")
        c["cost"] = cost
        c["net_expected_value"] = round(c["expected_value"] - cost, 2)
        kids.append(c)
    best = max(kids, key=lambda k: k["net_expected_value"])
    r.update(children=kids, best_option=best["name"], best_expected_value=best["net_expected_value"],
             expected_value=best["net_expected_value"])
    return r


def paths(tree, cur=()):
    cur = cur + (tree["name"],)
    if not tree.get("children"):
        return [{"path": " > ".join(cur), "value": tree["expected_value"]}]
    out = []
    for c in tree["children"]:
        out += paths(c, cur)
    return out


def vary(node, var, factor):
    """Apply factor to outcome values named var / probabilities labelled var. Returns match count."""
    n = 0
    if isinstance(node, dict):
        if node.get("type") == "outcome" and str(node.get("name", "")).lower() == var.lower():
            node["value"] = node["value"] * factor
            n += 1
        outs = node.get("outcomes")
        if isinstance(outs, list):
            hit = [o for o in outs if isinstance(o, dict) and str(o.get("label", "")).lower() == var.lower()]
            for o in hit:
                p = min(1.0, o["probability"] * factor)
                rest = sum(x["probability"] for x in outs if x not in hit)
                left = 1 - p
                for x in outs:
                    if x not in hit and rest > 0:
                        x["probability"] = x["probability"] * left / rest
                o["probability"] = p
                n += 1
                # value-only outcomes named by label
        for v in node.values():
            if isinstance(v, (dict, list)):
                n += vary(v, var, factor)
    elif isinstance(node, list):
        for x in node:
            n += vary(x, var, factor)
    return n


def sensitivity(src, var, base, pct=20, steps=2):
    rows, matches = [], 0
    for s in range(-steps, steps + 1):
        f = 1 + s * pct / 100 / steps
        m = copy.deepcopy(src)
        matches = vary(m, var, f)
        t = build(m, [])
        rows.append({"adjustment_pct": round((f - 1) * 100, 1), "expected_value": t["expected_value"],
                     "change_from_base": round(t["expected_value"] - base, 2), "best_option": t.get("best_option")})
    return rows, matches


def analyze(data):
    if not isinstance(data, dict):
        raise InputError("expected a JSON object")
    src = data.get("tree", data if "type" in data else None)
    if src is None:
        raise InputError('expected a "tree" object (or a node with "type" at the top level)')
    findings = []
    tree = build(src, findings)
    ps = sorted(paths(tree), key=lambda p: p["value"], reverse=True)
    res = {"read": {"decision_name": data.get("decision_name") or "(unnamed)", "paths": len(ps)},
           "tree": tree, "all_paths": ps, "sensitivity": None, "findings": findings, "next_actions": []}
    if tree.get("best_option"):
        ranked = sorted(tree["children"], key=lambda c: c["net_expected_value"], reverse=True)
        res["recommended_option"] = tree["best_option"]
        res["recommended_net_ev"] = tree["best_expected_value"]
        res["ranking"] = [{"option": c["name"], "net_expected_value": c["net_expected_value"]} for c in ranked]
        if len(ranked) > 1:
            a, b = ranked[0]["net_expected_value"], ranked[1]["net_expected_value"]
            if abs(a - b) <= abs(a) * CLOSE_PCT / 100:
                findings.append({"rule": "close-call", "node": tree["path"],
                                 "quote": f'{ranked[0]["name"]} {a:,.0f} vs {ranked[1]["name"]} {b:,.0f}',
                                 "threshold": f"top two within {CLOSE_PCT}% (heuristic)",
                                 "fix": "expected value does not separate these options; decide on risk, reversibility and cost of delay instead"})
    var = data.get("sensitivity_variable")
    if var:
        rows, matches = sensitivity(src, var, tree["expected_value"])
        if not matches:
            findings.append({"rule": "sensitivity-variable-not-found", "node": "sensitivity_variable",
                             "quote": f"sensitivity_variable = {var!r}", "threshold": "must equal an outcome node name or an outcome label",
                             "fix": "set sensitivity_variable to an existing outcome name or label in the tree"})
        else:
            res["sensitivity"] = {"variable": var, "range": "+/-20%", "rows": rows}
            opts = {r["best_option"] for r in rows if r["best_option"]}
            if len(opts) > 1:
                findings.append({"rule": "sensitive-assumption", "node": var,
                                 "quote": "best option changes across " + ", ".join(sorted(opts)),
                                 "threshold": "recommendation flips within +/-20% of the variable",
                                 "fix": f"gather evidence on {var} before committing; it decides the answer"})
    if tree.get("best_option") and any(f["rule"] in ("close-call", "sensitive-assumption") for f in findings):
        res["next_actions"].append("Do not decide on EV alone; the recommendation is not robust.")
    if any(f["rule"] == "probabilities-not-1" for f in findings):
        res["next_actions"].insert(0, "Fix the probabilities so each chance node sums to 1, then rerun.")
    res["verdict"] = "PASS" if not findings else f"FIX {len(findings)} issue(s)"
    return res


def render(r):
    out = [f"Read decision '{r['read']['decision_name']}': {r['read']['paths']} paths"]
    if r.get("recommended_option"):
        out.append(f"Recommended: {r['recommended_option']} (net EV {r['recommended_net_ev']:,.0f})")
        for x in r["ranking"]:
            out.append(f"  {x['net_expected_value']:>14,.0f}  {x['option']}")
    out.append("\nPaths by value:")
    out += [f"  {p['value']:>12,.0f}  {p['path']}" for p in r["all_paths"][:10]]
    if r["sensitivity"]:
        s = r["sensitivity"]
        out.append(f"\nSensitivity: {s['variable']} {s['range']}")
        out += [f"  {x['adjustment_pct']:>+6.1f}%: EV {x['expected_value']:>12,.0f} best={x['best_option']}" for x in s["rows"]]
    for f in r["findings"]:
        out += ["", f"[{f['rule']}] {f['node']}", f"  Found: {f['quote']}", f"  Rule: {f['threshold']}", f"  Fix: {f['fix']}"]
    if r["next_actions"]:
        out += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"][:3], 1)]
    out += ["", r["verdict"]]
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Expected-value analysis of a decision tree (JSON)")
    p.add_argument("input_pos", nargs="?", metavar="INPUT", help="tree JSON file")
    p.add_argument("--input", help="tree JSON file (same as positional)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.input or a.input_pos
    try:
        if not path:
            raise InputError("no input file given")
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            raise InputError(f"file not found: {path}")
        except (json.JSONDecodeError, UnicodeDecodeError, OSError) as e:
            raise InputError(f"cannot read {path} as JSON: {e}")
        r = analyze(data)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else render(r))
    return 0 if not r["findings"] else 1


if __name__ == "__main__":
    sys.exit(main())
