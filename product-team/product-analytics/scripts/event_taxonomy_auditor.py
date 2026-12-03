#!/usr/bin/env python3
"""
event_taxonomy_auditor.py - audit an analytics event inventory.

Checks naming consistency, PII risk in property names, duplicate events,
missing documentation, gaps against expected events, and critical events fired
only client-side. Each finding quotes the event or property and gives a fix.
PII detection matches whole words in property names (email, phone, ssn, ...);
it can miss personal data stored under neutral names. Rules are internal
heuristics.

Exit codes: 0 no findings, 1 findings, 2 unusable input.

Usage:
    python3 event_taxonomy_auditor.py assets/sample_events.json
    python3 event_taxonomy_auditor.py --input event_inventory.json --format json

Input schema:
{
  "as_of": "2026-05-27", "expected_naming_convention": "snake_case",
  "events": [{"name": "message_sent", "category": "core_action", "owner": "Messaging",
              "documented": true, "fired_from": ["server"],
              "properties": [{"name": "user_id", "type": "string", "pii_tier": "internal"}]}],
  "expected_events": ["message_sent", "user_signed_up"]
}
pii_tier is one of public|internal|confidential|restricted.
"""
from __future__ import annotations

import argparse
import re
from collections import Counter
from typing import Any

import common
from common import Unusable, finding

SNAKE = re.compile(r"^[a-z][a-z0-9]*(_[a-z0-9]+)*$")
PII_WORDS = {"email": "high", "phone": "high", "ssn": "critical", "address": "high", "password": "critical",
             "secret": "critical", "token": "high", "passport": "critical", "dob": "high", "birthday": "high",
             "firstname": "high", "lastname": "high", "fullname": "high", "ip": "medium", "ipaddress": "medium",
             "query": "medium", "iban": "high", "creditcard": "critical", "cardnumber": "critical"}
PII_PAIRS = {("first", "name"): "high", ("last", "name"): "high", ("full", "name"): "high", ("credit", "card"): "critical",
             ("card", "number"): "critical", ("ip", "address"): "medium", ("search", "query"): "medium",
             ("free", "text"): "medium", ("message", "content"): "medium", ("date", "birth"): "high",
             ("user", "name"): "medium", ("display", "name"): "medium"}
TIERS = {"public", "internal", "confidential", "restricted"}


def words(name: str) -> list[str]:
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    return [w for w in re.split(r"[^A-Za-z0-9]+", name.lower()) if w]


def snake(name: str) -> str:
    return "_".join(words(name))


def pii_risk(pname: str) -> tuple[str, str] | None:
    w = words(pname)
    for a, b in zip(w, w[1:]):
        if (a, b) in PII_PAIRS:
            return a + " " + b, PII_PAIRS[(a, b)]
    for x in w:
        if x in PII_WORDS:
            return x, PII_WORDS[x]
    return None


def analyze(state: Any) -> dict[str, Any]:
    if not isinstance(state, dict) or not isinstance(state.get("events"), list) or not state["events"]:
        raise Unusable("need a JSON object with a non-empty 'events' list")
    f: list[dict[str, str]] = []
    events: list[dict[str, Any]] = []
    for i, e in enumerate(state["events"]):
        if not isinstance(e, dict) or not isinstance(e.get("name"), str) or not e["name"].strip():
            f.append(finding("fail", f"events[{i}]", repr(e)[:60], "event has no name", "give every event a unique snake_case name"))
        else:
            events.append(e)
    if not events:
        raise Unusable("no event has a usable 'name'")
    props_read = 0
    styles: Counter[str] = Counter()
    for e in events:
        n = e["name"]
        if re.search(r"\s", n):
            style = "invalid"
            f.append(finding("fail", f"event '{n}'", "contains whitespace", "event names must not contain spaces", f"rename to '{snake(n)}'"))
        elif SNAKE.match(n):
            style = "snake_case"
        elif "-" in n:
            style = "kebab-case"
            f.append(finding("warn", f"event '{n}'", "uses dashes", "one naming style (snake_case)", f"rename to '{snake(n)}'"))
        elif re.match(r"^[a-z][a-zA-Z0-9]*$", n) and re.search(r"[A-Z]", n):
            style = "camelCase"
            f.append(finding("warn", f"event '{n}'", "camelCase", "one naming style (snake_case)", f"rename to '{snake(n)}'"))
        elif re.match(r"^[A-Z]", n):
            style = "PascalCase"
            f.append(finding("warn", f"event '{n}'", "starts with a capital", "one naming style (snake_case)", f"rename to '{snake(n)}'"))
        else:
            style = "other"
            f.append(finding("warn", f"event '{n}'", "unrecognised naming pattern", "one naming style (snake_case)", f"rename to '{snake(n)}'"))
        styles[style] += 1
        if e.get("documented") is not True:
            f.append(finding("warn", f"event '{n}'", f"documented={e.get('documented')!r}", "every event needs documentation",
                             f"add '{n}' to the tracking plan with trigger, owner and properties and set documented: true"))
        if not e.get("owner"):
            f.append(finding("warn", f"event '{n}'", "no owner", "every event needs an owner", "assign the team that ships and maintains it"))
        props = e.get("properties") or []
        if not isinstance(props, list):
            f.append(finding("fail", f"event '{n}'", f"properties={props!r}"[:60], "properties must be a list", "use [{name, type, pii_tier}]"))
            props = []
        for p in props:
            if not isinstance(p, dict) or not isinstance(p.get("name"), str):
                f.append(finding("fail", f"event '{n}'", repr(p)[:60], "property has no name", "give it a name"))
                continue
            props_read += 1
            pn, tier = p["name"], str(p.get("pii_tier") or "").lower()
            if not p.get("type"):
                f.append(finding("warn", f"event '{n}' property '{pn}'", "no type", "every property needs a type", "declare string/int/bool/timestamp"))
            if not tier:
                f.append(finding("warn", f"event '{n}' property '{pn}'", "no pii_tier", "every property needs a PII tier",
                                 "set pii_tier to public, internal, confidential or restricted"))
            elif tier not in TIERS:
                f.append(finding("warn", f"event '{n}' property '{pn}'", f"pii_tier '{tier}'", "unknown tier",
                                 "use public, internal, confidential or restricted"))
            hit = pii_risk(pn)
            if hit and tier in ("public", "internal", ""):
                f.append(finding("fail" if hit[1] == "critical" else "warn", f"event '{n}' property '{pn}'",
                                 f"'{hit[0]}' looks like {hit[1]}-risk personal data, tier is '{tier or 'unset'}'",
                                 "personal data must carry a confidential or restricted tier",
                                 f"drop '{pn}' from the event or hash/tokenise it and set pii_tier to confidential"))
            if tier == "restricted":
                f.append(finding("fail", f"event '{n}' property '{pn}'", "tier restricted", "restricted data should not be in analytics",
                                 f"remove '{pn}' from the event payload; join it server-side if needed"))
        cat = str(e.get("category") or "").lower()
        src = [str(x).lower() for x in (e.get("fired_from") or [])] if isinstance(e.get("fired_from") or [], list) else []
        if cat in ("lifecycle", "core_action") and src and "server" not in src:
            f.append(finding("warn", f"event '{n}'", f"{cat} event fired from {src} only", "critical events lost to ad blockers and network drops",
                             f"also fire '{n}' from the server"))
    used = [k for k in styles if k != "invalid"]
    if len(used) > 1:
        f.append(finding("warn", "taxonomy", "mixed naming styles: " + ", ".join(f"{k} x{v}" for k, v in styles.items()),
                         "one naming style across the taxonomy", "migrate all event names to snake_case"))
    names = [e["name"] for e in events]
    for n, c in Counter(names).items():
        if c > 1:
            f.append(finding("fail", f"event '{n}'", f"listed {c} times", "event names must be unique", "merge the entries or rename one"))
    uniq = sorted(set(names))
    for i, a in enumerate(uniq):
        for b in uniq[i + 1:]:
            if snake(a).replace("_", "") == snake(b).replace("_", ""):
                f.append(finding("warn", f"events '{a}' / '{b}'", "differ only in case or separators", "likely duplicates",
                                 f"keep one (suggest '{snake(a)}') and migrate the other"))
    tense = ("_sent", "_sending", "_send")
    for i, a in enumerate(uniq):
        for b in uniq[i + 1:]:
            if a.split("_")[0] == b.split("_")[0] and any(t in a for t in tense) and any(t in b for t in tense) \
                    and snake(a).replace("_", "") != snake(b).replace("_", ""):
                f.append(finding("warn", f"events '{a}' / '{b}'", "same object, different tense", "one tense (past) for events",
                                 "keep the past-tense name and migrate the other"))
    expected = state.get("expected_events") or []
    if isinstance(expected, list):
        for x in expected:
            if x not in names:
                f.append(finding("warn", f"expected event '{x}'", "missing from inventory", "expected events must exist",
                                 f"instrument '{x}' or remove it from expected_events"))
    return {"as_of": str(state.get("as_of", "")), "events": len(events), "properties": props_read,
            "dominant_style": styles.most_common(1)[0][0], "findings": f}


def backlog(f: list[dict[str, str]]) -> str:
    order = {"fail": 0, "warn": 1, "info": 2}
    rows = ["| # | Severity | Where | Fix | Owner |", "|---|---|---|---|---|"]
    for i, x in enumerate(sorted(f, key=lambda x: order.get(x["severity"], 9)), 1):
        rows.append(f"| {i} | {x['severity']} | {x['where']} | {x['fix']} |  |")
    return "\n".join(rows)


def main() -> int:
    ap = common.build_parser("Audit an analytics event taxonomy", __doc__)
    args: argparse.Namespace = ap.parse_args()
    r = analyze(common.load_json(args))
    f = r["findings"]
    verdict, code = common.verdict_line(f)
    top = Counter(x["rule"] for x in f if x["severity"] == "fail") or Counter(x["rule"] for x in f if x["severity"] == "warn")
    actions = []
    for rule, _ in top.most_common(3):
        x = next(i for i in f if i["rule"] == rule)
        actions.append(f"{x['fix']} (rule: {rule}; {sum(1 for i in f if i['rule'] == rule)} occurrence(s))")
    report = {"verdict": verdict, "read": {"events": r["events"], "properties": r["properties"], "dominant_style": r["dominant_style"]},
              "findings": f, "next_actions": actions, "artifact_markdown": backlog(f)}
    lines = [f"Event taxonomy audit {r['as_of']}".rstrip(),
             f"Read: {r['events']} events, {r['properties']} properties, dominant style {r['dominant_style']}", ""]
    lines += common.findings_text(f) or ["No findings."]
    if actions:
        lines += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(actions, 1)]
    lines += ["", "Remediation backlog:", backlog(f), "", verdict]
    common.emit(args, report, "\n".join(lines))
    return code


if __name__ == "__main__":
    common.run(main)
