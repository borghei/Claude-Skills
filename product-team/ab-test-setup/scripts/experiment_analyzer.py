#!/usr/bin/env python3
"""A/B experiment analyzer: two-proportion z-test per segment, with data-quality checks.

Input CSV columns: variant, visitors, conversions (required); segment (optional, default "all").
Checks: sample ratio mismatch, normal-approximation validity, multiple-variant correction.

Exit codes: 0 analysed with no data-quality findings, 1 findings, 2 unusable input.

Usage:
    python3 scripts/experiment_analyzer.py assets/sample_results.csv
    python3 scripts/experiment_analyzer.py assets/flawed_results.csv --format json
"""
import argparse
import csv
import json
import math
import sys
from statistics import NormalDist

ND = NormalDist()
SRM_P = 0.001  # heuristic threshold commonly used for sample-ratio-mismatch alarms
MIN_CELL = 10  # normal approximation rule of thumb: expected successes and failures >= 10


class InputError(Exception):
    pass


def load(path):
    try:
        with open(path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            fields = [h.strip().lower() for h in (reader.fieldnames or [])]
            raw = list(reader)
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        raise InputError(f"cannot read {path}: {e}")
    missing = [c for c in ("variant", "visitors", "conversions") if c not in fields]
    if missing:
        raise InputError(f"{path}: missing required column(s) {', '.join(missing)}; header is {fields or 'empty'}")
    rows, seen = [], set()
    for i, r in enumerate(raw, start=2):
        r = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}
        if not any(r.values()):
            continue
        try:
            n, c = int(r["visitors"]), int(r["conversions"])
        except ValueError:
            raise InputError(f"line {i}: visitors/conversions must be whole numbers, got {r['visitors']!r}/{r['conversions']!r}")
        if not r["variant"]:
            raise InputError(f"line {i}: empty variant name")
        if n <= 0 or c < 0 or c > n:
            raise InputError(f"line {i}: need 0 <= conversions <= visitors and visitors > 0, got visitors={n} conversions={c}")
        seg = r.get("segment") or "all"
        if (seg, r["variant"]) in seen:
            raise InputError(f"line {i}: duplicate row for variant {r['variant']!r} in segment {seg!r}; aggregate it first")
        seen.add((seg, r["variant"]))
        rows.append({"variant": r["variant"], "visitors": n, "conversions": c, "segment": seg})
    if not rows:
        raise InputError(f"{path}: no data rows")
    return rows


def ztest(nc, cc, nv, cv, alpha):
    pc, pv = cc / nc, cv / nv
    pp = (cc + cv) / (nc + nv)
    se = math.sqrt(pp * (1 - pp) * (1 / nc + 1 / nv))
    se_d = math.sqrt(pc * (1 - pc) / nc + pv * (1 - pv) / nv)
    z = (pv - pc) / se if se else 0.0
    p = 2 * (1 - ND.cdf(abs(z))) if se else 1.0
    zc = ND.inv_cdf(1 - alpha / 2)
    d = pv - pc
    return {"control_rate": pc, "variant_rate": pv, "absolute_difference": d,
            "relative_lift_pct": (d / pc * 100) if pc > 0 else None, "z": z, "p_value": p,
            "ci_lower": d - zc * se_d, "ci_upper": d + zc * se_d, "ci_level": 1 - alpha}


def srm(groups):
    """Chi-square sample ratio mismatch test against an equal split (2 groups only)."""
    if len(groups) != 2:
        return None
    n = sum(g["visitors"] for g in groups)
    z = (groups[0]["visitors"] - n / 2) / math.sqrt(n / 4)
    return 2 * (1 - ND.cdf(abs(z)))


def analyse(rows, alpha, control_name):
    segs = {}
    for r in rows:
        segs.setdefault(r["segment"], []).append(r)
    out, findings, notes = {}, [], []
    for seg, grp in segs.items():
        names = [g["variant"] for g in grp]
        if control_name:
            if control_name not in names:
                raise InputError(f"--control {control_name!r} not present in segment {seg!r}; variants: {', '.join(names)}")
            ck = control_name
        else:
            ck = next((n for n in names if "control" in n.lower()), names[0])
            if not any("control" in n.lower() for n in names):
                notes.append(f"segment {seg}: no variant named 'control'; treating first row {ck!r} as control (use --control to override)")
        if len(grp) < 2:
            raise InputError(f"segment {seg!r} has only one variant; need control and at least one variant")
        control = next(g for g in grp if g["variant"] == ck)
        others = [g for g in grp if g["variant"] != ck]
        adj = alpha / len(others)
        p = srm([control] + others)
        if p is not None and p < SRM_P:
            findings.append({"rule": "sample-ratio-mismatch", "input": f"{seg}: {control['variant']}={control['visitors']:,} vs {others[0]['variant']}={others[0]['visitors']:,}",
                             "message": f"visitor split is far from 50/50 (p={p:.2g} < {SRM_P}, heuristic alarm level); assignment or tracking is likely broken",
                             "fix": "Do not ship on this result. Audit bucketing, bot filtering and event loss, then rerun."})
        res = []
        for o in others:
            t = ztest(control["visitors"], control["conversions"], o["visitors"], o["conversions"], adj)
            for g in (control, o):
                succ, fail = g["conversions"], g["visitors"] - g["conversions"]
                if succ < MIN_CELL or fail < MIN_CELL:
                    findings.append({"rule": "normal-approximation", "input": f"{seg}/{g['variant']}: {succ} conversions of {g['visitors']:,}",
                                     "message": f"fewer than {MIN_CELL} successes or failures; the z-test p-value is unreliable",
                                     "fix": "Collect more traffic, or use an exact test (Fisher) on these counts."})
                    break
            sig = t["p_value"] < adj
            lift = t["relative_lift_pct"]
            if sig:
                verdict = "WINNER" if t["absolute_difference"] > 0 else "LOSER"
            elif lift is not None and abs(lift) < 2:
                verdict = "FLAT"
            else:
                verdict = "INCONCLUSIVE"
            res.append({"control": control["variant"], "variant": o["variant"], "control_visitors": control["visitors"],
                        "variant_visitors": o["visitors"], "control_conversions": control["conversions"],
                        "variant_conversions": o["conversions"], "alpha_used": adj, **{k: round(v, 6) if isinstance(v, float) else v for k, v in t.items()},
                        "verdict": verdict})
        out[seg] = res
    return out, findings, notes


def recommend(out, findings=()):
    key = "all" if "all" in out else next(iter(out))
    acts = [f["fix"] for f in findings if f["rule"] == "sample-ratio-mismatch"][:1]
    for r in out[key]:
        v = r["verdict"]
        if v == "WINNER":
            acts.append(f"Ship {r['variant']} ({r['relative_lift_pct']:+.2f}% lift, p={r['p_value']:.4f}); confirm no guardrail metric regressed.")
        elif v == "LOSER":
            acts.append(f"Keep {r['control']}; {r['variant']} lost ({r['relative_lift_pct']:+.2f}%, p={r['p_value']:.4f}).")
        elif v == "FLAT":
            acts.append(f"No effect from {r['variant']}; test a bolder change rather than extending.")
        else:
            acts.append(f"{r['variant']} is inconclusive; extend to the planned sample size (sample_size_calculator.py) before deciding. Do not stop on a peek.")
    return acts[:3]


def render(path, rows, alpha, out, findings, notes):
    L = [f"Read {len(rows)} rows from {path}; {len(out)} segment(s); alpha {alpha} (Bonferroni-split across variants)"]
    L += [f"NOTE: {n}" for n in notes]
    for seg, res in out.items():
        L += ["", f"SEGMENT {seg}" + ("  (exploratory: not pre-registered, expect false positives)" if seg != "all" else "")]
        for r in res:
            lift = "n/a" if r["relative_lift_pct"] is None else f"{r['relative_lift_pct']:+.2f}%"
            L += [f"  {r['control']} vs {r['variant']}: {r['verdict']}",
                  f"    control {r['control_rate']:.2%} ({r['control_conversions']:,}/{r['control_visitors']:,})   variant {r['variant_rate']:.2%} ({r['variant_conversions']:,}/{r['variant_visitors']:,})",
                  f"    lift {lift}   p={r['p_value']:.4f} (needs < {r['alpha_used']:.4f})   {r['ci_level']:.1%} CI of difference [{r['ci_lower']:+.4f}, {r['ci_upper']:+.4f}]"]
    for f in findings:
        L += ["", f"FINDING [{f['rule']}] {f['input']}: {f['message']}", f"  Fix: {f['fix']}"]
    L += ["", "NEXT:"] + [f"  {i}. {a}" for i, a in enumerate(recommend(out, findings), 1)]
    L += ["", f"FIX {len(findings)} data-quality issue(s)" if findings else "PASS: no data-quality issues"]
    return "\n".join(L)


def main(argv=None):
    p = argparse.ArgumentParser(description="Analyse A/B results from a CSV (variant, visitors, conversions[, segment]).",
                                epilog="Exit codes: 0 clean, 1 data-quality findings, 2 unusable input.")
    p.add_argument("input", help="CSV file with experiment results")
    p.add_argument("--alpha", "-a", type=float, default=0.05, help="significance level (default 0.05)")
    p.add_argument("--control", help="name of the control variant (default: first variant containing 'control')")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args(argv)
    fmt = "json" if a.json else a.format
    try:
        if not 0 < a.alpha < 1:
            raise InputError("--alpha must be between 0 and 1 exclusive")
        rows = load(a.input)
        out, findings, notes = analyse(rows, a.alpha, a.control)
    except InputError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    if fmt == "json":
        print(json.dumps({"verdict": "FIX" if findings else "PASS", "rows_read": len(rows), "alpha": a.alpha, "notes": notes,
                          "segments": out, "findings": findings, "next_actions": recommend(out, findings)}, indent=2))
    else:
        print(render(a.input, rows, a.alpha, out, findings, notes))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
