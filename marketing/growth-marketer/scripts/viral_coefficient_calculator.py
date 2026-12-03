#!/usr/bin/env python3
"""Viral Coefficient Calculator - K-factor from real referral counts, with a cohort forecast.

K = (invites sent / users) x (converted invites / invites sent). The forecast uses a cohort
model: each cycle, the users acquired in the previous cycle send invites. It ignores churn.

Exit codes: 0 K at or above the target, 1 K below target (findings), 2 unusable input.

Usage:
    python3 viral_coefficient_calculator.py referral.json
    python3 viral_coefficient_calculator.py --users 2000 --invites 5000 --conversions 800 --cycle-days 7
"""
import argparse
import math
import json
import sys

# Heuristic bands of this tool (not an external benchmark): used only to label K.
DEFAULT_TARGET = 0.5


def analyze(users, invites, conversions, cycle_days, target):
    ipu = invites / users
    conv = conversions / invites if invites else 0.0
    k = ipu * conv
    res = {"inputs": {"users": users, "invites": invites, "conversions": conversions,
                      "cycle_days": cycle_days, "target_k": target},
           "metrics": {"k_factor": round(k, 3), "invites_per_user": round(ipu, 3),
                       "invite_conversion_rate": round(conv, 4),
                       "branching_factor": round(1 / (1 - k), 2) if k < 1 else None}}
    findings = []
    if k < target:
        need_ipu = target / conv if conv else None
        need_conv = target / ipu if ipu else None
        parts = []
        if need_ipu:
            parts.append(f"raise invites per user from {ipu:.2f} to {need_ipu:.2f} at the current {conv:.1%} conversion")
        if need_conv and need_conv <= 1:
            parts.append(f"or raise invite conversion from {conv:.1%} to {need_conv:.1%} at the current {ipu:.2f} invites per user")
        findings.append({"rule": f"K below target {target} (target is a heuristic; amplification only)",
                         "quote": f"K={k:.3f} = {ipu:.2f} invites/user x {conv:.1%} conversion "
                                  f"({invites} invites, {conversions} converted, {users} users)",
                         "fix": "To reach K=%s: %s." % (target, "; ".join(parts) or "no invites converted yet: fix the invite flow before modelling")})
    if cycle_days:
        cohort, rows, total = float(users), [], float(users)
        milestones, last_mo = {}, 0
        for c in range(1, 121):
            cohort *= k
            total += cohort
            for m in (2, 5, 10):
                if m not in milestones and total >= users * m:
                    milestones[m] = c * cycle_days
            mo = int(c * cycle_days // 30)
            if mo > last_mo and mo <= 12:
                rows.append({"month": mo, "total_users": int(total), "new_in_cycle": int(cohort)})
                last_mo = mo
        res["forecast"] = rows
        res["milestones_days"] = {f"{m}x": milestones.get(m) for m in (2, 5, 10)}
        res["forecast_note"] = "Cohort model, no churn, no paid acquisition; seed = all current users invite once."
        if k < 1:
            res["forecast_ceiling"] = int(users * 1 / (1 - k))
    else:
        res["forecast"] = None
        res["forecast_note"] = "cycle_days not provided: forecast skipped (not defaulted)."
    res["findings"] = findings
    res["next_actions"] = ([f["fix"] for f in findings] + ["Instrument invite -> signup per channel to confirm conversion."])[:3]
    res["verdict"] = "PASS" if not findings else f"FIX {len(findings)} issues"
    return res


def render(r):
    m = r["metrics"]
    out = ["VIRAL COEFFICIENT",
           f"Read: {r['inputs']['users']} users, {r['inputs']['invites']} invites, {r['inputs']['conversions']} conversions",
           f"K-factor {m['k_factor']} = {m['invites_per_user']} invites/user x {m['invite_conversion_rate']:.1%} conversion"]
    if r.get("forecast"):
        out.append(r["forecast_note"])
        out += [f"  month {f['month']:>3}: {f['total_users']:>10,} users" for f in r["forecast"]]
        out.append("  milestones (days): " + ", ".join(f"{k}={v or 'never in 120 cycles'}" for k, v in r["milestones_days"].items()))
        if "forecast_ceiling" in r:
            out.append(f"  ceiling without new seeding: {r['forecast_ceiling']:,}")
    else:
        out.append(r["forecast_note"])
    for f in r["findings"]:
        out.append(f"Finding: {f['rule']}\n  input: {f['quote']}\n  fix: {f['fix']}")
    out.append("Next actions:")
    out += [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    out.append(r["verdict"])
    return "\n".join(out)


class _OneLineParser(argparse.ArgumentParser):
    def error(self, message):
        print(f"Error: {message}", file=sys.stderr)
        sys.exit(2)


def main():
    p = _OneLineParser(description="Compute K-factor from referral data")
    p.add_argument("input", nargs="?", help="JSON file: users, invites, conversions[, cycle_days]")
    p.add_argument("--input", dest="input_opt")
    p.add_argument("--users", type=int, help="users who could invite")
    p.add_argument("--invites", type=int, help="invites sent")
    p.add_argument("--conversions", type=int, help="invites that converted")
    p.add_argument("--cycle-days", type=float, help="days per viral cycle (omit to skip forecast)")
    p.add_argument("--target-k", type=float, default=DEFAULT_TARGET, help=f"K to compare against (default {DEFAULT_TARGET}, heuristic)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_const", const="json", dest="format")
    a = p.parse_args()
    d = {"users": a.users, "invites": a.invites, "conversions": a.conversions, "cycle_days": a.cycle_days}
    path = a.input_opt or a.input
    if path:
        try:
            if path == "-":
                raw = json.load(sys.stdin)
            else:
                with open(path, encoding="utf-8") as fh:
                    raw = json.load(fh)
        except (OSError, ValueError, UnicodeDecodeError) as e:
            print(f"Error: cannot read {path} as JSON: {e}", file=sys.stderr)
            return 2
        if not isinstance(raw, dict):
            print("Error: JSON must be an object", file=sys.stderr)
            return 2
        for k in d:
            if raw.get(k) is not None:
                d[k] = raw[k]
    missing = [k for k in ("users", "invites", "conversions") if d[k] is None]
    if missing:
        print("Error: missing " + ", ".join(missing) + " (give a JSON file or --users --invites --conversions)", file=sys.stderr)
        return 2
    for k in ("users", "invites", "conversions"):
        if isinstance(d[k], bool) or not isinstance(d[k], (int, float)) or not math.isfinite(d[k]) or d[k] < 0:
            print(f"Error: {k} must be a non-negative number, got {d[k]!r}", file=sys.stderr)
            return 2
    if d["users"] <= 0 or d["conversions"] > d["invites"]:
        print("Error: need users > 0 and conversions <= invites", file=sys.stderr)
        return 2
    cd = d["cycle_days"]
    if cd is not None and (isinstance(cd, bool) or not isinstance(cd, (int, float)) or cd <= 0):
        print("Error: cycle_days must be > 0", file=sys.stderr)
        return 2
    r = analyze(d["users"], d["invites"], d["conversions"], cd, a.target_k)
    print(json.dumps(r, indent=2) if a.format == "json" else render(r))
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
