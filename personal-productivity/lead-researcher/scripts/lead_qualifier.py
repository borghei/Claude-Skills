#!/usr/bin/env python3
"""
Lead Qualifier - score and tier a list of leads against an ICP definition.

Usage:
    python3 lead_qualifier.py icp.json leads.csv
    python3 lead_qualifier.py icp.json leads.csv --format json

Exit codes: 0 every lead is usable (tier A or B, no missing data, none
disqualified); 1 at least one lead needs action; 2 unusable input.

Tier cut-offs (A >= 75, B >= 50) are internal heuristics, not benchmarks.
Blank cells are reported as missing data, never scored as a mismatch.
"""

import argparse
import csv
import json
import re
import sys
from pathlib import Path

TIER_A = 75.0  # heuristic
TIER_B = 50.0  # heuristic
MIN_COVERAGE = 0.5  # share of must-have weight that must be evaluable


class InputError(Exception):
    pass


def normalize(value):
    return "" if value is None else str(value).strip().lower()


def phrase_in(needle, haystack):
    """Whole-word/phrase match, so 'us' does not match 'australia'."""
    needle = normalize(needle)
    if not needle:
        return False
    return re.search(r"(?<![a-z0-9])" + re.escape(needle) + r"(?![a-z0-9])", haystack) is not None


def to_number(raw):
    try:
        return float(str(raw).replace(",", "").strip())
    except (ValueError, TypeError):
        return None


def evaluate(rule, lead):
    """Return (state, detail): state is 'match', 'miss' or 'missing'."""
    field = rule["field"]
    raw = lead.get(field)
    if raw is None or not str(raw).strip():
        return "missing", ""
    has_band = rule.get("min") is not None or rule.get("max") is not None
    if has_band:
        n = to_number(raw)
        if n is None:
            return "missing", f"{field}={raw!r} is not a number"
        lo, hi = rule.get("min"), rule.get("max")
        ok = (lo is None or n >= lo) and (hi is None or n <= hi)
        return ("match" if ok else "miss"), f"{field}={raw}"
    vals = rule.get("value")
    cands = vals if isinstance(vals, list) else [vals]
    low = normalize(raw)
    hit = any(phrase_in(c, low) for c in cands if c is not None)
    return ("match" if hit else "miss"), f"{field}={raw}"


def describe(rule):
    if rule.get("min") is not None or rule.get("max") is not None:
        return f"{rule['field']} in [{rule.get('min', '-')}, {rule.get('max', '-')}]"
    v = rule.get("value")
    return f"{rule['field']} in {v if isinstance(v, list) else [v]}"


def score_lead(icp, lead):
    # Disqualifiers first
    for rule in icp.get("disqualifiers", []):
        state, detail = evaluate(rule, lead)
        if state == "match":
            return {
                "score": None, "tier": "disqualified",
                "reason": f"{detail} hits disqualifier {describe(rule)}",
                "matched_signals": [], "missing_fields": [],
                "fix": f"Drop this lead from outreach (rule: {describe(rule)}).",
            }

    matched, missed, missing = [], [], []
    earned = possible = must_total = must_seen = 0.0
    for rule in icp["must_have"]:
        w = float(rule.get("weight", 10))
        must_total += w
        state, detail = evaluate(rule, lead)
        if state == "missing":
            missing.append(f"{rule['field']} ({detail})" if detail else rule["field"])
            continue
        must_seen += w
        possible += w
        if state == "match":
            earned += w
            matched.append(detail)
        else:
            missed.append(f"{detail} (needs {describe(rule)})")
    for rule in icp.get("nice_to_have", []):
        w = float(rule.get("weight", 5)) * 0.5
        state, detail = evaluate(rule, lead)
        if state == "missing":
            continue  # absent optional data is not a penalty
        possible += w
        if state == "match":
            earned += w
            matched.append(detail)

    missing = sorted(set(missing))
    if must_total and must_seen / must_total < MIN_COVERAGE:
        return {
            "score": None, "tier": "unscored",
            "reason": f"missing data for must-have field(s): {', '.join(missing)}",
            "matched_signals": matched, "missing_fields": missing,
            "fix": f"Fill the {', '.join(missing)} column(s) for this lead, then re-run.",
        }
    score = round(earned / possible * 100, 1) if possible else 0.0
    tier = "A" if score >= TIER_A else "B" if score >= TIER_B else "C"
    if missed:
        reason = "fails: " + "; ".join(missed)
    else:
        reason = f"matches {len(matched)} signal(s)"
    if missing:
        reason += f"; missing data: {', '.join(missing)}"
    fix = None
    if missing:
        fix = f"Fill the {', '.join(missing)} column(s); score is based on the rest."
    elif tier == "C":
        fix = "Skip outreach: it fails " + ("; ".join(missed) if missed else "too many rules") + "."
    return {"score": score, "tier": tier, "reason": reason,
            "matched_signals": matched, "missing_fields": missing, "fix": fix}


def opener(icp, lead, result):
    """Paste-ready opening line from the strongest matched nice-to-have signal."""
    best = None
    for rule in icp.get("nice_to_have", []):
        state, detail = evaluate(rule, lead)
        if state == "match" and (best is None or float(rule.get("weight", 5)) > best[0]):
            best = (float(rule.get("weight", 5)), rule["field"], str(lead.get(rule["field"], "")).strip())
    if best is None:
        return None
    return (f"Hi {{first name}}, I saw {lead.get('company', 'your company')} lists "
            f"\"{best[2]}\" ({best[1]}) - {{one sentence linking it to your problem}}. "
            f"{{one concrete question}}? (verify this signal before sending)")


def load_icp(path):
    try:
        icp = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise InputError(f"ICP file not found: {path}")
    except OSError as exc:
        raise InputError(f"ICP file cannot be read: {path} ({exc.strerror or exc})")
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise InputError(f"ICP is not valid JSON: {exc}")
    if not isinstance(icp, dict):
        raise InputError("ICP must be a JSON object")
    musts = icp.get("must_have")
    if not isinstance(musts, list) or not musts:
        raise InputError("ICP needs a non-empty 'must_have' list (see assets/icp_schema.json)")
    for key in ("must_have", "nice_to_have", "disqualifiers"):
        rules = icp.get(key, [])
        if not isinstance(rules, list):
            raise InputError(f"ICP '{key}' must be a list")
        for i, r in enumerate(rules):
            if not isinstance(r, dict) or not r.get("field"):
                raise InputError(f"ICP {key}[{i}] needs a 'field'")
            name = f"ICP {key}[{i}] ('{r['field']}')"
            if r.get("value") is None and r.get("min") is None and r.get("max") is None:
                raise InputError(f"{name} needs 'value' or 'min'/'max'")
            for b in ("min", "max"):
                if r.get(b) is not None and (isinstance(r[b], bool) or not isinstance(r[b], (int, float))):
                    raise InputError(f"{name} '{b}' must be a number, got {r[b]!r}")
            if r.get("min") is None and r.get("max") is None:
                v = r.get("value")
                vs = v if isinstance(v, list) else [v]
                if not vs or any(not isinstance(x, str) or not x.strip() for x in vs):
                    raise InputError(f"{name} 'value' must be a non-empty string or list of strings, got {v!r}")
            if "weight" in r:
                w = r["weight"]
                if isinstance(w, bool) or not isinstance(w, (int, float)) or w <= 0:
                    raise InputError(f"{name} 'weight' must be a number greater than 0, got {w!r}")
    return icp


def load_leads(path, icp):
    try:
        with Path(path).open(encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            leads = list(reader)
            header = reader.fieldnames or []
    except FileNotFoundError:
        raise InputError(f"leads file not found: {path}")
    except OSError as exc:
        raise InputError(f"leads file cannot be read: {path} ({exc.strerror or exc})")
    except (UnicodeDecodeError, csv.Error) as exc:
        raise InputError(f"leads file is not readable CSV: {exc}")
    if not leads:
        raise InputError("leads file has no data rows")
    fields = {r["field"] for k in ("must_have", "nice_to_have", "disqualifiers")
              for r in icp.get(k, [])}
    if not fields & set(header):
        raise InputError(f"leads header {header} has none of the ICP fields {sorted(fields)}")
    return leads, header


def render_text(summary, rows, header):
    c = summary["counts"]
    lines = [f"Read {summary['leads']} leads; columns: {', '.join(header)}",
             "Tiers: A >= 75, B >= 50 (heuristic cut-offs, not benchmarks).", ""]
    for r in sorted(rows, key=lambda r: (r["score"] is None, -(r["score"] or 0))):
        sc = "-" if r["score"] is None else f"{r['score']:.1f}"
        lines.append(f"[{r['tier']}] {r['company'] or '(no company)'}  score {sc}")
        lines.append(f"    why: {r['reason']}")
        if r["fix"]:
            lines.append(f"    fix: {r['fix']}")
        if r["opener"]:
            lines.append(f"    opener: {r['opener']}")
    lines.append("")
    lines.append(f"{summary['verdict']}  (A {c['A']}, B {c['B']}, C {c['C']}, "
                 f"unscored {c['unscored']}, disqualified {c['disqualified']})")
    nxt = summary["next_actions"]
    if nxt:
        lines.append("Next: " + " | ".join(f"{i}. {a}" for i, a in enumerate(nxt, 1)))
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(description="Score leads against an ICP definition.")
    p.add_argument("icp", help="Path to icp.json")
    p.add_argument("leads", help="Path to leads.csv")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="Alias for --format json")
    args = p.parse_args()
    fmt = "json" if args.json else args.format

    try:
        icp = load_icp(args.icp)
        leads, header = load_leads(args.leads, icp)
    except InputError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    rows = []
    for lead in leads:
        res = score_lead(icp, lead)
        res["company"] = (lead.get("company") or "").strip()
        res["opener"] = opener(icp, lead, res) if res["tier"] == "A" else None
        rows.append(res)

    counts = {t: 0 for t in ("A", "B", "C", "unscored", "disqualified")}
    for r in rows:
        counts[r["tier"]] += 1
    needs = counts["C"] + counts["unscored"] + counts["disqualified"] + \
        sum(1 for r in rows if r["tier"] in ("A", "B") and r["missing_fields"])
    verdict = "PASS" if needs == 0 else f"FIX {needs} lead(s)"
    nxt = []
    if counts["unscored"] or any(r["missing_fields"] for r in rows):
        nxt.append("Fill the missing columns listed per lead and re-run")
    if counts["A"]:
        nxt.append(f"Send first-touch outreach to the {counts['A']} A-tier lead(s)")
    if counts["disqualified"] or counts["C"]:
        nxt.append("Remove disqualified and C-tier leads from the outreach list")
    summary = {"verdict": verdict, "leads": len(rows), "columns": header,
               "counts": counts, "next_actions": nxt[:3]}

    if fmt == "json":
        print(json.dumps({"summary": summary, "leads": rows}, indent=2))
    else:
        print(render_text(summary, rows, header))
    return 0 if needs == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
