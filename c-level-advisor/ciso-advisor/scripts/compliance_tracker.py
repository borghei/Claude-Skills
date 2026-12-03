#!/usr/bin/env python3
"""Compliance readiness tracker: implemented vs total controls per framework domain.

Exit codes: 0 every reported domain >= 80% implemented, 1 gaps, 2 unusable input.
Default control counts are tracking-checklist sizes (internal heuristic; ISO 27001:2022
Annex A has 93 controls in 37/8/14/34). Override any domain with "total" in the input.
The 80% line and controls-per-month are internal planning heuristics.
"""
import argparse
import json
import sys

FW = {
    "soc2_type1": ("SOC 2 Type I", {"security": 25, "availability": 8, "processing_integrity": 6, "confidentiality": 7, "privacy": 12}),
    "soc2_type2": ("SOC 2 Type II", {"security": 25, "availability": 8, "processing_integrity": 6, "confidentiality": 7, "privacy": 12}),
    "iso27001": ("ISO 27001:2022", {"organizational": 37, "people": 8, "physical": 14, "technological": 34}),
    "hipaa": ("HIPAA", {"administrative": 18, "physical": 10, "technical": 12, "breach_notification": 5}),
    "gdpr": ("GDPR", {"lawful_basis": 6, "data_rights": 8, "data_protection": 10, "accountability": 7, "transfers": 4}),
}
READY = 80.0


class Bad(Exception):
    pass


def ok(v):
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def load(path):
    try:
        text = open(path, encoding="utf-8").read()
    except (OSError, UnicodeDecodeError) as e:
        raise Bad(f"cannot read {path}: {e}")
    if not text.strip():
        raise Bad(f"{path} is empty")
    try:
        d = json.loads(text)
    except ValueError as e:
        raise Bad(f"{path} is not valid JSON: {e}")
    if not isinstance(d, dict) or not isinstance(d.get("control_status"), dict) or not d["control_status"]:
        raise Bad('expected {"control_status": {"soc2_type1": {"security": {"implemented": 18, "in_progress": 4}}}}')
    return d


def assess(d, targets, per_month):
    targets = targets or d.get("target_frameworks") or list(d["control_status"])
    bad = [t for t in targets if t not in FW]
    if bad:
        raise Bad("unknown framework(s): " + ", ".join(bad) + "; known: " + ", ".join(FW))
    fws, findings, unread = {}, [], []
    for key in targets:
        name, dom = FW[key]
        st = d["control_status"].get(key)
        if not isinstance(st, dict):
            unread.append(f"{key}: no status reported (not scored)")
            continue
        drows, impl_t, tot_t = {}, 0, 0
        for dk, default in dom.items():
            e = st.get(dk)
            if e is None:
                unread.append(f"{key}/{dk}: not reported (not scored)")
                continue
            if not isinstance(e, dict):
                raise Bad(f"{key}/{dk}: expected an object with implemented and in_progress")
            total = e.get("total", default)
            impl, prog = e.get("implemented"), e.get("in_progress", 0)
            if not (ok(total) and total > 0 and ok(impl) and ok(prog)):
                raise Bad(f"{key}/{dk}: implemented, in_progress and total must be non-negative integers (total > 0)")
            if impl + prog > total:
                raise Bad(f"{key}/{dk}: implemented {impl} + in_progress {prog} exceeds total {total}")
            pct = impl / total * 100
            gap = total - impl - prog
            drows[dk] = {"total": total, "implemented": impl, "in_progress": prog, "not_started": gap, "pct": round(pct, 1)}
            impl_t += impl
            tot_t += total
            if pct < READY:
                left = total - impl
                findings.append({"framework": name, "domain": dk, "remaining": left,
                                 "evidence": f"{name}/{dk}: {impl}/{total} implemented ({pct:.0f}%, threshold {READY:.0f}%), {prog} in progress, {gap} not started",
                                 "fix": f"Implement {left} more {dk} controls; at {per_month}/month that is about {-(-left // per_month)} month(s). Start with the {gap} not started." if gap else f"Close the {prog} in-progress {dk} controls."})
        if not drows:
            continue
        r = impl_t / tot_t * 100
        fws[key] = {"name": name, "implemented": impl_t, "total": tot_t, "pct": round(r, 1), "audit_ready": r >= 90, "domains": drows}
    if not fws:
        raise Bad("none of the target frameworks has any reported status")
    findings.sort(key=lambda f: -f["remaining"])
    return {"read": {"frameworks_scored": len(fws), "not_scored": unread, "controls_per_month_assumption": per_month},
            "frameworks": fws, "findings": findings,
            "overlap_note": "Heuristic: SOC 2 and ISO 27001 share much of their control evidence; extend one into the other instead of starting over. No percentage is claimed." if len(fws) > 1 else None}


def render(r):
    out = ["# Compliance readiness", "", f"Read: {r['read']['frameworks_scored']} framework(s)"]
    out += ["  not scored: " + s for s in r["read"]["not_scored"]]
    for fw in r["frameworks"].values():
        out += ["", f"## {fw['name']}: {fw['pct']}% ({fw['implemented']}/{fw['total']}), " + ("audit-ready (>= 90%)" if fw["audit_ready"] else "not audit-ready (needs >= 90%, heuristic)"),
                "", "| Domain | Done | In progress | Not started | % |", "|---|---|---|---|---|"]
        for k, d in fw["domains"].items():
            out.append(f"| {k} | {d['implemented']}/{d['total']} | {d['in_progress']} | {d['not_started']} | {d['pct']}% |")
    if r["overlap_note"]:
        out += ["", r["overlap_note"]]
    f = r["findings"]
    if f:
        out += ["", "## Findings"] + [f"- {x['evidence']}. Fix: {x['fix']}" for x in f]
        out += ["", "## Next actions"] + [f"{i}. {x['fix']}" for i, x in enumerate(f[:3], 1)]
        out += ["", f"FIX {len(f)} domain(s) below {READY:.0f}%"]
    else:
        out += ["", f"PASS: every reported domain is at or above {READY:.0f}%"]
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Track compliance readiness from a JSON file of implemented/in-progress control counts.")
    ap.add_argument("input_pos", nargs="?", help="JSON file (same as --input)")
    ap.add_argument("--input", "-i", help="JSON file with control_status")
    ap.add_argument("--frameworks", "-f", nargs="*", help="limit to these frameworks (default: target_frameworks in the file, else all reported)")
    ap.add_argument("--controls-per-month", type=int, default=5, help="planning assumption for the time-to-close estimate (default 5)")
    ap.add_argument("--list-frameworks", action="store_true")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args(argv)
    if a.list_frameworks:
        for k, (n, dom) in FW.items():
            print(f"{k}: {n} ({sum(dom.values())} tracked controls: " + ", ".join(f"{d} {c}" for d, c in dom.items()) + ")")
        return 0
    path = a.input or a.input_pos
    try:
        if not path:
            raise Bad("no input file given (use --input FILE)")
        if a.controls_per_month < 1:
            raise Bad("--controls-per-month must be at least 1")
        r = assess(load(path), a.frameworks, a.controls_per_month)
    except Bad as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else render(r))
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
