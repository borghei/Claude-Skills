#!/usr/bin/env python3
"""Due Diligence Tracker: audit an M&A due-diligence tracker file across 8 domains.

Commands:
  report FILE   judge the tracker: red flags, open Priority-1 items, uncovered domains
  list FILE     list items (filter by --domain / --priority)
  init          write a standard 25-item tracker (--store FILE, or stdout without it)
  add / update  edit a tracker file (--store FILE is required; nothing is written elsewhere)

Exit codes: 0 clean, 1 findings, 2 unusable input.
"""
import argparse
import json
import os
import sys
from datetime import datetime

DOMAINS = {
    "financial": "CFO", "technical": "CTO", "legal": "Legal Counsel", "people": "CHRO",
    "market": "CEO/CPO", "customers": "CRO/CPO", "product": "CPO", "security": "CISO",
}
PRIORITIES = {1: "Deal-breaker (Week 1-2)", 2: "Valuation impact (Week 2-4)",
              3: "Integration planning (Week 3-6)", 4: "Post-close optimization (Week 4-8)"}
STATUSES = ["not-started", "in-progress", "complete", "red-flag", "clear"]
DONE = ("complete", "clear")

STANDARD_ITEMS = [
    ("financial", "Revenue recognition verification", 1), ("financial", "Customer concentration analysis", 1),
    ("financial", "Cash position and burn rate verification", 1), ("financial", "Liability inventory (known and contingent)", 1),
    ("financial", "Cohort retention analysis", 2), ("technical", "Code quality and architecture review", 2),
    ("technical", "Tech debt assessment", 2), ("technical", "Security posture evaluation", 1),
    ("technical", "CI/CD and deployment practices", 3), ("legal", "IP ownership verification", 1),
    ("legal", "Pending litigation review", 1), ("legal", "Contract assignability assessment", 2),
    ("legal", "Employee agreement review", 2), ("people", "Key person risk assessment", 1),
    ("people", "Culture compatibility evaluation", 3), ("people", "Retention plan for critical talent", 2),
    ("people", "Org structure and compensation review", 3), ("market", "Market position assessment", 2),
    ("market", "Competitive landscape analysis", 2), ("customers", "Churn rate and NPS verification", 2),
    ("customers", "Contract terms review", 2), ("product", "PMF evidence review", 2),
    ("product", "Roadmap alignment assessment", 3), ("security", "Compliance certification status", 2),
    ("security", "Incident history review", 2),
]


class Bad(Exception):
    pass


def today():
    return datetime.now().strftime("%Y-%m-%d")


def load(path):
    if not os.path.isfile(path):
        raise Bad(f"file not found: {path}")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (ValueError, OSError) as e:
        raise Bad(f"{path} is not valid JSON ({e})")
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise Bad(f"{path}: expected an object with an 'items' list")
    if not data["items"]:
        raise Bad(f"{path}: 'items' is empty, nothing to audit (run: init --store {path})")
    for n, it in enumerate(data["items"], 1):
        if not isinstance(it, dict):
            raise Bad(f"{path}: item {n} is not an object")
        if it.get("domain") not in DOMAINS:
            raise Bad(f"{path}: item {n} has domain {it.get('domain')!r}; use one of {', '.join(DOMAINS)}")
        if not it.get("item"):
            raise Bad(f"{path}: item {n} has no 'item' text")
        if it.get("priority") not in PRIORITIES:
            raise Bad(f"{path}: item {n} ('{it['item']}') has priority {it.get('priority')!r}; use 1-4")
        if it.get("status", "not-started") not in STATUSES:
            raise Bad(f"{path}: item {n} ('{it['item']}') has status {it.get('status')!r}; use {', '.join(STATUSES)}")
    return data


def load_or_new(path):
    if os.path.exists(path):
        return load(path) if os.path.getsize(path) else {"items": []}
    return {"deal_name": "", "items": [], "next_id": 1, "created": today()}


def save(data, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def next_id(data):
    return max([i.get("id", 0) for i in data["items"]] + [0]) + 1


def add_item(data, domain, item, priority, assignee="", notes=""):
    it = {"id": next_id(data), "domain": domain, "item": item, "priority": priority,
          "status": "not-started", "assignee": assignee or DOMAINS[domain], "notes": notes,
          "red_flag": False, "created": today(), "updated": today()}
    data["items"].append(it)
    return it


def analyse(data):
    items = data["items"]
    done = lambda i: i.get("status", "not-started") in DONE
    flagged = lambda i: bool(i.get("red_flag")) or i.get("status") == "red-flag"
    findings = []
    for i in items:
        if flagged(i):
            note = f" (notes: {i['notes']})" if i.get("notes") else ""
            sev = "deal-breaker" if i["priority"] == 1 else "non-deal-breaker"
            findings.append({
                "rule": "red-flag", "item_id": i.get("id"), "domain": i["domain"], "priority": i["priority"],
                "quote": f"{i['item']}{note}",
                "detail": f"red flag on a P{i['priority']} item ({sev})",
                "fix": ("Escalate to the deal lead now; quantify the exposure and either price it in "
                        "(price cut, escrow, indemnity) or stop the deal." if i["priority"] == 1 else
                        "Quantify the exposure and carry it into the price or integration plan."),
            })
        elif i["priority"] == 1 and not done(i):
            findings.append({
                "rule": "p1-open", "item_id": i.get("id"), "domain": i["domain"], "priority": 1,
                "quote": f"{i['item']} [status: {i.get('status', 'not-started')}]",
                "detail": "Priority 1 (deal-breaker, due Week 1-2) is not complete or clear",
                "fix": f"Assign {i.get('assignee') or DOMAINS[i['domain']]} a date inside Week 1-2 and mark it complete or clear once evidence is in.",
            })
    covered = {i["domain"] for i in items}
    for d, owner in DOMAINS.items():
        if d not in covered:
            findings.append({
                "rule": "domain-uncovered", "item_id": None, "domain": d, "priority": None,
                "quote": f"no items for domain '{d}'",
                "detail": "all 8 domains need at least one item (framework in SKILL.md)",
                "fix": f"python3 scripts/due_diligence_tracker.py add --store <file> --domain {d} --item \"<first {d} check>\" --priority 2",
            })
    by_domain = {}
    for d in DOMAINS:
        di = [i for i in items if i["domain"] == d]
        c = len([i for i in di if done(i)])
        by_domain[d] = {"total": len(di), "completed": c, "red_flags": len([i for i in di if flagged(i)])}
    by_priority = {}
    for p, label in PRIORITIES.items():
        pi = [i for i in items if i["priority"] == p]
        by_priority[str(p)] = {"label": label, "total": len(pi), "completed": len([i for i in pi if done(i)])}
    complete = len([i for i in items if done(i)])
    p1_flags = [f for f in findings if f["rule"] == "red-flag" and f["priority"] == 1]
    if p1_flags:
        status = "AT RISK: deal-breaker red flag(s)"
    elif findings:
        status = "NOT CLEAR: open findings"
    else:
        status = "CLEAR"
    order = {"red-flag": 0, "p1-open": 1, "domain-uncovered": 2}
    findings.sort(key=lambda f: (order[f["rule"]], f["priority"] or 9))
    actions = []
    if p1_flags:
        actions.append(f"Resolve or price the {len(p1_flags)} deal-breaker red flag(s) before signing.")
    n_open = len([f for f in findings if f["rule"] == "p1-open"])
    if n_open:
        actions.append(f"Close {n_open} open Priority 1 item(s) inside Week 1-2.")
    n_unc = len([f for f in findings if f["rule"] == "domain-uncovered"])
    if n_unc:
        actions.append(f"Add items for {n_unc} uncovered domain(s).")
    return {
        "verdict": status, "deal_name": data.get("deal_name", ""), "read": {"items": len(items)},
        "completion": f"{complete}/{len(items)} items complete or clear",
        "by_domain": by_domain, "by_priority": by_priority, "findings": findings,
        "next_actions": actions[:3],
    }


def print_report(r):
    print(f"DUE DILIGENCE REPORT" + (f": {r['deal_name']}" if r["deal_name"] else ""))
    print(f"Read: {r['read']['items']} items. Completion: {r['completion']}")
    for d, v in r["by_domain"].items():
        if v["total"]:
            print(f"  {d:<10s} {v['completed']}/{v['total']} done" + (f", {v['red_flags']} red flag(s)" if v["red_flags"] else ""))
    for n, f in enumerate(r["findings"], 1):
        print(f"\n{n}. [{f['rule']}] {f['domain']}: {f['quote']}")
        print(f"   Why: {f['detail']}")
        print(f"   Fix: {f['fix']}")
    if r["next_actions"]:
        print("\nNext actions:")
        for n, a in enumerate(r["next_actions"], 1):
            print(f"  {n}. {a}")
    print(f"\n{'PASS' if not r['findings'] else 'FIX ' + str(len(r['findings'])) + ' issue(s)'}: {r['verdict']}")


def fmt(args):
    return "json" if getattr(args, "json", False) else args.format


def main():
    ap = argparse.ArgumentParser(description="Audit an M&A due-diligence tracker file. Exit 0 clean, 1 findings, 2 unusable input.")
    sub = ap.add_subparsers(dest="command")

    def common(p, store=False):
        p.add_argument("--format", choices=["text", "json"], default="text")
        p.add_argument("--json", action="store_true", help="alias for --format json")
        if store:
            p.add_argument("--store", help="tracker JSON file")

    r = sub.add_parser("report", help="judge a tracker file")
    r.add_argument("file", nargs="?"); common(r, True)
    l = sub.add_parser("list", help="list items")
    l.add_argument("file", nargs="?"); l.add_argument("--domain", choices=list(DOMAINS)); l.add_argument("--priority", type=int, choices=[1, 2, 3, 4]); common(l, True)
    i = sub.add_parser("init", help="write a standard tracker")
    i.add_argument("--deal-name", required=True); common(i, True)
    a = sub.add_parser("add", help="add an item")
    a.add_argument("--domain", required=True, choices=list(DOMAINS)); a.add_argument("--item", required=True)
    a.add_argument("--priority", type=int, required=True, choices=[1, 2, 3, 4])
    a.add_argument("--assignee", default=""); a.add_argument("--notes", default=""); common(a, True)
    u = sub.add_parser("update", help="update an item")
    u.add_argument("--id", type=int, required=True); u.add_argument("--status", choices=STATUSES)
    u.add_argument("--red-flag", action="store_true"); u.add_argument("--notes", default=""); common(u, True)
    args = ap.parse_args()
    if not args.command:
        ap.print_help()
        return 2
    try:
        path = getattr(args, "file", None) or args.store
        if args.command in ("add", "update") and not args.store:
            raise Bad(f"{args.command} needs --store FILE (the tracker to edit)")
        if args.command in ("report", "list") and not path:
            raise Bad(f"{args.command} needs a tracker file: {args.command} FILE")
        if args.command == "init":
            data = {"deal_name": args.deal_name, "items": [], "created": today()}
            for d, it, p in STANDARD_ITEMS:
                add_item(data, d, it, p)
            if args.store:
                save(data, args.store)
                print(f"Initialized '{args.deal_name}' with {len(STANDARD_ITEMS)} items in {args.store}")
            else:
                print(json.dumps(data, indent=2))
            return 0
        if args.command == "add":
            data = load_or_new(args.store)
            data.setdefault("items", [])
            it = add_item(data, args.domain, args.item, args.priority, args.assignee, args.notes)
            save(data, args.store)
            print(json.dumps(it, indent=2) if fmt(args) == "json" else f"Added #{it['id']} [{args.domain}] {args.item}")
            return 0
        data = load(path)
        if args.command == "update":
            for it in data["items"]:
                if it.get("id") == args.id:
                    if args.status:
                        it["status"] = args.status
                    if args.red_flag:
                        it["red_flag"] = True
                        it["status"] = "red-flag"
                    if args.notes:
                        it["notes"] = args.notes
                    it["updated"] = today()
                    save(data, args.store)
                    print(json.dumps(it, indent=2) if fmt(args) == "json" else f"Updated #{it['id']}: {it['status']}")
                    return 0
            raise Bad(f"item #{args.id} not found in {args.store}")
        if args.command == "list":
            items = [x for x in data["items"] if (not args.domain or x["domain"] == args.domain) and (not args.priority or x["priority"] == args.priority)]
            if fmt(args) == "json":
                print(json.dumps(items, indent=2))
            else:
                for x in items:
                    print(f"  {'[!]' if x.get('red_flag') else '   '} #{x.get('id', '?')} P{x['priority']} [{x['domain']}] {x.get('status', 'not-started')}: {x['item']}")
                print(f"Read {len(data['items'])} items, showing {len(items)}.")
            return 0
        rep = analyse(data)
        if fmt(args) == "json":
            print(json.dumps(rep, indent=2))
        else:
            print_report(rep)
        return 1 if rep["findings"] else 0
    except Bad as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
