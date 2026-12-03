#!/usr/bin/env python3
"""Detect data drift between a reference CSV and a current CSV.

Per feature it computes the Population Stability Index (PSI; numeric features
use 10 equal-width bins over the combined range, categorical features use the
category shares) and, for numeric features, the two-sample KS statistic with its
5% critical value. A feature is drifted when PSI >= --threshold.

The PSI cut-offs 0.1 (moderate) and 0.2 (significant) are a widely used credit-risk
rule of thumb, not a statistical test; treat them as a heuristic and tune with
--threshold. PSI is noisy below roughly 30 rows per side, and the tool says so.

Usage:
    python3 drift_detector.py --reference train.csv --current prod.csv
    python3 drift_detector.py --reference train.csv --current prod.csv --threshold 0.1 --format json
    python3 drift_detector.py --reference train.csv --current prod.csv --columns age income

Exit codes: 0 no feature drifted, 1 at least one drifted or missing feature,
2 unusable input (file missing/unreadable/empty, unknown column, bad threshold).
"""

import argparse
import csv
import json
import math
import os
import sys
from collections import Counter

EPS = 1e-4
MIN_ROWS = 30  # heuristic: below this PSI/KS are too noisy to trust


def _is_num(v) -> bool:
    try:
        x = float(str(v).strip())
        return math.isfinite(x)
    except (ValueError, TypeError):
        return False


def _mean(v):
    return sum(v) / len(v) if v else 0.0


def _std(v):
    if len(v) < 2:
        return 0.0
    m = _mean(v)
    return math.sqrt(sum((x - m) ** 2 for x in v) / (len(v) - 1))


def _ks(ref, cur):
    a, b = sorted(ref), sorted(cur)
    i = j = 0
    d = 0.0
    for val in sorted(set(a) | set(b)):
        while i < len(a) and a[i] <= val:
            i += 1
        while j < len(b) and b[j] <= val:
            j += 1
        d = max(d, abs(i / len(a) - j / len(b)))
    return d


def _ks_critical(n, m):
    """5% two-sample critical value: 1.358 * sqrt((n+m)/(n*m)) (Smirnov asymptotic)."""
    return 1.358 * math.sqrt((n + m) / (n * m))


def _psi_from_shares(rs, cs):
    return sum((c - r) * math.log(c / r) for r, c in zip(rs, cs))


def _psi_numeric(ref, cur, bins=10):
    lo, hi = min(ref + cur), max(ref + cur)
    if lo == hi:
        return 0.0
    step = (hi - lo) / bins

    def shares(vals):
        cnt = [0] * bins
        for v in vals:
            cnt[min(int((v - lo) / step), bins - 1)] += 1
        return [c / len(vals) + EPS for c in cnt]

    return _psi_from_shares(shares(ref), shares(cur))


def _psi_categorical(ref, cur):
    rc, cc = Counter(ref), Counter(cur)
    keys = sorted(set(rc) | set(cc))
    rs = [rc.get(k, 0) / len(ref) + EPS for k in keys]
    cs = [cc.get(k, 0) / len(cur) + EPS for k in keys]
    return _psi_from_shares(rs, cs)


def _filled(vals):
    return [str(v).strip() for v in vals if v is not None and str(v).strip() != ""]


def analyze_feature(name, ref_vals, cur_vals, threshold):
    ref, cur = _filled(ref_vals), _filled(cur_vals)
    res = {"feature": name, "ref_count": len(ref), "cur_count": len(cur)}
    if not ref:
        res.update(status="missing", data_type="unknown", is_drifted=True, drift_score=None,
                   finding=f"column '{name}' has no values in the reference file",
                   fix="Check the column name or export the reference data again with this column filled.")
        return res
    if not cur:
        res.update(status="missing", data_type="unknown", is_drifted=True, drift_score=None,
                   finding=f"column '{name}' has {len(ref)} reference values but none in the current file",
                   fix="The feature is absent or empty in production: restore it in the serving pipeline, "
                       "or retrain without it.")
        return res
    rn = [float(v) for v in ref if _is_num(v)]
    numeric = len(rn) >= 0.8 * len(ref)
    if numeric:
        cn = [float(v) for v in cur if _is_num(v)]
        bad = len(cur) - len(cn)
        if not cn:
            res.update(status="missing", data_type="numeric", is_drifted=True, drift_score=None,
                       finding=f"column '{name}' is numeric in the reference but has no numeric value in the current file (e.g. '{cur[0]}')",
                       fix="Fix the type or encoding of this column in the current data.")
            return res
        psi = _psi_numeric(rn, cn)
        ks = _ks(rn, cn)
        res.update(data_type="numeric", status="ok", psi=round(psi, 4), ks_statistic=round(ks, 4),
                   ks_critical_5pct=round(_ks_critical(len(rn), len(cn)), 4),
                   ref_mean=round(_mean(rn), 4), cur_mean=round(_mean(cn), 4),
                   ref_std=round(_std(rn), 4), cur_std=round(_std(cn), 4),
                   drift_score=round(psi, 4), unparseable_current=bad)
        res["mean_shift"] = round(res["cur_mean"] - res["ref_mean"], 4)
        if bad:
            res["note"] = f"{bad} current value(s) are not numeric (e.g. '{[v for v in cur if not _is_num(v)][0]}') and were skipped"
        sample = min(len(rn), len(cn))
    else:
        psi = _psi_categorical(ref, cur)
        new = sorted(set(cur) - set(ref))
        gone = sorted(set(ref) - set(cur))
        res.update(data_type="categorical", status="ok", psi=round(psi, 4), drift_score=round(psi, 4))
        if new:
            res["new_categories"] = new[:10]
        if gone:
            res["missing_categories"] = gone[:10]
        sample = min(len(ref), len(cur))
    res["is_drifted"] = res["drift_score"] >= threshold
    res["psi_band"] = "stable" if psi < 0.1 else ("moderate_shift" if psi < 0.2 else "significant_shift")
    if sample < MIN_ROWS:
        res["low_sample"] = f"only {sample} rows on the smaller side; PSI is unreliable below {MIN_ROWS} (heuristic)"
    if res["is_drifted"]:
        if numeric:
            res["finding"] = (f"'{name}' PSI {res['psi']} >= {threshold}; mean {res['ref_mean']} -> {res['cur_mean']}, "
                              f"KS {res['ks_statistic']} (5% critical {res['ks_critical_5pct']})")
            res["fix"] = ("Check the upstream source for a unit/scale or filter change; if the shift is real, "
                          "retrain on a window that includes the current data.")
        else:
            extra = f"; new categories {res['new_categories']}" if new else ""
            res["finding"] = f"'{name}' category PSI {res['psi']} >= {threshold}{extra}"
            res["fix"] = ("Add the new categories to the encoder (or map them to 'other') and retrain; "
                          "if they are typos, clean them upstream.")
    return res


def detect_drift(ref_rows, cur_rows, columns, threshold):
    feats = [analyze_feature(c, [r.get(c) for r in ref_rows], [r.get(c) for r in cur_rows], threshold) for c in columns]
    drifted = [f for f in feats if f["is_drifted"]]
    feats.sort(key=lambda f: (-1 if f["drift_score"] is None else f["drift_score"]), reverse=True)
    return {"reference_rows": len(ref_rows), "current_rows": len(cur_rows), "threshold": threshold,
            "total_features": len(feats), "drifted_features": len(drifted),
            "drift_rate_pct": round(len(drifted) / len(feats) * 100, 1) if feats else 0.0,
            "verdict": "FIX" if drifted else "PASS", "features": feats}


def _fail(msg):
    print(f"BLOCKED: {msg}", file=sys.stderr)
    sys.exit(2)


def _read(path, label):
    if not os.path.isfile(path):
        _fail(f"{label} file not found: {path}")
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            rdr = csv.DictReader(f)
            rows = list(rdr)
            header = rdr.fieldnames or []
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        _fail(f"cannot read {label} file {path}: {e}")
    if not header or not rows:
        _fail(f"{label} file {path} has no header and data rows")
    if any(None in r for r in rows):
        _fail(f"{label} file {path} has rows with more fields than the header (not a CSV table)")
    return header, rows


def main():
    ap = argparse.ArgumentParser(description="Detect data drift between reference and current CSV files (PSI + KS).")
    ap.add_argument("--reference", required=True, help="reference/baseline CSV")
    ap.add_argument("--current", required=True, help="current/production CSV")
    ap.add_argument("--columns", nargs="*", help="columns to check (default: every reference column)")
    ap.add_argument("--threshold", type=float, default=0.2,
                    help="PSI at or above which a feature is drifted (default 0.2, common rule of thumb)")
    ap.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    if not (a.threshold > 0 and math.isfinite(a.threshold)):
        _fail("--threshold must be a positive number")
    hr, ref = _read(a.reference, "reference")
    hc, cur = _read(a.current, "current")
    cols = a.columns or hr
    unknown = [c for c in cols if c not in hr]
    if unknown:
        _fail(f"column(s) not in reference header: {', '.join(unknown)} (available: {', '.join(hr)})")
    res = detect_drift(ref, cur, cols, a.threshold)
    extra = [c for c in hc if c not in hr]
    if extra:
        res["columns_only_in_current"] = extra

    if a.json or a.format == "json":
        print(json.dumps(res, indent=2))
    else:
        print(f"Read {res['reference_rows']} reference rows and {res['current_rows']} current rows; "
              f"checked {res['total_features']} feature(s), PSI threshold {res['threshold']}")
        if extra:
            print(f"Columns only in current (not checked): {', '.join(extra)}")
        print(f"{'Feature':<24}{'Type':<13}{'PSI':>9}{'KS':>9}  Drifted")
        print("-" * 62)
        for f in res["features"]:
            psi = "-" if f.get("psi") is None else f"{f['psi']:.4f}"
            ks = "-" if f.get("ks_statistic") is None else f"{f['ks_statistic']:.4f}"
            print(f"{f['feature']:<24}{f['data_type']:<13}{psi:>9}{ks:>9}  {'YES' if f['is_drifted'] else 'no'}")
        for f in res["features"]:
            for k in ("finding", "fix", "note", "low_sample"):
                if f.get(k):
                    label = {"finding": "  !", "fix": "    fix:", "note": "    note:", "low_sample": "    caution:"}[k]
                    print(f"{label} {f[k]}")
        print()
        if res["drifted_features"]:
            print(f"FIX {res['drifted_features']} of {res['total_features']} feature(s) drifted ({res['drift_rate_pct']}%)")
        else:
            print(f"PASS no feature drifted ({res['total_features']} checked)")
    sys.exit(1 if res["drifted_features"] else 0)


if __name__ == "__main__":
    main()
