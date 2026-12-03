#!/usr/bin/env python3
"""Cyber risk register: ALE = SLE x ARO, mitigation ROI and residual risk from a JSON file.

Exit codes: 0 no finding, 1 findings, 2 unusable input.
Priority bands (ALE >= 200K critical, >= 50K high, >= 10K medium) are internal
heuristics taken from the skill's decision tree, not an external standard.
"""
import argparse
import json
import math
import sys

CRIT, HIGH, MED = 200000, 50000, 10000


class Bad(Exception):
    pass


def num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0


def load(path):
    try:
        text = open(path, encoding="utf-8").read()
    except (OSError, UnicodeDecodeError) as e:
        raise Bad(f"cannot read {path}: {e}")
    if not text.strip():
        raise Bad(f"{path} is empty")
    try:
        data = json.loads(text)
    except ValueError as e:
        raise Bad(f"{path} is not valid JSON: {e}")
    risks = data if isinstance(data, list) else data.get("risks") if isinstance(data, dict) else None
    if not isinstance(risks, list) or not risks:
        raise Bad('expected a non-empty JSON list of risks or {"risks": [...]}, each with threat, sle and aro')
    return risks


def band(ale):
    return "critical" if ale >= CRIT else "high" if ale >= HIGH else "medium" if ale >= MED else "low"


def analyze(risks):
    rows, skipped, findings = [], [], []
    for n, r in enumerate(risks, 1):
        if not isinstance(r, dict) or not num(r.get("sle")) or not num(r.get("aro")) or not (r.get("threat") or r.get("id")):
            skipped.append(f"entry {n}: needs threat (or id), numeric sle >= 0 and aro >= 0; got {json.dumps(r)[:80]}")
            continue
        name = r.get("id") or f"R-{n:03d}"
        ale = r["sle"] * r["aro"]
        cost, eff = r.get("mitigation_cost"), r.get("mitigation_effectiveness")
        has_mit = num(cost) and num(eff) and eff <= 1 and cost > 0
        if (cost is not None or eff is not None) and not has_mit:
            raise Bad(f"{name}: mitigation_cost must be a finite number > 0 and mitigation_effectiveness a number from 0 to 1; got cost={cost!r}, effectiveness={eff!r}")
        resid = ale * (1 - eff) if has_mit else ale
        red = ale - resid
        row = {"id": name, "threat": r.get("threat", ""), "owner": r.get("owner"), "sle": r["sle"], "aro": r["aro"],
               "ale": round(ale), "priority": band(ale), "mitigation": bool(has_mit),
               "mitigation_cost": cost if has_mit else None, "residual_ale": round(resid),
               "ale_reduction": round(red), "roi": round(red / cost, 2) if has_mit else None}
        rows.append(row)
        q = f'{name} "{row["threat"]}" ALE ${ale:,.0f} (SLE ${r["sle"]:,.0f} x ARO {r["aro"]})'
        if not has_mit and ale >= HIGH:
            need = max(0.0, 1 - (HIGH - 1) / ale)
            findings.append({"id": name, "rule": "no mitigation on high ALE", "evidence": q + f", no mitigation costed (threshold ${HIGH:,})",
                             "fix": f"Add mitigation_cost and mitigation_effectiveness; effectiveness of at least {need:.0%} brings ALE under ${HIGH:,}."})
        elif has_mit and resid >= CRIT:
            need = 1 - (CRIT - 1) / ale
            findings.append({"id": name, "rule": "residual ALE still critical", "evidence": q + f", residual ${resid:,.0f} after {eff:.0%} mitigation (threshold ${CRIT:,})",
                             "fix": f"Raise effectiveness to at least {need:.0%} (add controls worth ${resid - CRIT + 1:,.0f} of ALE reduction) or get the board to accept the risk in writing."})
        if has_mit and red < cost:
            findings.append({"id": name, "rule": "mitigation ROI below 1x", "evidence": q + f", mitigation ${cost:,.0f} reduces ALE by ${red:,.0f} (ROI {red / cost:.2f}x)",
                             "fix": f"Scope the mitigation to at most ${red:,.0f}/yr or accept and document the risk."})
        if not r.get("owner") and ale >= MED:
            findings.append({"id": name, "rule": "no owner", "evidence": q + ", no owner field", "fix": f'Set "owner" on {name} to a named executive.'})
    if not rows:
        raise Bad("no valid risks: " + "; ".join(skipped[:3]))
    tot = sum(x["ale"] for x in rows)
    res = sum(x["residual_ale"] for x in rows)
    cost = sum(x["mitigation_cost"] or 0 for x in rows)
    return {"read": {"risks_parsed": len(rows), "entries_skipped": skipped},
            "totals": {"ale": tot, "residual_ale": res, "mitigation_cost": cost,
                       "portfolio_roi": round((tot - res) / cost, 2) if cost else None,
                       "risks_without_mitigation": sum(1 for x in rows if not x["mitigation"])},
            "risks": rows, "findings": findings}


def render(r, sort):
    rows = sorted(r["risks"], key=(lambda x: -(x["roi"] or 0)) if sort == "roi" else
                  (lambda x: ["critical", "high", "medium", "low"].index(x["priority"])) if sort == "priority" else (lambda x: -x["ale"]))
    t = r["totals"]
    out = ["# Cyber risk register", "", f"Read: {r['read']['risks_parsed']} risks; skipped {len(r['read']['entries_skipped'])}"]
    out += ["  skipped: " + s for s in r["read"]["entries_skipped"]]
    out += ["", "| ID | Threat | SLE | ARO | ALE | Residual | ROI | Priority |", "|---|---|---|---|---|---|---|---|"]
    for x in rows:
        out.append(f"| {x['id']} | {x['threat']} | ${x['sle']:,.0f} | {x['aro']} | ${x['ale']:,.0f} | ${x['residual_ale']:,.0f} | {str(x['roi']) + 'x' if x['roi'] is not None else 'n/a'} | {x['priority']} |")
    out += ["", f"Total ALE ${t['ale']:,.0f}; residual ${t['residual_ale']:,.0f}; mitigation spend ${t['mitigation_cost']:,.0f}; "
            f"portfolio ROI {str(t['portfolio_roi']) + 'x' if t['portfolio_roi'] is not None else 'n/a (no mitigations costed)'}",
            "Priority bands are internal heuristics; SLE and ARO are your estimates."]
    f = r["findings"]
    if f:
        out += ["", "## Findings"] + [f"- [{x['rule']}] {x['evidence']}. Fix: {x['fix']}" for x in f]
        out += ["", "## Next actions"] + [f"{i}. {x['fix']}" for i, x in enumerate(f[:3], 1)]
        out += ["", f"FIX {len(f)} issue(s)"]
    else:
        out += ["", "PASS: no unmitigated high risk, no critical residual, no mitigation costing more than it saves"]
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Analyse a cyber risk register (ALE = SLE x ARO) from a JSON file.")
    ap.add_argument("input_pos", nargs="?", help="JSON file (same as --input)")
    ap.add_argument("--input", "-i", help='JSON list of risks or {"risks": [...]}')
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--sort-by", choices=["ale", "roi", "priority"], default="ale")
    a = ap.parse_args(argv)
    path = a.input or a.input_pos
    try:
        if not path:
            raise Bad("no input file given (use --input FILE)")
        r = analyze(load(path))
    except Bad as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else render(r, a.sort_by))
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
