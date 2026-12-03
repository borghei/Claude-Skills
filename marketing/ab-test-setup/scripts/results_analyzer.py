#!/usr/bin/env python3
"""A/B test results analyzer: two-proportion z-test, CI, effect size, SRM check.

Usage:
    python3 results_analyzer.py assets/sample_results.json
    python3 results_analyzer.py assets/sample_results.json --bayesian --format json
    python3 results_analyzer.py assets/sample_batch.json --batch

Input: {"test_name", "variants": {"control": {"visitors", "conversions"},
        "treatment": {...}}, "significance_level" (optional, default 0.05),
        "allocation" (optional {"control": 0.5, "treatment": 0.5} for the SRM check)}
`variants` may also be a list of exactly two {name, visitors, conversions}.

Exit codes: 0 every test is a clear significant win with a healthy split,
1 something needs action (loss, inconclusive, sample ratio mismatch, thin data),
2 unusable input.
"""
import argparse
import json
import math
import random
import sys

from abstats import (InputError, OneLineParser, chi2_sf_1df, load_json, mde_for_sample, norm_cdf, norm_ppf,
                     num, sample_per_variant)

SRM_P = 0.001      # common SRM alarm threshold (heuristic used by experimentation platforms)
MIN_CELL = 5       # z-test normal approximation needs >=5 successes and failures per arm


def parse_arms(t):
    if not isinstance(t, dict):
        raise InputError("each test must be a JSON object")
    v = t.get("variants")
    if isinstance(v, list):
        if len(v) != 2 or not all(isinstance(x, dict) for x in v):
            raise InputError("'variants' list must hold exactly 2 objects (control first); this tool compares two arms")
        arms = [(str(v[0].get("name", "control")), v[0]), (str(v[1].get("name", "treatment")), v[1])]
    elif isinstance(v, dict):
        if set(v) != {"control", "treatment"}:
            raise InputError("'variants' must have exactly the keys 'control' and 'treatment' (got %s); "
                             "compare multi-arm tests pairwise in separate files" % sorted(v))
        arms = [("control", v["control"]), ("treatment", v["treatment"])]
    else:
        raise InputError("missing required field 'variants'")
    out = []
    for name, a in arms:
        if not isinstance(a, dict):
            raise InputError("variant '%s' must be an object" % name)
        n = num(a, "visitors", 0, integer=True)
        x = num(a, "conversions", -1, integer=True)
        if x > n:
            raise InputError("variant '%s': conversions (%d) exceed visitors (%d)" % (name, x, n))
        out.append((name, int(n), int(x)))
    return out


def bayes(n1, x1, n2, x2, draws=20000):
    rnd = random.Random(0)   # fixed seed: same input, same output
    d = [rnd.betavariate(x2 + 1, n2 - x2 + 1) - rnd.betavariate(x1 + 1, n1 - x1 + 1) for _ in range(draws)]
    d.sort()
    return {"prior": "Beta(1,1)", "draws": draws, "seed": 0,
            "p_treatment_better": round(sum(1 for v in d if v > 0) / draws, 4),
            "expected_difference": round(sum(d) / draws, 6),
            "credible_interval_95": [round(d[int(draws * 0.025)], 6), round(d[int(draws * 0.975)], 6)]}


def analyze(t, with_bayes=False):
    (n1name, n1, x1), (n2name, n2, x2) = parse_arms(t)
    alpha = num(t, "significance_level", 0, 1, required=False) or 0.05
    p1, p2 = x1 / n1, x2 / n2
    pool = (x1 + x2) / (n1 + n2)
    se0 = math.sqrt(pool * (1 - pool) * (1 / n1 + 1 / n2))
    z = (p2 - p1) / se0 if se0 else 0.0
    pval = 2 * (1 - norm_cdf(abs(z))) if se0 else 1.0
    se1 = math.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
    zc = norm_ppf(1 - alpha / 2)
    diff = p2 - p1
    ci = [diff - zc * se1, diff + zc * se1]
    h = 2 * math.asin(math.sqrt(p2)) - 2 * math.asin(math.sqrt(p1))
    sig = pval < alpha
    findings, actions = [], []

    thin = [nm for nm, n, x in ((n1name, n1, x1), (n2name, n2, x2)) if x < MIN_CELL or n - x < MIN_CELL]
    if thin:
        findings.append({"rule": "z-test needs >= %d conversions and non-conversions per arm" % MIN_CELL,
                         "input": "%s: %d/%d" % (thin[0], x1 if thin[0] == n1name else x2, n1 if thin[0] == n1name else n2),
                         "fix": "Collect more data before reading this result; the p-value is unreliable"})

    alloc = t.get("allocation")
    if alloc is not None:
        if not isinstance(alloc, dict) or set(alloc) != {n1name, n2name}:
            raise InputError("'allocation' must give shares for %s and %s" % (n1name, n2name))
        share, src = alloc[n1name] / (alloc[n1name] + alloc[n2name]), "allocation from input"
    else:
        share, src = 0.5, "assumed equal split (no 'allocation' in input)"
    exp1, exp2 = (n1 + n2) * share, (n1 + n2) * (1 - share)
    chi = (n1 - exp1) ** 2 / exp1 + (n2 - exp2) ** 2 / exp2
    srm_p = chi2_sf_1df(chi)
    if srm_p < SRM_P:
        findings.append({"rule": "sample ratio mismatch, p < %g (%s)" % (SRM_P, src),
                         "input": "%s=%d, %s=%d, expected %.0f / %.0f (chi2 p=%.2g)" % (n1name, n1, n2name, n2, exp1, exp2, srm_p),
                         "fix": "Do not trust this result. Audit assignment, bot filtering and redirects, then re-run"})

    if sig and diff > 0:
        verdict = "SHIP"
    elif sig:
        verdict = "REVERT"
        findings.append({"rule": "significant negative result at alpha %s" % alpha,
                         "input": "%s %.3f%% vs %s %.3f%%, p=%.4f" % (n2name, p2 * 100, n1name, p1 * 100, pval),
                         "fix": "Revert %s; its CI is [%+.3f, %+.3f] pp" % (n2name, ci[0] * 100, ci[1] * 100)})
    else:
        verdict = "INCONCLUSIVE"
        half = (n1 + n2) // 2
        mde = mde_for_sample(p1, half, alpha, 0.80) if 0 < p1 < 0.99 else None
        fix = "Keep %s, or re-plan" % n1name
        if mde:
            fix += ": with %s visitors per arm only a +%.1f%% relative lift is detectable at 80%% power" % (format(half, ","), mde * 100)
        if diff > 0 and 0 < p1 < 1 and 0 < p2 < 1:
            need = sample_per_variant(p1, diff / p1, alpha, 0.80)[0]
            fix += "; confirming the observed +%.1f%% would need ~%s per arm in a NEW pre-planned test" % (diff / p1 * 100, format(need, ","))
        findings.append({"rule": "p >= alpha %s: no detectable difference" % alpha,
                         "input": "%s %.3f%% vs %s %.3f%%, p=%.4f, CI [%+.3f, %+.3f] pp" % (n2name, p2 * 100, n1name, p1 * 100, pval, ci[0] * 100, ci[1] * 100),
                         "fix": fix})
    if srm_p < SRM_P:
        verdict = "INVALID (sample ratio mismatch)"

    res = {
        "test_name": str(t.get("test_name", "(unnamed)")),
        "read": {"arms": {n1name: {"visitors": n1, "conversions": x1}, n2name: {"visitors": n2, "conversions": x2}}},
    }
    res.update({
        "rates_pct": {n1name: round(p1 * 100, 3), n2name: round(p2 * 100, 3)},
        "difference": {"absolute_pp": round(diff * 100, 3), "relative_pct": round(diff / p1 * 100, 2) if p1 else None},
        "z": round(z, 4), "p_value": round(pval, 6), "alpha": alpha, "significant": sig,
        "ci_pp": [round(ci[0] * 100, 3), round(ci[1] * 100, 3)], "ci_level": round((1 - alpha) * 100),
        "cohens_h": round(h, 4), "srm_p": round(srm_p, 6), "verdict": verdict,
        "findings": findings, "next_actions": [f["fix"] for f in findings[:3]],
    })
    if with_bayes:
        res["bayesian"] = bayes(n1, x1, n2, x2)
    return res


def render(results, summary):
    L = []
    for r in results:
        a = r["read"]["arms"]
        L += ["# %s" % r["test_name"], "", "| arm | visitors | conversions | rate |", "|---|---|---|---|"]
        for nm, v in a.items():
            L.append("| %s | %s | %s | %.3f%% |" % (nm, format(v["visitors"], ","), format(v["conversions"], ","), r["rates_pct"][nm]))
        d = r["difference"]
        L += ["", "Difference: %+.3f pp (%s relative)" % (d["absolute_pp"], "%+.2f%%" % d["relative_pct"] if d["relative_pct"] is not None else "n/a"),
              "z = %.3f, p = %.4f (alpha %s), %d%% CI [%+.3f, %+.3f] pp, Cohen's h %.3f" % (r["z"], r["p_value"], r["alpha"], r["ci_level"], r["ci_pp"][0], r["ci_pp"][1], r["cohens_h"])]
        if "bayesian" in r:
            b = r["bayesian"]
            L.append("Bayesian (%s, %d seeded draws): P(treatment better) = %.1f%%, 95%% credible interval [%+.3f, %+.3f] pp"
                     % (b["prior"], b["draws"], b["p_treatment_better"] * 100, b["credible_interval_95"][0] * 100, b["credible_interval_95"][1] * 100))
        L += ["", "Verdict: %s" % r["verdict"]]
        for f in r["findings"]:
            L.append("- %s: `%s`. Fix: %s" % (f["rule"], f["input"], f["fix"]))
        L.append("")
    if summary:
        L += ["Batch: %(tests)d tests, %(ship)d ship, %(revert)d revert, %(inconclusive)d inconclusive, %(invalid)d invalid" % summary, ""]
    bad = sum(1 for r in results if r["verdict"] != "SHIP" or r["findings"])
    L.append("PASS" if not bad else "FIX %d of %d test(s) need action" % (bad, len(results)))
    return "\n".join(L)


def main():
    ap = OneLineParser(description="Analyze A/B test results (two arms, conversion counts)")
    ap.add_argument("file", nargs="?")
    ap.add_argument("--input", dest="input")
    ap.add_argument("--format", choices=["text", "human", "json"], default="text")
    ap.add_argument("--json", dest="format", action="store_const", const="json")
    ap.add_argument("--batch", action="store_true", help="input holds {'tests': [...]}")
    ap.add_argument("--bayesian", action="store_true", help="add a seeded Beta-Binomial Monte Carlo comparison")
    a = ap.parse_args()
    path = a.input or a.file
    try:
        if not path:
            raise InputError("no results file given")
        data = load_json(path)
        if a.batch:
            tests = data.get("tests") if isinstance(data, dict) else None
            if not isinstance(tests, list) or not tests:
                raise InputError("--batch needs {\"tests\": [ ... ]} with at least one test")
        else:
            tests = [data]
        results = [analyze(t, a.bayesian) for t in tests]
    except InputError as exc:
        print("BLOCKED: %s" % exc)
        return 2
    summary = None
    if a.batch:
        c = lambda k: sum(1 for r in results if r["verdict"].startswith(k))
        summary = {"tests": len(results), "ship": c("SHIP"), "revert": c("REVERT"),
                   "inconclusive": c("INCONCLUSIVE"), "invalid": c("INVALID")}
    if a.format == "json":
        print(json.dumps({"results": results, "summary": summary} if a.batch else results[0], indent=2))
    else:
        print(render(results, summary))
    return 0 if all(r["verdict"] == "SHIP" and not r["findings"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
