#!/usr/bin/env python3
"""A/B readouts, significance tests and sample sizes on the user's data.

Subcommands:
  abtest       read a per-unit experiment export (one row per user: variant + outcome) and run
               the readout: sample-ratio-mismatch check, units in both arms, repeated units,
               then a two-proportion z test (0/1 outcome) or Welch's t test (numeric outcome)
               per variant against control, Bonferroni-adjusted for several variants
  proportion   two-proportion z test from counts
  ttest        Welch's (or paired) t test on two numeric columns of a CSV
  chi-square   chi-square test of independence on a contingency-table CSV
  sample-size  units per group for a baseline rate and relative MDE (or SD and absolute MDE)

Every result carries the effect, its 95% interval and the p-value; "significant" is only ever
printed from a test that ran. The t and chi-square p-values use exact distributions (see
stats_lib.py), not normal approximations.

Usage:
    python3 hypothesis_tester.py abtest --file ab.csv --group-col variant --metric-col converted --unit-col user_id
    python3 hypothesis_tester.py proportion --successes-a 412 --trials-a 5000 --successes-b 471 --trials-b 5000
    python3 hypothesis_tester.py ttest --file data.csv --col-a before --col-b after --paired --format json
    python3 hypothesis_tester.py chi-square --file table.csv
    python3 hypothesis_tester.py sample-size --baseline 0.08 --mde 0.10 --daily-traffic 4000

Exit codes: 0 the test ran and nothing undermines it, 1 the test ran but a finding
(sample-ratio mismatch, contamination, small counts, underpowered plan) must be fixed before
the result is used, 2 unusable input.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter, OrderedDict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from stats_lib import (InputError, chi2_sf, fmt_p, magnitude, norm_cdf, norm_ppf, read_csv,  # noqa: E402
                       require_columns, t_p_two_sided, t_ppf, to_binary, to_float)

SRM_ALPHA = 0.001  # widely used SRM alarm threshold (practitioner convention, heuristic)


def finding(rule, severity, problem, evidence, fix):
    return OrderedDict(rule=rule, severity=severity, problem=problem, evidence=evidence, fix=fix)


# --------------------------------------------------------------------------- tests

def two_proportion(s_a, n_a, s_b, n_b, alpha):
    if n_a <= 0 or n_b <= 0:
        raise InputError("trials must be positive")
    if not (0 <= s_a <= n_a and 0 <= s_b <= n_b):
        raise InputError("successes must be between 0 and trials")
    p_a, p_b = s_a / n_a, s_b / n_b
    pool = (s_a + s_b) / (n_a + n_b)
    se0 = math.sqrt(pool * (1 - pool) * (1 / n_a + 1 / n_b))
    if se0 == 0:
        raise InputError("both groups have a 0% or a 100% rate: there is no variation to test")
    z = (p_b - p_a) / se0
    p = 2 * (1 - norm_cdf(abs(z)))
    se = math.sqrt(p_a * (1 - p_a) / n_a + p_b * (1 - p_b) / n_b)
    zc = norm_ppf(1 - 0.05 / 2)
    diff = p_b - p_a
    h = 2 * math.asin(math.sqrt(p_b)) - 2 * math.asin(math.sqrt(p_a))
    findings = []
    small = [(g, s, n) for g, s, n in (("A", s_a, n_a), ("B", s_b, n_b)) if min(s, n - s) < 5]
    if small:
        g, s, n = small[0]
        findings.append(finding("SMALL_COUNTS", "medium",
                                f"group {g} has {s} successes and {n - s} failures; the z test needs at least 5 of each",
                                {"group": g, "successes": s, "trials": n},
                                "Use Fisher's exact test for these counts, or collect more data before reading the result."))
    return OrderedDict(test="two-proportion z", rate_a=round(p_a, 6), rate_b=round(p_b, 6),
                       n_a=n_a, n_b=n_b, difference=round(diff, 6),
                       relative_lift=round(diff / p_a, 6) if p_a else None,
                       ci95=[round(diff - zc * se, 6), round(diff + zc * se, 6)], ci_method="Wald (unpooled)",
                       statistic=round(z, 4), p_value=p, alpha=alpha, significant=p < alpha,
                       effect={"name": "Cohen's h", "value": round(h, 4), "magnitude": magnitude(h)}), findings


def welch(a, b, alpha):
    n_a, n_b = len(a), len(b)
    if n_a < 2 or n_b < 2:
        raise InputError(f"each group needs at least 2 numeric values (got {n_a} and {n_b})")
    m_a, m_b = sum(a) / n_a, sum(b) / n_b
    v_a = sum((x - m_a) ** 2 for x in a) / (n_a - 1)
    v_b = sum((x - m_b) ** 2 for x in b) / (n_b - 1)
    se = math.sqrt(v_a / n_a + v_b / n_b)
    if se == 0:
        raise InputError("both groups are constant: there is no variation to test")
    t = (m_b - m_a) / se
    df = (v_a / n_a + v_b / n_b) ** 2 / ((v_a / n_a) ** 2 / (n_a - 1) + (v_b / n_b) ** 2 / (n_b - 1))
    p = t_p_two_sided(t, df)
    tc = t_ppf(0.975, df)
    pooled = math.sqrt(((n_a - 1) * v_a + (n_b - 1) * v_b) / (n_a + n_b - 2))
    g = (m_b - m_a) / pooled * (1 - 3 / (4 * (n_a + n_b) - 9)) if pooled else 0.0
    findings = []
    if min(n_a, n_b) < 15:
        findings.append(finding("SMALL_SAMPLE", "medium",
                                f"only {min(n_a, n_b)} values in the smaller group; the t test relies on roughly "
                                "normal data at this size", {"n_a": n_a, "n_b": n_b},
                                "Check the distribution (median vs mean, extreme values) or use a rank test "
                                "(statistical-analyst run_test.py mann_whitney)."))
    return OrderedDict(test="Welch's t", mean_a=round(m_a, 6), mean_b=round(m_b, 6), n_a=n_a, n_b=n_b,
                       difference=round(m_b - m_a, 6),
                       relative_lift=round((m_b - m_a) / m_a, 6) if m_a else None,
                       ci95=[round(m_b - m_a - tc * se, 6), round(m_b - m_a + tc * se, 6)],
                       ci_method="Welch t interval", statistic=round(t, 4), df=round(df, 2), p_value=p,
                       alpha=alpha, significant=p < alpha,
                       effect={"name": "Hedges' g", "value": round(g, 4), "magnitude": magnitude(g)}), findings


def paired(a, b, alpha):
    n = len(a)
    if n < 3:
        raise InputError(f"a paired test needs at least 3 complete pairs (got {n})")
    d = [y - x for x, y in zip(a, b)]
    m = sum(d) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in d) / (n - 1))
    if sd == 0:
        raise InputError("every pair has the same difference: there is no variation to test")
    se = sd / math.sqrt(n)
    t = m / se
    p = t_p_two_sided(t, n - 1)
    tc = t_ppf(0.975, n - 1)
    dz = m / sd
    return OrderedDict(test="paired t", n_pairs=n, mean_difference=round(m, 6),
                       ci95=[round(m - tc * se, 6), round(m + tc * se, 6)], ci_method="t interval",
                       statistic=round(t, 4), df=n - 1, p_value=p, alpha=alpha, significant=p < alpha,
                       effect={"name": "Cohen's d_z", "value": round(dz, 4), "magnitude": magnitude(dz)}), []


# --------------------------------------------------------------------------- subcommands

def cmd_abtest(args):
    header, rows = read_csv(args.file)
    require_columns(header, args.group_col, args.metric_col, args.unit_col)
    groups = OrderedDict()
    for i, r in enumerate(rows, 2):
        g = r.get(args.group_col, "").strip()
        if g:
            groups.setdefault(g, []).append((i, r))
    if len(groups) < 2:
        raise InputError(f"'{args.group_col}' has {len(groups)} group(s) ({', '.join(groups) or 'none'}); "
                         "an A/B readout needs a control and at least one variant")
    if len(groups) > 10:
        raise InputError(f"'{args.group_col}' has {len(groups)} distinct values; is it really the variant column?")
    control = args.control or next((g for g in groups if g.lower() in ("control", "a", "baseline", "ctrl")),
                                   next(iter(groups)))
    if control not in groups:
        raise InputError(f"--control '{control}' is not a value of '{args.group_col}': {', '.join(groups)}")
    raw = [r.get(args.metric_col, "") for r in rows if r.get(args.metric_col, "").strip()]
    if not raw:
        raise InputError(f"'{args.metric_col}' is empty in every row")
    is_binary = all(to_binary(v) is not None for v in raw)
    conv = to_binary if is_binary else to_float
    findings = []

    # data checks
    excluded = [(i, r.get(args.metric_col, "")) for g in groups.values() for i, r in g
                if conv(r.get(args.metric_col, "")) is None]
    if excluded:
        sev = "medium" if len(excluded) > 0.01 * len(rows) else "note"
        findings.append(finding("UNUSABLE_OUTCOME", sev,
                                f"{len(excluded)} row(s) have no usable '{args.metric_col}' value and are left out",
                                {"count": len(excluded), "examples": [f"line {i}: '{v}'" for i, v in excluded[:3]]},
                                "Find out why the outcome is missing (late events, logging gaps). If it is missing "
                                "more in one arm, the comparison is biased; fix the export rather than dropping rows."))
    if args.unit_col:
        seen = {}
        for g, items in groups.items():
            for i, r in items:
                seen.setdefault(r.get(args.unit_col, "").strip(), []).append((g, i))
        both = {u: v for u, v in seen.items() if u and len({g for g, _ in v}) > 1}
        repeats = {u: v for u, v in seen.items() if u and u not in both and len(v) > 1}
        if both:
            u0 = next(iter(both))
            findings.append(finding("CROSS_ARM_UNITS", "high",
                                    f"{len(both)} {args.unit_col}(s) appear in more than one arm, e.g. '{u0}' in "
                                    + ", ".join(f"{g} (line {i})" for g, i in both[u0][:3]),
                                    {"count": len(both)},
                                    f"Assignment leaked. Drop these {len(both)} units from every arm (or keep only "
                                    "their first exposure) and find the bucketing bug before trusting any result."))
        if repeats:
            u0 = next(iter(repeats))
            findings.append(finding("REPEATED_UNITS", "high",
                                    f"{len(repeats)} {args.unit_col}(s) have several rows in the same arm, e.g. '{u0}' "
                                    f"on lines {', '.join(str(i) for _, i in repeats[u0][:3])}",
                                    {"count": len(repeats)},
                                    f"Aggregate to one row per {args.unit_col} before testing (e.g. converted = MAX, "
                                    "revenue = SUM). Rows from one unit are not independent and shrink the p-value."))
    # sample ratio mismatch
    counts = OrderedDict((g, len(v)) for g, v in groups.items())
    total = sum(counts.values())
    if args.expected_split:
        try:
            weights = [float(x) for x in args.expected_split.replace(":", "/").split("/")]
        except ValueError:
            raise InputError(f"--expected-split '{args.expected_split}' must look like 50/50") from None
        if len(weights) != len(counts) or sum(weights) <= 0:
            raise InputError(f"--expected-split has {len(weights)} parts but there are {len(counts)} groups")
    else:
        weights = [1.0] * len(counts)
    expected = [total * w / sum(weights) for w in weights]
    srm_chi = sum((o - e) ** 2 / e for o, e in zip(counts.values(), expected))
    srm_p = chi2_sf(srm_chi, len(counts) - 1)
    srm = OrderedDict(observed=dict(counts), expected=[round(e, 1) for e in expected],
                      chi2=round(srm_chi, 3), p_value=srm_p)
    if srm_p < SRM_ALPHA:
        findings.append(finding("SAMPLE_RATIO_MISMATCH", "high",
                                "arm sizes " + ", ".join(f"{g}={c}" for g, c in counts.items())
                                + f" do not match the planned split (chi-square p={fmt_p(srm_p)})",
                                {"threshold": f"p < {SRM_ALPHA} (common SRM alarm level, heuristic)"},
                                "Do not read the result. Find where units are lost or duplicated (redirects, bot "
                                "filtering, late assignment, logging per arm) and re-run on a clean window."))

    comparisons = [g for g in groups if g != control]
    alpha_adj = args.alpha / (len(comparisons) * args.comparisons)
    results = []
    ctrl_vals = [conv(r.get(args.metric_col, "")) for _, r in groups[control]]
    ctrl_vals = [v for v in ctrl_vals if v is not None]
    for g in comparisons:
        vals = [v for v in (conv(r.get(args.metric_col, "")) for _, r in groups[g]) if v is not None]
        if is_binary:
            res, f = two_proportion(sum(ctrl_vals), len(ctrl_vals), sum(vals), len(vals), alpha_adj)
        else:
            res, f = welch(ctrl_vals, vals, alpha_adj)
        res = OrderedDict([("comparison", f"{g} vs {control}")] + list(res.items()))
        results.append(res)
        findings += f
    return OrderedDict(read={"rows": len(rows), "groups": dict(counts), "control": control,
                             "outcome": "binary (0/1)" if is_binary else "numeric",
                             "comparisons": len(comparisons), "alpha": args.alpha,
                             "adjusted_alpha": round(alpha_adj, 6)},
                       srm=srm, results=results, findings=findings)


def cmd_proportion(args):
    res, f = two_proportion(args.successes_a, args.trials_a, args.successes_b, args.trials_b,
                            args.alpha / args.comparisons)
    res = OrderedDict([("comparison", "B vs A")] + list(res.items()))
    return OrderedDict(read={"successes_a": args.successes_a, "trials_a": args.trials_a,
                             "successes_b": args.successes_b, "trials_b": args.trials_b,
                             "alpha": args.alpha, "adjusted_alpha": args.alpha / args.comparisons},
                       results=[res], findings=f)


def cmd_ttest(args):
    header, rows = read_csv(args.file)
    require_columns(header, args.col_a, args.col_b)
    alpha = args.alpha / args.comparisons
    if args.paired:
        pairs = [(to_float(r[args.col_a]), to_float(r[args.col_b])) for r in rows]
        complete = [(x, y) for x, y in pairs if x is not None and y is not None]
        res, f = paired([x for x, _ in complete], [y for _, y in complete], alpha)
        dropped = len(pairs) - len(complete)
        if dropped:
            f.append(finding("INCOMPLETE_PAIRS", "medium" if dropped > 0.05 * len(pairs) else "note",
                             f"{dropped} row(s) lack one of the two values and were dropped", {"count": dropped},
                             "Check why the second measurement is missing; dropout that depends on the outcome "
                             "biases a before/after comparison."))
    else:
        a = [v for v in (to_float(r[args.col_a]) for r in rows) if v is not None]
        b = [v for v in (to_float(r[args.col_b]) for r in rows) if v is not None]
        res, f = welch(a, b, alpha)
    res = OrderedDict([("comparison", f"{args.col_b} vs {args.col_a}")] + list(res.items()))
    return OrderedDict(read={"rows": len(rows), "alpha": args.alpha, "adjusted_alpha": alpha},
                       results=[res], findings=f)


def cmd_chi_square(args):
    header, rows = read_csv(args.file)
    label_col = header[0] if any(to_float(r[header[0]]) is None and r[header[0]].strip() for r in rows) else None
    cols = [h for h in header if h != label_col]
    table, labels = [], []
    for i, r in enumerate(rows, 2):
        vals = [to_float(r.get(c, "")) for c in cols]
        if any(v is None or v < 0 or not float(v).is_integer() for v in vals):
            bad = next(r.get(c, "") for c, v in zip(cols, vals) if v is None or v < 0 or not float(v).is_integer())
            raise InputError(f"line {i}: '{bad}' is not a non-negative whole count; a contingency table holds counts")
        table.append([int(v) for v in vals])
        labels.append(r[label_col] if label_col else f"row {i - 1}")
    if len(table) < 2 or len(cols) < 2:
        raise InputError(f"need at least a 2x2 table of counts (got {len(table)}x{len(cols)})")
    rt = [sum(r) for r in table]
    ct = [sum(r[j] for r in table) for j in range(len(cols))]
    n = sum(rt)
    if any(x == 0 for x in rt + ct):
        raise InputError("a whole row or column is zero; drop it before testing")
    chi, small = 0.0, []
    for i, r in enumerate(table):
        for j, obs in enumerate(r):
            e = rt[i] * ct[j] / n
            chi += (obs - e) ** 2 / e
            if e < 5:
                small.append((labels[i], cols[j], round(e, 2)))
    df = (len(table) - 1) * (len(cols) - 1)
    p = chi2_sf(chi, df)
    v = math.sqrt(chi / (n * (min(len(table), len(cols)) - 1)))
    alpha = args.alpha / args.comparisons
    findings = []
    if small:
        findings.append(finding("SMALL_EXPECTED_COUNTS", "medium",
                                f"{len(small)} of {len(table) * len(cols)} cells have an expected count below 5, e.g. "
                                + ", ".join(f"{a}/{b} = {e}" for a, b, e in small[:3]),
                                {"threshold": "expected count >= 5 in every cell (Cochran, 1954)"},
                                "Merge sparse categories (e.g. combine the smallest rows) or use Fisher's exact test."))
    res = OrderedDict(comparison=f"{len(table)}x{len(cols)} table", test="chi-square of independence", n=n,
                      statistic=round(chi, 4), df=df, p_value=p, alpha=alpha, significant=p < alpha,
                      effect={"name": "Cramer's V", "value": round(v, 4),
                              "magnitude": "large" if v >= 0.5 else "medium" if v >= 0.3 else
                              "small" if v >= 0.1 else "negligible"},
                      ci95=None, ci_method="not defined for the omnibus test")
    return OrderedDict(read={"rows": len(table), "columns": len(cols), "total": n, "alpha": args.alpha},
                       results=[res], findings=findings)


def _n_binary(p1, rel, alpha, power):
    p2 = p1 * (1 + rel)
    if not 0 < p2 < 1:
        raise InputError(f"baseline {p1} with MDE {rel:+.0%} gives an impossible rate {p2:.4f}")
    za, zb = norm_ppf(1 - alpha / 2), norm_ppf(power)
    pbar = (p1 + p2) / 2
    n = (za * math.sqrt(2 * pbar * (1 - pbar)) + zb * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2 / (p2 - p1) ** 2
    return math.ceil(n), p2


def cmd_sample_size(args):
    if not 0 < args.power < 1 or not 0 < args.alpha < 1:
        raise InputError("--alpha and --power must be between 0 and 1")
    if args.variants < 2:
        raise InputError("--variants counts all arms including control (at least 2)")
    alpha = args.alpha / (args.variants - 1)
    findings = []
    if args.baseline is not None:
        if not 0 < args.baseline < 1 or args.mde is None or args.mde == 0:
            raise InputError("give --baseline as a rate between 0 and 1 and --mde as a relative lift (0.10 = +10%)")
        n, p2 = _n_binary(args.baseline, args.mde, alpha, args.power)
        basis = f"rate {args.baseline} -> {round(p2, 6)} ({args.mde:+.1%} relative), two-sided"

        def n_for(rel):
            return _n_binary(args.baseline, rel, alpha, args.power)[0]
    elif args.sd is not None and args.mde_abs is not None:
        if args.sd <= 0 or args.mde_abs == 0:
            raise InputError("--sd must be positive and --mde-abs non-zero")
        za, zb = norm_ppf(1 - alpha / 2), norm_ppf(args.power)
        n = math.ceil(2 * (za + zb) ** 2 * args.sd ** 2 / args.mde_abs ** 2)
        basis = f"difference {args.mde_abs} with SD {args.sd} (d = {abs(args.mde_abs) / args.sd:.3f}), two-sided"

        def n_for(diff):
            return math.ceil(2 * (za + zb) ** 2 * args.sd ** 2 / diff ** 2)
    else:
        raise InputError("give --baseline and --mde (binary outcome) or --sd and --mde-abs (numeric outcome)")
    out = OrderedDict(per_group=n, total=n * args.variants, alpha=args.alpha, adjusted_alpha=round(alpha, 6),
                      power=args.power, variants=args.variants, basis=basis)
    if args.daily_traffic:
        out["days_needed"] = math.ceil(n * args.variants / args.daily_traffic)
    if args.available_per_group:
        out["available_per_group"] = args.available_per_group
        if args.available_per_group < n:
            target = abs(args.mde if args.baseline is not None else args.mde_abs)
            lo, hi = target, target * 100
            for _ in range(80):
                mid = (lo + hi) / 2
                try:
                    ok = n_for(mid) <= args.available_per_group
                except InputError:
                    ok = False
                lo, hi = (lo, mid) if ok else (mid, hi)
            unit = "relative" if args.baseline is not None else "absolute"
            out["detectable_with_available"] = round(hi, 4)
            findings.append(finding("UNDERPOWERED", "high",
                                    f"{args.available_per_group} per group is below the {n} needed; at that size the "
                                    f"smallest reliably detectable effect is {hi:.4g} ({unit}), not {target}",
                                    {"required": n, "available": args.available_per_group},
                                    f"Run longer (need {n} per group), test fewer variants, or accept the larger MDE "
                                    f"{hi:.4g} explicitly. A null result from this plan would be inconclusive."))
    return OrderedDict(read={"mode": "binary" if args.baseline is not None else "numeric"},
                       sample_size=out, results=[], findings=findings)


# --------------------------------------------------------------------------- output

def verdict(rep):
    acting = [f for f in rep["findings"] if f["severity"] in ("high", "medium")]
    if acting:
        return f"FIX {len(acting)} issue(s) before using this result", 1
    if "sample_size" in rep:
        s = rep["sample_size"]
        return f"PASS: {s['per_group']} per group ({s['total']} total) for {int(s['power'] * 100)}% power", 0
    parts = []
    for r in rep["results"]:
        sig = "significant" if r["significant"] else "not significant"
        parts.append(f"{r['comparison']}: {sig} at alpha {round(r['alpha'], 6)} (p={fmt_p(r['p_value'])})")
    return "PASS: test ran; " + "; ".join(parts), 0


def reading(r):
    eff = r["effect"]
    if r.get("ci95") is None:
        return (f"{'Significant' if r['significant'] else 'Not significant'} (p={fmt_p(r['p_value'])}); "
                f"{eff['name']} {eff['value']} ({eff['magnitude']}).")
    lo, hi = r["ci95"]
    if r["significant"]:
        return (f"Significant: difference {r.get('difference', r.get('mean_difference'))} (95% CI {lo} to {hi}), "
                f"{eff['name']} {eff['value']} ({eff['magnitude']}). Decide on whether the whole interval clears "
                "the smallest effect worth shipping.")
    return (f"Not significant: the 95% CI runs from {lo} to {hi}, so effects that large in either direction are "
            "still possible. This is inconclusive, not evidence of no effect.")


def results_table(results):
    if not results:
        return ""
    lines = ["| Comparison | A | B | Difference | 95% CI | p-value | Significant | Effect |",
             "|---|---|---|---|---|---|---|---|"]
    for r in results:
        a = r.get("rate_a", r.get("mean_a", "-"))
        b = r.get("rate_b", r.get("mean_b", "-"))
        diff = r.get("difference", r.get("mean_difference", "-"))
        ci = f"{r['ci95'][0]} to {r['ci95'][1]}" if r.get("ci95") else "-"
        lines.append(f"| {r['comparison']} | {a} | {b} | {diff} | {ci} | {fmt_p(r['p_value'])} | "
                     f"{'yes' if r['significant'] else 'no'} (alpha {round(r['alpha'], 6)}) | "
                     f"{r['effect']['name']} {r['effect']['value']} ({r['effect']['magnitude']}) |")
    return "\n".join(lines)


def main() -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--alpha", type=float, default=0.05, help="significance level before correction (default 0.05)")
    common.add_argument("--comparisons", type=int, default=1,
                        help="other tests in the same family (Bonferroni; default 1)")
    common.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    common.add_argument("--json", action="store_true", help="alias for --format json")
    parser = argparse.ArgumentParser(
        description="A/B readouts, significance tests and sample sizes on your data.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="subcommand flags:\n"
               "  abtest      --file CSV --group-col COL --metric-col COL [--unit-col COL] [--control NAME]\n"
               "              [--expected-split 50/50]\n"
               "  proportion  --successes-a N --trials-a N --successes-b N --trials-b N\n"
               "  ttest       --file CSV --col-a COL --col-b COL [--paired]\n"
               "  chi-square  --file CSV  (counts; an optional first column of row labels)\n"
               "  sample-size --baseline RATE --mde REL | --sd SD --mde-abs DIFF  [--power 0.8] [--variants 2]\n"
               "              [--daily-traffic N] [--available-per-group N]\n"
               "  every subcommand: --alpha 0.05 --comparisons 1 --format text|json (--json alias)\n\n"
               "exit codes: 0 test ran cleanly, 1 a finding must be fixed before using the result, 2 unusable input")
    sub = parser.add_subparsers(dest="command")
    ab = sub.add_parser("abtest", parents=[common], help="readout from a per-unit experiment export")
    ab.add_argument("--file", required=True)
    ab.add_argument("--group-col", required=True, help="column holding the variant name")
    ab.add_argument("--metric-col", required=True, help="outcome column: 0/1 or numeric")
    ab.add_argument("--unit-col", help="unit id column (user_id); enables cross-arm and repeat checks")
    ab.add_argument("--control", help="name of the control group (default: control/A/baseline, else first seen)")
    ab.add_argument("--expected-split", help="planned split, e.g. 50/50 or 34/33/33 (default equal)")
    pr = sub.add_parser("proportion", parents=[common], help="two-proportion z test from counts")
    for name in ("--successes-a", "--trials-a", "--successes-b", "--trials-b"):
        pr.add_argument(name, type=int, required=True)
    tt = sub.add_parser("ttest", parents=[common], help="Welch's or paired t test on two CSV columns")
    tt.add_argument("--file", required=True)
    tt.add_argument("--col-a", required=True)
    tt.add_argument("--col-b", required=True)
    tt.add_argument("--paired", action="store_true")
    ch = sub.add_parser("chi-square", parents=[common], help="chi-square test of independence on a count table")
    ch.add_argument("--file", required=True)
    ss = sub.add_parser("sample-size", parents=[common], help="units per group for a planned test")
    ss.add_argument("--baseline", type=float, help="control conversion rate, e.g. 0.08")
    ss.add_argument("--mde", type=float, help="smallest relative lift worth detecting, e.g. 0.10")
    ss.add_argument("--sd", type=float, help="standard deviation of a numeric outcome")
    ss.add_argument("--mde-abs", type=float, help="smallest absolute difference worth detecting (numeric outcome)")
    ss.add_argument("--power", type=float, default=0.8)
    ss.add_argument("--variants", type=int, default=2, help="arms including control (default 2)")
    ss.add_argument("--daily-traffic", type=int, help="eligible units per day across all arms")
    ss.add_argument("--available-per-group", type=int, help="units per group you can actually get")
    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return 2
    try:
        if not 0 < args.alpha < 1 or args.comparisons < 1:
            raise InputError("--alpha must be between 0 and 1 and --comparisons at least 1")
        handler = {"abtest": cmd_abtest, "proportion": cmd_proportion, "ttest": cmd_ttest,
                   "chi-square": cmd_chi_square, "sample-size": cmd_sample_size}[args.command]
        rep = handler(args)
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    text, code = verdict(rep)
    rep = OrderedDict([("verdict", text), ("command", args.command)] + list(rep.items()))
    caveat = "UNRELIABLE until the findings below are fixed. " if any(
        f["severity"] == "high" for f in rep["findings"]) else ""
    rep["readings"] = [f"{r['comparison']}: {caveat}{reading(r)}" for r in rep["results"]]
    rep["results_table_markdown"] = results_table(rep["results"])
    rep["next_actions"] = [f"{f['rule']}: {f['fix']}" for f in rep["findings"]
                           if f["severity"] in ("high", "medium")][:3]
    rep["exit_code"] = code
    if args.json or args.format == "json":
        print(json.dumps(rep, indent=2, default=float))
        return code
    print(text)
    print("Read: " + ", ".join(f"{k}={v}" for k, v in rep["read"].items()))
    if rep.get("srm"):
        s = rep["srm"]
        print(f"Sample ratio check: observed {s['observed']}, expected {s['expected']}, "
              f"chi-square {s['chi2']}, p={fmt_p(s['p_value'])}")
    if rep.get("sample_size"):
        print()
        for k, v in rep["sample_size"].items():
            print(f"  {k.replace('_', ' '):<28} {v}")
    if rep["results"]:
        print()
        print(rep["results_table_markdown"])
        print()
        for line in rep["readings"]:
            print(f"- {line}")
    if rep["findings"]:
        print("\n## Findings")
        for i, f in enumerate(rep["findings"], 1):
            print(f"\n{i}. [{f['severity']}] {f['rule']}")
            print(f"   Problem:  {f['problem']}")
            print(f"   Evidence: {json.dumps(f['evidence'])}")
            print(f"   Fix:      {f['fix']}")
    if rep["next_actions"]:
        print("\n## Next actions")
        for i, a in enumerate(rep["next_actions"], 1):
            print(f"{i}. {a}")
    return code


if __name__ == "__main__":
    sys.exit(main())
