#!/usr/bin/env python3
"""
regulatory_calendar_generator.py - date-ordered regulatory calendar from the items you supply.

The tool knows no regime or deadline of its own: every date comes from the input.
Items with a bad date, no owner, or no action are reported, not defaulted.

Exit codes: 0 no findings, 1 findings, 2 unusable input.

Usage:
    python3 scripts/regulatory_calendar_generator.py assets/sample_regulatory.json
    python3 scripts/regulatory_calendar_generator.py --input items.json --horizon-days 180 --format json

Input: {"as_of": "YYYY-MM-DD", "org_name": "...", "items": [{"id", "regime", "jurisdiction",
  "item_type" (filing|notification_window|renewal|effective_date|audit|internal_deadline|examination),
  "title", "date": "YYYY-MM-DD", "owner", "action_required", "criticality" (low|medium|high|critical),
  "recurring": bool, "recurrence_months": int, "notes"}]}
"""
from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta
from typing import Any

from gc_common import (InputError, add_common_args, finding, finish, load_object, next_actions,
                       parse_date, render_findings, resolve_args, resolve_as_of)

VALID_TYPES = {"filing", "notification_window", "renewal", "effective_date", "audit",
               "internal_deadline", "examination"}
CRITS = ("low", "medium", "high", "critical")
IMMINENT_DAYS = 14   # internal heuristic urgency cut-offs


def urgency_for(days: int, crit: str) -> str:
    if days < 0:
        return "overdue"
    if days <= IMMINENT_DAYS:
        return "imminent"
    if days <= 60:
        return "imminent" if crit == "critical" else "near-term"
    if days <= 180:
        return "near-term" if crit in ("high", "critical") else "mid-term"
    return "long-term"


def add_months(d: date, months: int) -> date:
    m = d.month - 1 + months
    y, m = d.year + m // 12, m % 12 + 1
    for day in (d.day, 28):
        try:
            return d.replace(year=y, month=m, day=day)
        except ValueError:
            continue
    return d


def occurrences(item: dict[str, Any], d: date, today: date, horizon: date) -> list[date]:
    months = item.get("recurrence_months")
    if item.get("recurring") is not True or not isinstance(months, int) or isinstance(months, bool) or months <= 0:
        return [d]
    out, cur, n = [], d, 0
    while cur <= horizon and n < 120:
        if cur >= today - timedelta(days=30):
            out.append(cur)
        n += 1
        cur = add_months(d, months * n)
    return out


def build(data: dict[str, Any], horizon_days: int) -> dict[str, Any]:
    notes: list[str] = []
    today = resolve_as_of(data, notes)
    horizon = today + timedelta(days=horizon_days)
    findings: list[dict[str, str]] = []
    unparsed: list[dict[str, str]] = []
    cal: list[dict[str, Any]] = []
    for i, it in enumerate(data["items"], 1):
        iid = str(it.get("id") or f"row {i}")
        title = str(it.get("title") or "").strip()
        d = parse_date(it.get("date"))
        if d is None:
            why = f"date={it.get('date')!r}"
            unparsed.append({"id": iid, "reason": why})
            findings.append(finding("date missing or not YYYY-MM-DD", f"{iid} {title}: {why}",
                                    "every item needs a date", f"enter the real date for {iid} (YYYY-MM-DD)",
                                    "high", iid))
            continue
        crit = str(it.get("criticality") or "").lower()
        if crit not in CRITS:
            findings.append(finding("criticality missing or invalid", f"{iid}: criticality={it.get('criticality')!r}",
                                    "one of low|medium|high|critical; treated as medium",
                                    f"set criticality on {iid}", "low", iid))
            crit = "medium"
        itype = str(it.get("item_type") or "").lower()
        if itype not in VALID_TYPES:
            findings.append(finding("item_type missing or invalid", f"{iid}: item_type={it.get('item_type')!r}",
                                    "one of " + "|".join(sorted(VALID_TYPES)),
                                    f"set item_type on {iid}", "low", iid))
            itype = "unspecified"
        owner = str(it.get("owner") or "").strip()
        action = str(it.get("action_required") or "").strip()
        for occ in occurrences(it, d, today, horizon):
            days = (occ - today).days
            urg = urgency_for(days, crit)
            row = {"id": iid, "regime": str(it.get("regime") or ""), "jurisdiction": str(it.get("jurisdiction") or ""),
                   "item_type": itype, "title": title, "date": occ.isoformat(), "days_until": days,
                   "owner": owner or None, "action_required": action or None, "criticality": crit,
                   "urgency": urg, "notes": str(it.get("notes") or "")}
            cal.append(row)
            q = f"{iid} \"{title}\" ({row['regime']}): due {occ.isoformat()}, {days}d"
            if days < 0:
                findings.append(finding("overdue", q, "date before as_of",
                                        f"ask {owner or 'the owner'} for status on {iid}; if missed, take counsel's advice on "
                                        f"late filing or notification today, then record the outcome or remove the item",
                                        "critical", iid))
            elif days <= horizon_days and urg == "imminent":
                findings.append(finding("imminent deadline", q,
                                        f"within {IMMINENT_DAYS} days, or critical within 60 (internal heuristic)",
                                        f"confirm {owner or 'an owner'} is on {iid} this week: "
                                        f"{action or 'define the action_required'}", "high", iid))
            if days <= horizon_days:
                if not owner:
                    findings.append(finding("no owner", q, "every in-horizon item needs a named owner",
                                            f"assign an owner to {iid}", "high", iid))
                if not action:
                    findings.append(finding("no action_required", q, "every in-horizon item needs an action",
                                            f"state what must be done for {iid} (file, notify, renew, assess)",
                                            "medium", iid))
    cal.sort(key=lambda r: r["days_until"])
    by_regime: dict[str, int] = {}
    for r in cal:
        by_regime[r["regime"] or "(none)"] = by_regime.get(r["regime"] or "(none)", 0) + 1
    # de-duplicate findings (recurring expansion can repeat owner/action findings)
    seen, uniq = set(), []
    for f in findings:
        k = (f["rule"], f["quote"])
        if k not in seen:
            seen.add(k)
            uniq.append(f)
    return {"as_of": today.isoformat(), "notes": notes, "org_name": str(data.get("org_name", "")),
            "horizon_days": horizon_days,
            "read": {"items_in_file": len(data["items"]), "dated_rows": len(cal), "unparsed": unparsed},
            "by_regime": by_regime, "findings": uniq, "next_actions": next_actions(uniq),
            "overdue": [r for r in cal if r["days_until"] < 0],
            "calendar": [r for r in cal if r["days_until"] <= horizon_days]}


def render_text(rep: dict[str, Any]) -> str:
    f = rep["findings"]
    L = [f"Regulatory calendar - {rep['org_name'] or '(unnamed)'} (as of {rep['as_of']}, horizon {rep['horizon_days']}d)",
         *[f"Note: {n}" for n in rep["notes"]],
         f"Read: {rep['read']['dated_rows']} dated row(s) from {rep['read']['items_in_file']} item(s); "
         f"{len(rep['read']['unparsed'])} without a usable date; overdue {len(rep['overdue'])}",
         "Only the regimes and dates you supplied are covered.",
         f"VERDICT: {'FIX ' + str(len(f)) + ' issue(s)' if f else 'PASS: no findings'}", ""]
    if f:
        L += ["Findings", *render_findings(f), ""]
        L += ["Next actions"] + [f"{i}. {a}" for i, a in enumerate(rep["next_actions"], 1)] + [""]
    L += ["Calendar", "", "| Days | Date | Urgency | Regime | Item | Owner | Action |", "|---|---|---|---|---|---|---|"]
    for r in rep["calendar"]:
        L.append(f"| {r['days_until']} | {r['date']} | {r['urgency']} | {r['regime']} | {r['title']} | "
                 f"{r['owner'] or 'UNASSIGNED'} | {r['action_required'] or 'NONE STATED'} |")
    return "\n".join(L)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_common_args(p, "JSON file with an 'items' array")
    p.add_argument("--horizon-days", type=int, default=365, help="include items due within N days (default 365)")
    args = p.parse_args()
    path, fmt = resolve_args(args)
    try:
        if not path:
            raise InputError("no input given (pass a JSON file or --input FILE)")
        rep = build(load_object(path, "items"), args.horizon_days)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if rep["read"]["dated_rows"] == 0:
        print("error: no item has a usable YYYY-MM-DD date", file=sys.stderr)
        return 2
    return finish(fmt, rep, render_text(rep), args.output)


if __name__ == "__main__":
    sys.exit(main())
