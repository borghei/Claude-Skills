#!/usr/bin/env python3
"""
persona_generator.py - build personas only from the research rows you supply.

Every attribute on the persona cites the interview or survey rows behind it. An attribute with no
supporting row is printed as "no evidence"; nothing is filled in from templates, archetypes or
defaults, and no name is invented.

Usage:
    python3 persona_generator.py research.json
    python3 persona_generator.py research.csv --segment-by segment
    python3 persona_generator.py research.json --min-rows 5 --format json      (legacy alias: --json)

Input: JSON ({"participants": [...]} or a list) or CSV, one row per interview or survey response.
Recognised fields (all optional except that each row needs at least one of them):
    id                 row identifier cited as evidence (default: row number, e.g. r3)
    source             interview | survey | ...
    segment            segment label (used by --segment-by segment)
    age                number
    occupation, location, usage_frequency, primary_device, usage_context   text
    tech_proficiency   1-10 or a label (beginner / intermediate / advanced)
    goals, pain_points, motivations, features_used, quotes                 list (CSV: separate with ';')
Other fields are listed under "not used".

Findings (exit 1): a persona resting on fewer than --min-rows rows (default 5, internal heuristic),
attributes with no evidence, attributes resting on a single row, an age spread over 25 years or no
dominant value (internal heuristics for "this segment is too broad").

Exit codes: 0 every persona is fully evidenced, 1 findings, 2 unusable input (missing, empty, wrong shape,
no recognised fields).
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from collections import Counter, OrderedDict
from pathlib import Path

SCALAR = ["occupation", "location", "usage_frequency", "primary_device", "usage_context"]
LISTS = ["goals", "pain_points", "motivations", "features_used"]
ALL_ATTRS = ["age"] + SCALAR + ["tech_proficiency"] + LISTS + ["quotes"]
KNOWN = set(ALL_ATTRS) | {"id", "source", "segment", "name", "participant", "user_id"}
TECH_LABELS = {"beginner": 2, "novice": 2, "low": 2, "intermediate": 5, "medium": 5, "advanced": 8, "high": 8, "expert": 9}
AGE_SPREAD_MAX = 25
HEURISTIC = "internal heuristic"


class InputError(Exception):
    pass


def as_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    return [v.strip() for v in str(value).split(";") if v.strip()]


def load(path: str) -> list[dict]:
    p = Path(path)
    if not p.is_file():
        raise InputError(f"file not found: {path}")
    try:
        text = p.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {path}: {exc}")
    if not text.strip():
        raise InputError(f"{path} is empty")
    if path.lower().endswith(".csv"):
        try:
            rows = list(csv.DictReader(text.splitlines()))
        except csv.Error as exc:
            raise InputError(f"{path}: bad CSV ({exc})")
    else:
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise InputError(f"{path} is not valid JSON (line {exc.lineno}: {exc.msg})")
        if isinstance(data, dict):
            for key in ("participants", "responses", "rows", "users"):
                if isinstance(data.get(key), list):
                    data = data[key]
                    break
            else:
                raise InputError("expected a list of research rows or {\"participants\": [...]}")
        rows = data
    if not isinstance(rows, list) or not rows:
        raise InputError("no research rows: supply at least one interview or survey row")
    if not all(isinstance(r, dict) for r in rows):
        raise InputError("every research row must be an object with fields like age, occupation, pain_points")
    out = []
    for i, r in enumerate(rows, 1):
        r = {str(k).strip().lower(): v for k, v in r.items() if v not in (None, "", [])}
        if not any(k in r for k in ALL_ATTRS):
            continue
        r["_id"] = str(r.get("id") or r.get("participant") or r.get("user_id") or f"r{i}")
        out.append(r)
    if not out:
        raise InputError(f"none of the {len(rows)} rows has a recognised field ({', '.join(ALL_ATTRS)})")
    return out


def cite(ids: list[str], limit: int = 8) -> str:
    ids = list(OrderedDict.fromkeys(ids))
    return ", ".join(ids[:limit]) + (f" +{len(ids) - limit} more" if len(ids) > limit else "")


def build_persona(label: str, rows: list[dict], min_rows: int) -> dict:
    n = len(rows)
    attrs, findings = OrderedDict(), []

    def add(rule, quote, problem, fix):
        findings.append({"persona": label, "rule": rule, "quote": quote, "problem": problem, "fix": fix})

    # age
    ages = []
    for r in rows:
        try:
            ages.append((float(r["age"]), r["_id"]))
        except (KeyError, TypeError, ValueError):
            pass
    if ages:
        vals = [a for a, _ in ages]
        med = statistics.median(vals)
        attrs["age"] = {"value": f"median {med:g} (range {min(vals):g}-{max(vals):g})", "support": len(ages),
                        "rows": [i for _, i in ages]}
        if max(vals) - min(vals) > AGE_SPREAD_MAX:
            add("too_broad.age", f"ages {min(vals):g}-{max(vals):g}",
                f"Age spread over {AGE_SPREAD_MAX} years in one persona ({HEURISTIC}); a median hides two groups.",
                "Re-run with --segment-by occupation (or another field) so each persona covers one group.")
    else:
        attrs["age"] = None

    # scalar fields
    for field in SCALAR:
        vals = [(str(r[field]).strip(), r["_id"]) for r in rows if field in r]
        if not vals:
            attrs[field] = None
            continue
        counts = Counter(v.lower() for v, _ in vals)
        top, c = counts.most_common(1)[0]
        shown = next(v for v, _ in vals if v.lower() == top)
        others = [f"{k} ({v})" for k, v in counts.most_common()[1:4]]
        ranked = counts.most_common()
        if len(ranked) > 1 and ranked[1][1] == c:
            shown = "no majority: " + ", ".join(f"{k} ({v})" for k, v in ranked if v == c)
            others = [f"{k} ({v})" for k, v in ranked if v != c][:3]
        attrs[field] = {"value": shown + (f"; also {', '.join(others)}" if others else ""),
                        "support": c, "of": len(vals), "rows": [i for v, i in vals if v.lower() == top]}
        if len(vals) >= 4 and c / len(vals) < 0.5:
            add(f"too_broad.{field}", f"{field}: " + ", ".join(f"{k} ({v})" for k, v in counts.most_common(3)),
                f"No {field} value covers half the rows ({HEURISTIC}); this persona blends groups.",
                f"Re-run with --segment-by {field}.")

    # tech proficiency
    tech = []
    for r in rows:
        v = r.get("tech_proficiency")
        if v is None:
            continue
        try:
            tech.append((float(v), r["_id"]))
        except (TypeError, ValueError):
            if str(v).strip().lower() in TECH_LABELS:
                tech.append((TECH_LABELS[str(v).strip().lower()], r["_id"]))
    if tech:
        med = statistics.median(t for t, _ in tech)
        label_t = "beginner" if med < 3 else "intermediate" if med < 7 else "advanced"
        attrs["tech_proficiency"] = {"value": f"{label_t} (median {med:g} on 1-10)", "support": len(tech),
                                     "rows": [i for _, i in tech]}
    else:
        attrs["tech_proficiency"] = None

    # list fields
    for field in LISTS:
        mentions: dict = {}
        display: dict = {}
        for r in rows:
            for item in as_list(r.get(field)):
                key = item.lower()
                display.setdefault(key, item)
                mentions.setdefault(key, []).append(r["_id"])
        if not mentions:
            attrs[field] = None
            continue
        ranked = sorted(mentions.items(), key=lambda kv: (-len(set(kv[1])), kv[0]))[:5]
        attrs[field] = {"items": [{"value": display[k], "support": len(set(ids)), "rows": list(OrderedDict.fromkeys(ids))}
                                  for k, ids in ranked]}

    # quotes: verbatim only
    quotes = [(q, r["_id"]) for r in rows for q in as_list(r.get("quotes"))]
    attrs["quotes"] = {"items": [{"value": q, "support": 1, "rows": [i]} for q, i in quotes[:3]]} if quotes else None

    # evidence findings
    missing = [k for k, v in attrs.items() if v is None]
    if missing:
        add("no_evidence", ", ".join(missing), f"{len(missing)} attribute(s) have no supporting row and are shown as \"no evidence\".",
            "Add these as questions or columns in the next round: "
            + "; ".join(f"'{m}'" for m in missing[:6]) + ". Do not fill them in by assumption.")
    single = []
    for k, v in attrs.items():
        if v is None or k == "quotes":
            continue
        top_support = v["items"][0]["support"] if "items" in v else v["support"]
        if top_support == 1 and n > 1:
            single.append(k)
    if single:
        add("single_source", ", ".join(single), "These attributes rest on one row each.",
            "Treat them as hypotheses; confirm each with at least 2 more participants before design decisions.")
    if n < min_rows:
        add("small_sample", f"{n} row(s): {cite([r['_id'] for r in rows])}",
            f"Persona rests on fewer than {min_rows} rows ({HEURISTIC}).",
            f"Recruit {min_rows - n} more participant{'s' if min_rows - n != 1 else ''} from this segment, then re-run.")

    implications = []
    pains = attrs.get("pain_points")
    if pains and pains["items"][0]["support"] >= 2:
        top = pains["items"][0]
        implications.append(f"Fix \"{top['value']}\" first: raised by {top['support']} of {n} rows ({cite(top['rows'])}).")
    dev = attrs.get("primary_device")
    if dev and dev["support"] >= 2 and dev["support"] / dev["of"] >= 0.6:
        implications.append(f"Design for {dev['value'].split(';')[0]} first: {dev['support']} of {dev['of']} rows ({cite(dev['rows'])}).")
    goals = attrs.get("goals")
    if goals and goals["items"][0]["support"] >= 2:
        g = goals["items"][0]
        implications.append(f"Make \"{g['value']}\" the primary task flow: {g['support']} of {n} rows ({cite(g['rows'])}).")

    sources = Counter(str(r.get("source", "unspecified")).lower() for r in rows)
    return {"persona": label, "rows": n, "row_ids": [r["_id"] for r in rows],
            "sources": dict(sources), "attributes": attrs, "design_implications": implications,
            "findings": findings}


def generate(rows: list[dict], segment_by: str | None, min_rows: int) -> dict:
    unused = sorted({k for r in rows for k in r if not k.startswith("_") and k not in KNOWN})
    groups: OrderedDict = OrderedDict()
    if segment_by:
        if not any(segment_by in r for r in rows):
            raise InputError(f"--segment-by '{segment_by}': no row has that field")
        for r in rows:
            groups.setdefault(str(r.get(segment_by, "(no value)")).strip(), []).append(r)
    else:
        groups["all participants"] = rows
    personas = [build_persona(f"{segment_by}={k}" if segment_by else k, v, min_rows) for k, v in groups.items()]
    findings = [f for p in personas for f in p["findings"]]
    return {
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
        "read": {"rows": len(rows), "personas": len(personas), "segment_by": segment_by, "not_used": unused},
        "personas": personas,
        "findings": findings,
        "next_actions": [f["fix"] for f in sorted(findings, key=lambda f: {"small_sample": 0, "no_evidence": 1}.get(f["rule"], 2))[:3]],
    }


def fmt_attr(v) -> tuple[str, str]:
    if v is None:
        return "no evidence", "-"
    if "items" in v:
        return "; ".join(f"{i['value']} ({i['support']})" for i in v["items"]), cite([x for i in v["items"] for x in i["rows"]])
    support = f"{v['support']} of {v['of']}" if "of" in v else f"{v['support']}"
    return f"{v['value']} [{support}]", cite(v["rows"])


def render_text(r: dict) -> str:
    out = [f"{r['verdict']}  personas: {r['read']['personas']} from {r['read']['rows']} research rows"
           + (f", segmented by {r['read']['segment_by']}" if r["read"]["segment_by"] else "")]
    if r["read"]["not_used"]:
        out.append("Fields not used: " + ", ".join(r["read"]["not_used"]))
    for p in r["personas"]:
        out += ["", f"## Persona: {p['persona']} ({p['rows']} rows: {cite(p['row_ids'])}; sources: "
                + ", ".join(f"{k} {v}" for k, v in p["sources"].items()) + ")",
                "Name it yourself; the tool does not invent names.", "",
                "| Attribute | Value (rows supporting) | Evidence rows |", "|-----------|-------------------------|---------------|"]
        for k, v in p["attributes"].items():
            val, rows = fmt_attr(v)
            out.append(f"| {k} | {val} | {rows} |")
        if p["design_implications"]:
            out += ["", "Design implications (from rows above):"] + [f"- {i}" for i in p["design_implications"]]
    if r["findings"]:
        out += ["", "Findings:"]
        for i, f in enumerate(r["findings"], 1):
            out.append(f"{i}. [{f['persona']}] {f['rule']}: {f['quote']}. {f['problem']} Fix: {f['fix']}")
    if r["next_actions"]:
        out += ["", "Next actions:"] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description="Build evidence-cited personas from interview or survey rows (JSON or CSV).")
    ap.add_argument("input", help="research rows, .json or .csv (see assets/sample_research.json)")
    ap.add_argument("legacy_format", nargs="?", choices=["text", "json"], help=argparse.SUPPRESS)
    ap.add_argument("--segment-by", default=None, help="field to split personas on, e.g. segment or occupation")
    ap.add_argument("--min-rows", type=int, default=5, help="rows a persona needs before it is trusted (default 5)")
    ap.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    args = ap.parse_args()
    fmt = "json" if (args.json or args.legacy_format == "json") else args.format
    try:
        if args.min_rows < 1:
            raise InputError("--min-rows must be at least 1")
        result = generate(load(args.input), args.segment_by and args.segment_by.lower(), args.min_rows)
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2) if fmt == "json" else render_text(result))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
