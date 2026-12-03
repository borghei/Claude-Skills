#!/usr/bin/env python3
"""Contract Comparison Analyzer.

Compare two contract versions (JSON: {"metadata": {"version": ..}, "clauses": {..}}) and flag
changes to the clauses that shift risk. The risk list is an internal heuristic, not legal advice.

Exit codes: 0 no risk-bearing change, 1 risk flags to review, 2 unusable input.
"""
import argparse
import json
import sys

KEY = {"parties", "scope_of_work", "deliverables", "acceptance_criteria", "payment_terms", "payment_schedule",
       "ip_assignment", "pre_existing_ip", "confidentiality", "confidentiality_term", "liability_cap",
       "termination_for_cause", "termination_for_convenience", "notice_period", "governing_law",
       "dispute_resolution", "force_majeure", "change_order", "warranties", "indemnification", "non_compete",
       "non_solicitation", "dpa", "insurance"}

# clause -> question to settle when it changes
ASK = {
    "liability_cap": "Is the new cap still at least the fees at stake? Counter with the old wording or a cap of 1x fees paid.",
    "indemnification": "Who now carries third-party claims? Restore mutual indemnity or cap it under the liability cap.",
    "termination_for_convenience": "Check notice length and what is paid on exit; ask for 30 days' notice plus payment for work done.",
    "ip_assignment": "Confirm who owns the deliverables and when ownership passes; tie transfer to full payment.",
    "non_compete": "Check scope, duration and geography; limit to the engagement term and named competitors.",
    "non_solicitation": "Limit to the engagement term plus 12 months and to people you worked with.",
    "governing_law": "Confirm the new law and forum are acceptable and match where the parties operate.",
    "payment_terms": "Check amounts, due dates and late-payment terms against the version you agreed.",
    "payment_schedule": "Recompute cash flow: does money still arrive before the work it pays for?",
    "acceptance_criteria": "A looser test lets the client reject delivery; keep objective, written criteria.",
    "scope_of_work": "Compare line by line: added scope needs a price or a change order.",
    "confidentiality": "Check term and carve-outs did not narrow in the other side's favour.",
    "warranties": "A longer or broader warranty is extra unpaid liability; price it or limit it.",
    "insurance": "Confirm you carry the newly required cover before signing.",
    "dpa": "Have the data-protection owner review the processing terms.",
}
ADD_FLAG = {"non_compete", "non_solicitation", "indemnification", "warranties", "insurance"}
HIGH = {"liability_cap", "indemnification", "termination_for_convenience", "ip_assignment", "non_compete",
        "governing_law", "payment_terms", "payment_schedule", "acceptance_criteria"}


class OneLineParser(argparse.ArgumentParser):
    def error(self, message):
        print("ERROR: %s" % message, file=sys.stderr)
        sys.exit(2)


class InputError(Exception):
    pass


def short(v):
    s = v if isinstance(v, str) else json.dumps(v, sort_keys=True) if isinstance(v, (dict, list)) else str(v)
    return s if len(s) <= 120 else s[:117] + "..."


def norm(v):
    return " ".join(v.split()) if isinstance(v, str) else v


def load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
    except OSError as e:
        raise InputError("cannot read %s: %s" % (path, e.strerror))
    except ValueError as e:
        raise InputError("invalid JSON in %s: %s" % (path, e))
    if not isinstance(d, dict) or not isinstance(d.get("clauses"), dict) or not d["clauses"]:
        raise InputError('%s: expected {"clauses": {...}} with at least one clause' % path)
    if not set(d["clauses"]) & set(ASK) | set(d["clauses"]) & KEY:
        raise InputError("%s: none of the clause names are recognised (e.g. parties, payment_terms, liability_cap): %s"
                         % (path, ", ".join(list(d["clauses"])[:5])))
    return d


def compare(v1, v2):
    c1, c2 = v1["clauses"], v2["clauses"]
    m1 = v1.get("metadata") if isinstance(v1.get("metadata"), dict) else {}
    m2 = v2.get("metadata") if isinstance(v2.get("metadata"), dict) else {}
    changes, adds, rems, same = [], [], [], 0
    for k in sorted(set(c1) | set(c2)):
        a, b = c1.get(k), c2.get(k)
        if a is None and b is not None:
            adds.append({"clause": k, "new": short(b), "key": k in KEY})
        elif a is not None and b is None:
            rems.append({"clause": k, "old": short(a), "key": k in KEY})
        elif norm(a) != norm(b):
            changes.append({"clause": k, "old": short(a), "new": short(b), "key": k in KEY})
        else:
            same += 1
    flags = []
    for c in changes:
        if c["clause"] in ASK:
            flags.append({"clause": c["clause"], "kind": "changed", "severity": "HIGH" if c["clause"] in HIGH else "MEDIUM",
                          "old": c["old"], "new": c["new"], "rule": "risk-bearing clause changed (internal list)",
                          "fix": ASK[c["clause"]]})
    for r in rems:
        if r["key"]:
            flags.append({"clause": r["clause"], "kind": "removed", "severity": "HIGH", "old": r["old"], "new": "(removed)",
                          "rule": "key clause removed (internal list)",
                          "fix": "Ask for '%s' to be restored, or confirm in writing why it is not needed." % r["clause"]})
    for a in adds:
        if a["clause"] in ADD_FLAG:
            flags.append({"clause": a["clause"], "kind": "added", "severity": "MEDIUM", "old": "(not present)",
                          "new": a["new"], "rule": "new risk-bearing clause (internal list)",
                          "fix": ASK.get(a["clause"], "Review before signing.")})
    flags.sort(key=lambda f: 0 if f["severity"] == "HIGH" else 1)
    acts = []
    if flags:
        acts.append("Resolve the %d HIGH flag(s) first: %s." % (
            sum(f["severity"] == "HIGH" for f in flags), ", ".join(f["clause"] for f in flags if f["severity"] == "HIGH") or "none"))
        if any(f["severity"] == "MEDIUM" for f in flags):
            acts.append("Then review the MEDIUM flag(s): %s." % ", ".join(f["clause"] for f in flags if f["severity"] == "MEDIUM"))
    return {"version_1": m1.get("version", "v1"), "version_2": m2.get("version", "v2"),
            "read": {"clauses_v1": len(c1), "clauses_v2": len(c2)},
            "summary": {"changed": len(changes), "added": len(adds), "removed": len(rems), "unchanged": same,
                        "risk_flags": len(flags)},
            "changes": changes, "additions": adds, "removals": rems, "risk_flags": flags, "next_actions": acts[:3],
            "verdict": "PASS" if not flags else "FIX %d risk flag%s" % (len(flags), "" if len(flags) == 1 else "s")}


def text_out(r):
    s, rd = r["summary"], r["read"]
    L = ["Contract comparison: %s vs %s" % (r["version_1"], r["version_2"]),
         "Read: %d clauses in v1, %d in v2" % (rd["clauses_v1"], rd["clauses_v2"]),
         "Changed %d, added %d, removed %d, unchanged %d" % (s["changed"], s["added"], s["removed"], s["unchanged"]), ""]
    for c in r["changes"]:
        L += ["~ %s%s" % (c["clause"], " [KEY]" if c["key"] else ""), "    old: %s" % c["old"], "    new: %s" % c["new"]]
    for a in r["additions"]:
        L.append("+ %s: %s" % (a["clause"], a["new"]))
    for x in r["removals"]:
        L.append("- %s: %s" % (x["clause"], x["old"]))
    if r["risk_flags"]:
        L.append("\nRisk flags:")
        for f in r["risk_flags"]:
            L += ["[%s] %s %s: %s -> %s" % (f["severity"], f["clause"], f["kind"], f["old"], f["new"]), "  Fix: " + f["fix"]]
    if r["next_actions"]:
        L.append("\nNext actions:")
        L += ["  %d. %s" % (i, a) for i, a in enumerate(r["next_actions"], 1)]
    L.append("\n" + r["verdict"])
    return "\n".join(L)


def main(argv=None):
    p = OneLineParser(description="Compare two contract versions and flag risk-bearing changes.")
    p.add_argument("file_v1", help="JSON file, first version")
    p.add_argument("file_v2", help="JSON file, second version")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args(argv)
    try:
        r = compare(load(a.file_v1), load(a.file_v2))
    except InputError as e:
        print("ERROR: %s" % e, file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else text_out(r))
    return 1 if r["risk_flags"] else 0


if __name__ == "__main__":
    sys.exit(main())
