#!/usr/bin/env python3
"""churn_intervention_planner.py - rank at-risk accounts and match interventions.

Reads a JSON file (or stdin) of accounts. Required per account: id, name, segment
(enterprise|mid-market|smb|plg), arr_usd, health (red|yellow|green), risk_drivers
(non-empty list from the catalog; an empty list is exit 2 because no
intervention can be matched without a driver), days_to_renewal. Optional: last_touch_days_ago,
exec_sponsor_engaged, support_open_p1. Optional fields left out are not assumed;
the recoverability factor that needs them is skipped and the account says so.

The priority score is an internal heuristic (segment x health x renewal urgency x
ARR), shown for ranking only. Recoverability (0-1) is reported beside it and
does not lower the rank: the account that is hardest to save is not less urgent. Interventions come from a fixed
catalog keyed by driver and segment, not from a prediction model.

Exit codes: 0 no account needs escalation, 1 at least one account flagged,
2 unusable input.

Usage:
    python3 churn_intervention_planner.py at_risk_accounts.json
    python3 churn_intervention_planner.py --input at_risk_accounts.json --format json
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


SEGMENT_TIER_FACTOR = {
    "enterprise": 1.0,
    "mid-market": 0.8,
    "smb": 0.5,
    "plg": 0.3,
}

HEALTH_FACTOR = {"red": 1.0, "yellow": 0.6, "green": 0.2}


# Intervention catalog — keyed by driver
INTERVENTIONS: dict[str, list[dict[str, Any]]] = {
    "adoption-decline": [
        {"action": "Adoption deep-dive workshop with power users", "owner": "CSM",
         "sla_days": 14, "applicable_segments": ["enterprise", "mid-market"]},
        {"action": "Triggered in-product campaign + email series to dormant users",
         "owner": "Lifecycle marketing", "sla_days": 7,
         "applicable_segments": ["smb", "plg", "mid-market"]},
        {"action": "Re-baseline success plan with the customer", "owner": "CSM",
         "sla_days": 21, "applicable_segments": ["enterprise"]},
    ],
    "sponsor-change": [
        {"action": "Multi-thread: identify and engage new sponsor + 2 backup contacts",
         "owner": "CSM", "sla_days": 14, "applicable_segments": ["enterprise", "mid-market"]},
        {"action": "Executive-to-executive intro from CCO to new sponsor",
         "owner": "CCO", "sla_days": 21, "applicable_segments": ["enterprise"]},
    ],
    "technical-gap": [
        {"action": "Engineering escalation + interim workaround + roadmap commitment",
         "owner": "Technical CSM + Eng", "sla_days": 14, "applicable_segments": ["enterprise", "mid-market"]},
        {"action": "Surface workaround in knowledge base; tag as theme",
         "owner": "Support + Product Marketing", "sla_days": 7,
         "applicable_segments": ["smb", "plg"]},
    ],
    "commercial-pressure": [
        {"action": "Pricing review + tier engineering proposal",
         "owner": "Renewals + Deal Desk", "sla_days": 21,
         "applicable_segments": ["enterprise", "mid-market"]},
        {"action": "Multi-year commitment exchange for stability",
         "owner": "Renewals", "sla_days": 30, "applicable_segments": ["enterprise"]},
    ],
    "competitive-threat": [
        {"action": "Win-loss style discovery + competitive battlecard refresh",
         "owner": "CSM + Product Marketing", "sla_days": 14,
         "applicable_segments": ["enterprise", "mid-market"]},
        {"action": "Demonstrated differentiator workshop with technical buyer",
         "owner": "Solutions / SE", "sla_days": 21,
         "applicable_segments": ["enterprise", "mid-market"]},
    ],
    "low-engagement": [
        {"action": "Executive check-in from CCO; cadence reset",
         "owner": "CCO", "sla_days": 14, "applicable_segments": ["enterprise"]},
        {"action": "Triggered automated outreach + persona re-segmentation",
         "owner": "Lifecycle marketing", "sla_days": 7,
         "applicable_segments": ["smb", "plg", "mid-market"]},
    ],
    "support-pain": [
        {"action": "Support escalation to senior engineer; root-cause within 5 days",
         "owner": "Support lead", "sla_days": 5,
         "applicable_segments": ["enterprise", "mid-market"]},
        {"action": "Compensation conversation if SLA breaches were material",
         "owner": "Renewals", "sla_days": 14,
         "applicable_segments": ["enterprise"]},
    ],
    "consolidation": [
        {"action": "Engage CFO + procurement directly with consolidation TCO scenario",
         "owner": "CCO + CFO partner", "sla_days": 21,
         "applicable_segments": ["enterprise"]},
        {"action": "Compete against the chosen consolidator with ROI proof",
         "owner": "Sales + CSM", "sla_days": 30,
         "applicable_segments": ["enterprise", "mid-market"]},
    ],
    "outcome-not-met": [
        {"action": "Joint outcome diagnostic with customer; reset success plan",
         "owner": "CSM + customer sponsor", "sla_days": 14,
         "applicable_segments": ["enterprise", "mid-market"]},
        {"action": "Services engagement to accelerate first value",
         "owner": "Services lead", "sla_days": 30,
         "applicable_segments": ["enterprise"]},
    ],
}



class BadInput(Exception):
    pass


SEGMENTS = list(SEGMENT_TIER_FACTOR)
HEALTHS = list(HEALTH_FACTOR)


def need(r: dict, k: str, i: int):
    if k not in r or r[k] is None or r[k] == "":
        raise BadInput(f"accounts[{i}] is missing required field '{k}'")
    return r[k]


def to_num(v: Any, path: str, lo: float = 0) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v < lo:
        raise BadInput(f"{path} must be a number >= {lo}, got {v!r}")
    return float(v)


def recoverability(a: dict) -> tuple[float, list[str]]:
    """0-1 heuristic; only factors whose inputs were supplied are applied."""
    base, notes = 0.5, []
    d = a["days_to_renewal"]
    base += 0.2 if d > 90 else 0.1 if d > 60 else -0.2 if d < 30 else 0
    if a.get("exec_sponsor_engaged") is None:
        notes.append("exec_sponsor_engaged not supplied; sponsor factor skipped")
    else:
        base += 0.15 if a["exec_sponsor_engaged"] else -0.1
    if a.get("last_touch_days_ago") is None:
        notes.append("last_touch_days_ago not supplied; touch factor skipped")
    elif a["last_touch_days_ago"] > 60:
        base -= 0.15
    if a.get("support_open_p1") is None:
        notes.append("support_open_p1 not supplied; support factor skipped")
    elif a["support_open_p1"] > 0:
        base -= 0.1
    return max(0.0, min(1.0, base)), notes


def priority(a: dict) -> float:
    """Exposure x urgency. Recoverability is shown beside it, never multiplied in:
    a hard-to-save account is more urgent, not less."""
    d = a["days_to_renewal"]
    urgency = 1.5 if d <= 30 else 1.2 if d <= 60 else 1.0 if d <= 90 else 0.8
    arr = min(1.0, a["arr_usd"] / 500_000.0)
    return round(SEGMENT_TIER_FACTOR[a["segment"]] * HEALTH_FACTOR[a["health"]] * urgency * (0.3 + 0.7 * arr), 4)


def pick(a: dict) -> list[dict[str, Any]]:
    seen, out = set(), []
    for drv in a["risk_drivers"]:
        for c in INTERVENTIONS[drv]:
            if a["segment"] in c["applicable_segments"] and c["action"] not in seen:
                seen.add(c["action"])
                out.append({"driver": drv, "action": c["action"], "owner": c["owner"], "sla_days": c["sla_days"]})
    return out


def flags(a: dict, ivs: list) -> list[dict[str, str]]:
    f = []
    q = f"{a['name']} ({a['id']})"
    if a["health"] == "red" and a["days_to_renewal"] <= 30:
        f.append({"finding": f"{q}: health=red with days_to_renewal={a['days_to_renewal']} (rule: red and <=30 days)",
                  "fix": "Take it to this week's save room; CCO or CRO calls the sponsor within 3 business days."})
    if a.get("last_touch_days_ago") is not None and a["last_touch_days_ago"] > 60:
        f.append({"finding": f"{q}: last_touch_days_ago={a['last_touch_days_ago']} (rule: >60 days)",
                  "fix": "Book a call with the sponsor this week and log it; set a 30-day touch cadence."})
    if a["segment"] == "enterprise" and a.get("exec_sponsor_engaged") is False:
        f.append({"finding": f"{q}: enterprise account with exec_sponsor_engaged=false",
                  "fix": "Assign an executive sponsor and schedule an exec-to-exec call within 14 days."})
    if a.get("support_open_p1"):
        f.append({"finding": f"{q}: support_open_p1={a['support_open_p1']} (rule: any open P1)",
                  "fix": "Escalate the open P1 to the support lead and give the customer a dated update."})
    if not ivs:
        f.append({"finding": f"{q}: no catalog intervention for drivers {a['risk_drivers']} in segment '{a['segment']}'",
                  "fix": "Run an executive review of this account and write a custom save plan."})
    return f


def plan(raw: dict) -> dict[str, Any]:
    accts = raw.get("accounts")
    if not isinstance(accts, list) or not accts:
        raise BadInput("expected a non-empty 'accounts' list")
    out = []
    for i, r in enumerate(accts):
        if not isinstance(r, dict):
            raise BadInput(f"accounts[{i}] must be an object")
        a = {"id": str(need(r, "id", i)), "name": str(need(r, "name", i))}
        seg = str(need(r, "segment", i)).lower()
        if seg not in SEGMENTS:
            raise BadInput(f"accounts[{i}].segment {r['segment']!r} must be one of {', '.join(SEGMENTS)}")
        h = str(need(r, "health", i)).lower()
        if h not in HEALTHS:
            raise BadInput(f"accounts[{i}].health {r['health']!r} must be one of {', '.join(HEALTHS)}")
        drv = need(r, "risk_drivers", i)
        if not isinstance(drv, list) or not drv:
            raise BadInput(f"accounts[{i}].risk_drivers must be a non-empty list")
        for d in drv:
            if d not in INTERVENTIONS:
                raise BadInput(f"accounts[{i}].risk_drivers has unknown driver {d!r}; known: {', '.join(INTERVENTIONS)}")
        a.update(segment=seg, health=h, risk_drivers=list(drv),
                 arr_usd=to_num(need(r, "arr_usd", i), f"accounts[{i}].arr_usd"),
                 days_to_renewal=int(to_num(need(r, "days_to_renewal", i), f"accounts[{i}].days_to_renewal")))
        if r.get("last_touch_days_ago") is not None:
            a["last_touch_days_ago"] = int(to_num(r["last_touch_days_ago"], f"accounts[{i}].last_touch_days_ago"))
        if r.get("exec_sponsor_engaged") is not None:
            if not isinstance(r["exec_sponsor_engaged"], bool):
                raise BadInput(f"accounts[{i}].exec_sponsor_engaged must be true or false")
            a["exec_sponsor_engaged"] = r["exec_sponsor_engaged"]
        if r.get("support_open_p1") is not None:
            a["support_open_p1"] = int(to_num(r["support_open_p1"], f"accounts[{i}].support_open_p1"))
        rec, notes = recoverability(a)
        a["recoverability"] = round(rec, 2)
        a["priority_score"] = priority(a)
        a["interventions"] = pick(a)
        a["flags"] = flags(a, a["interventions"])
        a["notes"] = notes
        out.append(a)
    out.sort(key=lambda x: x["priority_score"], reverse=True)
    nflags = sum(len(a["flags"]) for a in out)
    nxt = []
    for a in out:
        if a["interventions"] and len(nxt) < 3:
            iv = a["interventions"][0]
            nxt.append(f"{a['name']}: {iv['action']} (owner {iv['owner']}, within {iv['sla_days']} days)")
    return {"as_of": raw.get("as_of", ""), "accounts_read": len(out),
            "total_arr_at_risk_usd": sum(a["arr_usd"] for a in out),
            "score_note": "priority_score is an internal heuristic used for ranking only",
            "verdict": "PASS: no account needs escalation" if not nflags else f"FIX {nflags} flags across {sum(1 for a in out if a['flags'])} accounts",
            "accounts": out, "next_actions": nxt}


def render_text(r: dict) -> str:
    L = [f"# Churn intervention plan {r['as_of']}".rstrip(),
         f"Read {r['accounts_read']} accounts; ARR at risk ${r['total_arr_at_risk_usd']:,.0f}.", "",
         "| Rank | Account | Segment | ARR | Health | Renewal | Priority (heuristic) | Recoverability |",
         "|---|---|---|---|---|---|---|---|"]
    for i, a in enumerate(r["accounts"], 1):
        L.append(f"| {i} | {a['name']} | {a['segment']} | ${a['arr_usd']:,.0f} | {a['health']} | {a['days_to_renewal']}d | {a['priority_score']:.3f} | {a['recoverability']:.2f} |")
    L.append("")
    for a in r["accounts"]:
        L.append(f"## {a['name']} ({a['id']}) drivers: {', '.join(a['risk_drivers'])}")
        for iv in a["interventions"]:
            L.append(f"- ({iv['driver']}) {iv['action']}; owner {iv['owner']}; SLA {iv['sla_days']} days")
        for f in a["flags"]:
            L.append(f"- FLAG {f['finding']}. Fix: {f['fix']}")
        for n in a["notes"]:
            L.append(f"- note: {n}")
        L.append("")
    L += ["## Next actions"] + [f"{i}. {x}" for i, x in enumerate(r["next_actions"], 1)]
    L += ["", r["verdict"]]
    return "\n".join(L)


def main() -> int:
    p = argparse.ArgumentParser(description="Rank at-risk accounts and match interventions.")
    p.add_argument("input_pos", nargs="?", metavar="INPUT", help="JSON file (or - for stdin)")
    p.add_argument("--input", dest="input_opt", help="JSON file (or - for stdin)")
    p.add_argument("--format", choices=["text", "json", "markdown"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write result to this file")
    a = p.parse_args()
    src = a.input_opt or a.input_pos
    if not src:
        print("error: no input given (pass a JSON file or --input -)", file=sys.stderr)
        return 2
    try:
        text = sys.stdin.read() if src == "-" else Path(src).read_text(encoding="utf-8")
        raw = json.loads(text)
        if not isinstance(raw, dict):
            raise BadInput("top level must be a JSON object with an 'accounts' list")
        r = plan(raw)
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read input: {e}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as e:
        print(f"error: invalid JSON: {e}", file=sys.stderr)
        return 2
    except BadInput as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out = json.dumps(r, indent=2) if (a.json or a.format == "json") else render_text(r)
    if a.output:
        Path(a.output).write_text(out, encoding="utf-8")
    else:
        print(out)
    return 1 if any(x["flags"] for x in r["accounts"]) else 0


if __name__ == "__main__":
    sys.exit(main())
