#!/usr/bin/env python3
"""OKR cascade checker and generator.

Reads YOUR company OKRs (JSON), audits them, and cascades each key result to
a product level and to the teams that own it. Nothing is invented: every
number in the output is computed from the file you pass in.

Input shape:
{
  "quarter": "Q1 2027",
  "product_contribution": 0.3,
  "teams": [{"name": "Growth", "keywords": ["signup", "activation"],
             "owns": ["CO-1-KR2"]}],
  "company": {"objectives": [{"id": "CO-1", "title": "...",
      "key_results": [{"id": "CO-1-KR1", "title": "...",
                       "current": 100000, "target": 150000, "unit": "users"}]}]}
}

Usage:
    okr_cascade_generator.py okrs.json
    okr_cascade_generator.py okrs.json --format json
    cat okrs.json | okr_cascade_generator.py -

Exit codes: 0 clean, 1 findings to fix, 2 unusable input.
"""
import argparse
import json
import math
import re
import sys

ACTIVITY = re.compile(r"^\s*(launch|ship|build|implement|deliver|complete|release|create|develop|roll\s*out)\b", re.I)
MAX_OBJ, MIN_KR, MAX_KR = 5, 2, 5  # heuristic, see references/okr_framework.md


class Unusable(Exception):
    pass


def num(v):
    if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
        return v
    return None


def fmt(x):
    return f"{x:,.2f}".rstrip("0").rstrip(".") if isinstance(x, float) else f"{x:,}"


def load(path):
    try:
        raw = sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()
    except (OSError, UnicodeDecodeError) as e:
        raise Unusable(f"cannot read {path}: {e.__class__.__name__}")
    if not raw.strip():
        raise Unusable("input is empty")
    try:
        data = json.loads(raw)
    except ValueError as e:
        raise Unusable(f"not valid JSON: {e}")
    if not isinstance(data, dict):
        raise Unusable("top level must be a JSON object")
    objs = (data.get("company") or {}).get("objectives") if isinstance(data.get("company"), dict) else None
    if not isinstance(objs, list) or not objs:
        raise Unusable("missing company.objectives (a non-empty list)")
    if not all(isinstance(o, dict) for o in objs):
        raise Unusable("company.objectives must be a list of objects")
    return data


def audit(data):
    """Return (findings, krs). A finding = dict(where, quote, rule, fix)."""
    F, krs, seen = [], [], {}

    def add(where, quote, rule, fix):
        F.append({"where": where, "quote": quote, "rule": rule, "fix": fix})

    objs = data["company"]["objectives"]
    if len(objs) > MAX_OBJ:
        add("company", f"{len(objs)} objectives", f"more than {MAX_OBJ} objectives (heuristic)",
            f"cut to {MAX_OBJ} or fewer; move the rest to next quarter")
    for oi, o in enumerate(objs, 1):
        oid = str(o.get("id") or f"O{oi}")
        title = str(o.get("title") or "").strip()
        if not title:
            add(oid, "(no title)", "objective needs a title", "write one qualitative sentence")
        if oid in seen:
            add(oid, f"id '{oid}' used twice", "ids must be unique", f"rename one, e.g. '{oid}b'")
        seen[oid] = 1
        kl = o.get("key_results")
        badtype = kl is not None and not isinstance(kl, list)
        if badtype:
            add(oid, repr(kl)[:60], "key_results must be a list of objects",
                "use \"key_results\": [{id,title,current,target,unit}, ...]")
            kl = []
        kl = kl or []
        if not badtype and (len(kl) < MIN_KR or len(kl) > MAX_KR):
            add(oid, f"{len(kl)} key results", f"{MIN_KR}-{MAX_KR} key results per objective (heuristic)",
                "add a measurable KR" if len(kl) < MIN_KR else f"drop to the {MAX_KR} that matter most")
        for ki, k in enumerate(kl, 1):
            if not isinstance(k, dict):
                add(oid, repr(k)[:60], "key result must be an object", "use {id,title,current,target,unit}")
                continue
            kid = str(k.get("id") or f"{oid}-KR{ki}")
            kt = str(k.get("title") or "").strip()
            cur, tgt = num(k.get("current")), num(k.get("target"))
            if kid in seen:
                add(kid, f"id '{kid}' used twice", "ids must be unique", "rename one")
            seen[kid] = 1
            if not kt:
                add(kid, "(no title)", "key result needs a title", "state the metric that moves")
            if ACTIVITY.match(kt):
                add(kid, kt, "KR is an activity, not an outcome",
                    "restate as the metric it should move: '<metric> from <current> to <target>'")
            if cur is None or tgt is None:
                add(kid, f"current={k.get('current')!r} target={k.get('target')!r}",
                    "KR needs finite numeric current and target (NaN/Infinity and text are not numbers)",
                    "supply both numbers (baseline and goal)")
            elif cur == tgt:
                add(kid, f"current = target = {fmt(cur)}", "target equals baseline: nothing to achieve",
                    "set a target different from the baseline")
            if not str(k.get("unit") or "").strip():
                add(kid, kt or kid, "KR has no unit", "add unit, e.g. 'users', '%', 'USD'")
            krs.append({"id": kid, "objective": oid, "objective_title": title, "title": kt,
                        "current": cur, "target": tgt, "unit": str(k.get("unit") or "")})
    return F, krs


def cascade(data, krs, findings):
    c = data.get("product_contribution", 0.3)
    if num(c) is None or not 0 < c <= 1:
        findings.append({"where": "product_contribution", "quote": repr(c),
                         "rule": "contribution must be a number in (0, 1]",
                         "fix": "set e.g. 0.3 for 30% of the company delta"})
        c = 0.3
    teams = data.get("teams")
    if teams is not None and not isinstance(teams, list):
        findings.append({"where": "teams", "quote": repr(teams)[:60], "rule": "teams must be a list",
                         "fix": "use \"teams\": [{\"name\": ..., \"keywords\": [...]}, ...]"})
    teams = teams if isinstance(teams, list) else []
    norm = []
    for t in teams:
        if isinstance(t, str):
            t = {"name": t}
        if not isinstance(t, dict):
            findings.append({"where": "teams", "quote": repr(t)[:60], "rule": "team must be a name or an object",
                             "fix": "use {\"name\": ..., \"keywords\": [...]}"})
            continue
        for key in ("keywords", "owns"):
            if t.get(key) is not None and not isinstance(t.get(key), list):
                findings.append({"where": str(t.get("name") or "team"), "quote": repr(t[key])[:60],
                                 "rule": f"team {key} must be a list", "fix": f"use \"{key}\": [\"...\"]"})
                t = dict(t, **{key: []})
        if str(t.get("name") or "").strip():
            norm.append({"name": str(t["name"]).strip(),
                         "keywords": [str(x).lower() for x in (t.get("keywords") or [])],
                         "owns": [str(x) for x in (t.get("owns") or [])]})
    product, team_rows = [], {t["name"]: [] for t in norm}
    for k in krs:
        if k["current"] is None or k["target"] is None or k["current"] == k["target"]:
            continue
        delta = k["target"] - k["current"]
        p_delta = delta * c
        product.append({"kr": k["id"], "title": k["title"], "unit": k["unit"], "current": k["current"],
                        "company_target": k["target"], "product_target": round(k["current"] + p_delta, 4),
                        "contribution": c})
        hay = (k["title"] + " " + k["objective_title"]).lower()
        owners = [t for t in norm if k["id"] in t["owns"] or any(w and w in hay for w in t["keywords"])]
        if norm and not owners:
            findings.append({"where": k["id"], "quote": k["title"],
                             "rule": "no team owns this KR",
                             "fix": f"add '{k['id']}' to a team's \"owns\" list or give a team a matching keyword"})
        for t in owners:
            share = p_delta / len(owners)
            team_rows[t["name"]].append({"kr": k["id"], "title": k["title"], "unit": k["unit"],
                                         "current": k["current"],
                                         "team_target": round(k["current"] + share, 4),
                                         "shared_with": len(owners) - 1})
    for t in norm:
        if not team_rows[t["name"]]:
            findings.append({"where": t["name"], "quote": f"keywords={t['keywords']} owns={t['owns']}",
                             "rule": "team owns no key result",
                             "fix": "add keywords that appear in KR titles, or list KR ids under \"owns\""})
    return product, team_rows


def render(data, findings, product, team_rows, nobj, nkr):
    q = data.get("quarter", "(quarter not given)")
    o = [f"# OKR cascade, {q}", "",
         f"Read: {nobj} objectives, {nkr} key results, {len(team_rows)} teams. "
         f"Product contribution: {fmt(data.get('product_contribution', 0.3) * 100)}% of each company delta.", ""]
    if product:
        o += ["## Product KRs", "", "| KR | Metric | Current | Company target | Product target |", "|---|---|---|---|---|"]
        o += [f"| {p['kr']} | {p['title']} | {fmt(p['current'])} | {fmt(p['company_target'])} | {fmt(p['product_target'])} {p['unit']} |" for p in product]
        o.append("")
    for name, rows in team_rows.items():
        if rows:
            o += [f"## {name}", "", "| KR | Metric | Current | Team target |", "|---|---|---|---|"]
            o += [f"| {r['kr']} | {r['title']} | {fmt(r['current'])} | {fmt(r['team_target'])} {r['unit']}"
                  + (f" (shared with {r['shared_with']})" if r["shared_with"] else "") + " |" for r in rows]
            o.append("")
    if findings:
        o += ["## Findings", ""]
        for i, f in enumerate(findings, 1):
            o.append(f"{i}. [{f['where']}] \"{f['quote']}\": {f['rule']}. Fix: {f['fix']}")
        o += ["", "Next actions:"]
        o += [f"- {f['fix']} ({f['where']})" for f in findings[:3]]
        o += ["", f"FIX {len(findings)} issues"]
    else:
        o.append("PASS: every KR is measurable and owned")
    return "\n".join(o)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Audit company OKRs (JSON) and cascade them to product and teams.")
    ap.add_argument("input", nargs="?", help="OKR JSON file, or - for stdin")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--contribution", "-c", type=float, help="override product_contribution (0-1]")
    a = ap.parse_args(argv)
    if a.input is None:
        print("BLOCKED: no input given (pass an OKR JSON file, or - for stdin)")
        return 2
    try:
        data = load(a.input)
        if a.contribution is not None:
            data["product_contribution"] = a.contribution
        findings, krs = audit(data)
        product, team_rows = cascade(data, krs, findings)
    except Unusable as e:
        print(f"BLOCKED: {e}")
        return 2
    nobj = len(data["company"]["objectives"])
    if a.json or a.format == "json":
        print(json.dumps({"verdict": "FIX" if findings else "PASS", "read": {"objectives": nobj, "key_results": len(krs), "teams": len(team_rows)},
                          "findings": findings, "product": product, "teams": team_rows}, indent=2))
    else:
        print(render(data, findings, product, team_rows, nobj, len(krs)))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
