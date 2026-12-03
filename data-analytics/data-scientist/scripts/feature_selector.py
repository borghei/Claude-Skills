#!/usr/bin/env python3
"""Rank candidate features against a target and catch the ones that will mislead a model.

For each column it measures association with the target (mutual information as a share of
the target's entropy, with the Miller-Madow bias correction; plus |Pearson r| when both are
numeric) and checks for the problems that wreck models quietly:

  high    LEAKAGE            the feature alone almost determines the target: information share >= 0.8,
                             |r| >= 0.95, or (categorical target) predicting the majority class per
                             feature value removes >= 85% of the baseline error. Usually recorded after
                             the outcome
          MISSINGNESS_LEAK   whether the value is empty predicts the target (share >= 0.5): the field
                             is filled in only after the outcome
  medium  ID_LIKE            a different value on (nearly) every row: memorises rows, learns nothing
          CONSTANT           one value only
          HIGH_NULL          more than half the rows empty
  note    NEAR_CONSTANT, HIGH_CARDINALITY, WEAK_SIGNAL, IMBALANCED_TARGET

Thresholds are this tool's heuristics, stated in each finding.

Usage:
    python3 feature_selector.py churn.csv --target churned
    python3 feature_selector.py --file churn.csv --target churned --top 10 --format json

Exit codes: 0 no feature to drop or check, 1 findings, 2 unusable input (missing target, too few rows).
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter, OrderedDict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from stats_lib import InputError, read_csv, to_float  # noqa: E402

LEAK_SHARE, LEAK_R, LEAK_ERR_RED, MISSING_LEAK_SHARE, WEAK_SHARE = 0.8, 0.95, 0.85, 0.5, 0.005
ID_NAME_RE = re.compile(r"(^|_)(id|uuid|guid)$|^id_", re.I)


def entropy(labels):
    n = len(labels)
    return -sum(c / n * math.log2(c / n) for c in Counter(labels).values())


def mutual_info(x, y):
    """Miller-Madow corrected mutual information in bits (clamped at 0)."""
    n = len(x)
    joint, cx, cy = Counter(zip(x, y)), Counter(x), Counter(y)
    mi = sum(c / n * math.log2(c * n / (cx[a] * cy[b])) for (a, b), c in joint.items())
    mi -= (len(cx) - 1) * (len(cy) - 1) / (2 * n * math.log(2))
    return max(0.0, mi)


def quantile_bins(values, bins=10):
    """Equal-frequency bins; None stays 'NA'."""
    present = sorted(v for v in values if v is not None)
    if not present:
        return ["NA"] * len(values)
    cuts = sorted({present[min(len(present) - 1, int(len(present) * k / bins))] for k in range(1, bins)})
    out = []
    for v in values:
        if v is None:
            out.append("NA")
        else:
            out.append(f"b{sum(1 for c in cuts if v >= c)}")
    return out


def pearson(x, y):
    pairs = [(a, b) for a, b in zip(x, y) if a is not None and b is not None]
    if len(pairs) < 3:
        return None
    mx = sum(a for a, _ in pairs) / len(pairs)
    my = sum(b for _, b in pairs) / len(pairs)
    sxx = sum((a - mx) ** 2 for a, _ in pairs)
    syy = sum((b - my) ** 2 for _, b in pairs)
    if sxx == 0 or syy == 0:
        return None
    return sum((a - mx) * (b - my) for a, b in pairs) / math.sqrt(sxx * syy)


def finding(feature, rule, severity, problem, fix, threshold):
    return OrderedDict(feature=feature, rule=rule, severity=severity, problem=problem, fix=fix, threshold=threshold)


def analyse(header, rows, target, method):
    n = len(rows)
    if n < 20:
        raise InputError(f"only {n} rows; feature screening needs at least 20")
    t_raw = [r.get(target, "").strip() for r in rows]
    keep = [i for i, v in enumerate(t_raw) if v]
    if len(set(t_raw[i] for i in keep)) < 2:
        raise InputError(f"target '{target}' has fewer than 2 distinct values; there is nothing to predict")
    t_num = [to_float(t_raw[i]) for i in keep]
    t_numeric = all(v is not None for v in t_num) and len(set(t_num)) > 10
    t_labels = quantile_bins(t_num) if t_numeric else [t_raw[i] for i in keep]
    h_t = entropy(t_labels)
    findings, ranked = [], []
    if not t_numeric:
        counts = Counter(t_labels)
        minority, mc = min(counts.items(), key=lambda kv: kv[1])
        if mc / len(t_labels) < 0.10:
            findings.append(finding(target, "IMBALANCED_TARGET", "note",
                                    f"'{minority}' is {mc} of {len(t_labels)} rows ({100 * mc / len(t_labels):.1f}%)",
                                    "Evaluate with precision/recall or PR-AUC, not accuracy; use class weights or a "
                                    "stratified split.", "heuristic: minority class below 10%"))
    if len(keep) < n:
        findings.append(finding(target, "TARGET_MISSING", "medium",
                                f"{n - len(keep)} row(s) have no target value and are left out",
                                "Find out why the label is missing; if unlabeled rows differ (e.g. recent customers), "
                                "the model is trained on a biased sample.", "every training row needs a label"))
    for col in header:
        if col == target:
            continue
        raw = [rows[i].get(col, "").strip() for i in keep]
        present = [v for v in raw if v]
        null_rate = 1 - len(present) / len(raw)
        distinct = len(set(present))
        nums = [to_float(v) if v else None for v in raw]
        numeric = present and sum(1 for v in nums if v is not None) >= 0.9 * len(present)
        entry = OrderedDict(feature=col, type="numeric" if numeric else "categorical",
                            null_pct=round(100 * null_rate, 1), distinct=distinct, mi_share=None, abs_r=None,
                            alone_accuracy=None, decision="keep")
        ranked.append(entry)
        if distinct <= 1:
            entry["decision"] = "drop"
            findings.append(finding(col, "CONSTANT", "medium",
                                    f"one value only ('{present[0] if present else ''}')" if present else "always empty",
                                    f"Drop '{col}': it cannot separate any rows.", "a feature must vary"))
            continue
        integer_like = numeric and all(v is None or float(v).is_integer() for v in nums)
        if distinct >= 0.9 * len(present) and len(present) >= 0.9 * len(raw) and (not numeric or integer_like) \
                and (ID_NAME_RE.search(col) or not numeric):
            entry["decision"] = "drop"
            findings.append(finding(col, "ID_LIKE", "medium",
                                    f"{distinct} distinct values in {len(present)} rows, e.g. '{present[0]}'",
                                    f"Drop '{col}': an identifier lets a model memorise rows. If it encodes something "
                                    "real (signup order, region code), extract that as its own feature.",
                                    "distinct values >= 90% of rows"))
            continue
        top_share = Counter(present).most_common(1)[0][1] / len(present)
        if top_share >= 0.99:
            findings.append(finding(col, "NEAR_CONSTANT", "note",
                                    f"{100 * top_share:.1f}% of rows hold one value",
                                    f"Keep '{col}' only if the rare value matters; otherwise drop it.",
                                    "heuristic: top value >= 99%"))
        labels = quantile_bins(nums) if numeric else [v or "NA" for v in raw]
        share = mutual_info(labels, t_labels) / h_t if h_t else 0.0
        entry["mi_share"] = round(share, 4)
        if numeric and t_numeric:
            r = pearson(nums, t_num)
            entry["abs_r"] = round(abs(r), 4) if r is not None else None
        elif numeric and not t_numeric and len(set(t_labels)) == 2:
            pos = sorted(set(t_labels))[-1]
            r = pearson(nums, [1.0 if t == pos else 0.0 for t in t_labels])
            entry["abs_r"] = round(abs(r), 4) if r is not None else None
        err_red = 0.0
        if not t_numeric and len(set(labels)) <= 50:
            by_val = {}
            for lab, t in zip(labels, t_labels):
                by_val.setdefault(lab, Counter())[t] += 1
            acc = sum(c.most_common(1)[0][1] for c in by_val.values()) / len(t_labels)
            base = Counter(t_labels).most_common(1)[0][1] / len(t_labels)
            entry["alone_accuracy"] = round(acc, 4)
            err_red = (acc - base) / (1 - base) if base < 1 else 0.0
        miss = [1 if not v else 0 for v in raw]
        miss_share = mutual_info(miss, t_labels) / h_t if 0 < sum(miss) < len(miss) and h_t else 0.0
        if miss_share >= MISSING_LEAK_SHARE:
            entry["decision"] = "check"
            empty_t = Counter(t for t, m in zip(t_labels, miss) if m)
            filled_t = Counter(t for t, m in zip(t_labels, miss) if not m)
            findings.append(finding(col, "MISSINGNESS_LEAK", "high",
                                    f"whether '{col}' is empty predicts '{target}' (share {miss_share:.2f}): empty rows "
                                    f"are {dict(empty_t)}, filled rows are {dict(filled_t)}",
                                    f"Drop '{col}' unless it is filled in before the moment of prediction; it looks "
                                    f"like it is written after '{target}' happens.",
                                    f"missingness information share >= {MISSING_LEAK_SHARE} (heuristic)"))
        elif share >= LEAK_SHARE or (entry["abs_r"] or 0) >= LEAK_R or err_red >= LEAK_ERR_RED:
            entry["decision"] = "check"
            by_val = {}
            for lab, t in zip(labels, t_labels):
                by_val.setdefault(lab, Counter())[t] += 1
            sample = "; ".join(f"{k}: {dict(v)}" for k, v in list(by_val.items())[:3])
            findings.append(finding(col, "LEAKAGE", "high",
                                    f"'{col}' alone almost determines '{target}' (share {share:.2f}"
                                    + (f", |r| {entry['abs_r']}" if entry["abs_r"] is not None else "")
                                    + (f"; alone it classifies {100 * entry['alone_accuracy']:.1f}% of rows correctly vs "
                                       f"{100 * Counter(t_labels).most_common(1)[0][1] / len(t_labels):.1f}% by always "
                                       "guessing the majority" if entry["alone_accuracy"] is not None else "")
                                    + f"); target by value: {sample}",
                                    f"Confirm '{col}' is known before the prediction is made. If it is recorded after "
                                    f"(refunds, cancellation fields, outcome-derived flags), drop it and retrain.",
                                    f"information share >= {LEAK_SHARE}, |r| >= {LEAK_R}, or >= {int(LEAK_ERR_RED * 100)}% "
                                    "of the majority-guess error removed (heuristic)"))
        if null_rate > 0.5 and entry["decision"] == "keep":
            entry["decision"] = "check"
            findings.append(finding(col, "HIGH_NULL", "medium", f"{100 * null_rate:.1f}% of rows are empty",
                                    f"Drop '{col}', or keep it with an explicit '{col}_missing' 0/1 flag and a "
                                    "documented fill value.", "more than 50% empty"))
        if not numeric and distinct > 50 and distinct > 0.1 * len(present) and entry["decision"] == "keep":
            findings.append(finding(col, "HIGH_CARDINALITY", "note",
                                    f"{distinct} levels; mutual information is inflated by many small levels",
                                    f"Group levels with fewer than ~30 rows into 'other' before encoding '{col}'.",
                                    "heuristic: > 50 levels"))
        if share < WEAK_SHARE and entry["decision"] == "keep" and (entry["abs_r"] or 0) < 0.05:
            entry["decision"] = "weak"
            findings.append(finding(col, "WEAK_SIGNAL", "note",
                                    f"almost no association with '{target}' on its own (share {share:.4f})",
                                    f"Keep '{col}' only if it helps in combination (check with permutation "
                                    "importance on a held-out set).", f"information share < {WEAK_SHARE} (heuristic)"))
    key = (lambda e: e["abs_r"] or 0) if method == "correlation" else (lambda e: e["mi_share"] or 0)
    order = {"keep": 0, "weak": 1, "check": 2, "drop": 3}
    ranked.sort(key=lambda e: (order[e["decision"]], -key(e)))
    sev = {"high": 0, "medium": 1, "note": 2}
    findings.sort(key=lambda f: sev[f["severity"]])
    return ranked, findings, {"rows": n, "labeled_rows": len(keep), "features": len(header) - 1,
                              "target": target, "target_type": "numeric" if t_numeric else "categorical",
                              "target_classes": None if t_numeric else dict(Counter(t_labels))}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Rank features against a target and flag leakage, ID-like, constant and mostly-empty columns.",
        epilog="Exit codes: 0 nothing to drop or check, 1 findings, 2 unusable input.")
    parser.add_argument("input", nargs="?", help="CSV with one row per example")
    parser.add_argument("--file", help="same as the positional input")
    parser.add_argument("--target", required=True, help="column to predict")
    parser.add_argument("--top", type=int, help="show only the top N ranked features")
    parser.add_argument("--method", choices=["all", "correlation", "mutual_info"], default="all",
                        help="ranking key: mutual information (all, mutual_info) or |r| (correlation)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    args = parser.parse_args()
    path = args.input or args.file
    try:
        if not path:
            raise InputError("give a CSV file, e.g. feature_selector.py churn.csv --target churned")
        header, rows = read_csv(path)
        if args.target not in header:
            raise InputError(f"target '{args.target}' not found; columns are: {', '.join(header)}")
        ranked, findings, read = analyse(header, rows, args.target, args.method)
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    acting = [f for f in findings if f["severity"] != "note"]
    verdict = (f"FIX {len(acting)} feature issue(s) before training" if acting
               else "PASS: no feature to drop or check") + (f" + {len(findings) - len(acting)} note(s)"
                                                            if len(findings) > len(acting) else "")
    shown = ranked[:args.top] if args.top else ranked
    table = ["| Rank | Feature | Type | Empty % | Distinct | MI share | abs r | Alone acc. | Decision |",
             "|---|---|---|---|---|---|---|---|---|"]
    for i, e in enumerate(shown, 1):
        table.append(f"| {i} | {e['feature']} | {e['type']} | {e['null_pct']} | {e['distinct']} | "
                     f"{'-' if e['mi_share'] is None else e['mi_share']} | {'-' if e['abs_r'] is None else e['abs_r']} | "
                     f"{'-' if e['alone_accuracy'] is None else e['alone_accuracy']} | "
                     f"{e['decision']} |")
    rep = OrderedDict(verdict=verdict, read=read, ranking=shown, findings=acting,
                      notes=[f for f in findings if f["severity"] == "note"],
                      next_actions=[f"{f['feature']}: {f['fix']}" for f in acting[:3]],
                      ranking_table_markdown="\n".join(table), exit_code=1 if acting else 0)
    if args.json or args.format == "json":
        print(json.dumps(rep, indent=2))
        return rep["exit_code"]
    print(verdict)
    print(f"Read {read['rows']} rows ({read['labeled_rows']} labeled), {read['features']} candidate features, "
          f"target '{read['target']}' ({read['target_type']}" +
          (f": {read['target_classes']})" if read["target_classes"] else ")"))
    print("MI share = mutual information with the target / target entropy (0 = none, 1 = determines it).\n")
    print(rep["ranking_table_markdown"])
    for title, items in (("Findings", acting), ("Notes", rep["notes"])):
        if items:
            print(f"\n## {title}")
        for i, f in enumerate(items, 1):
            print(f"\n{i}. [{f['severity']}] {f['feature']}: {f['rule']}")
            print(f"   Problem: {f['problem']}")
            print(f"   Rule:    {f['threshold']}")
            print(f"   Fix:     {f['fix']}")
    if rep["next_actions"]:
        print("\n## Next actions")
        for i, a in enumerate(rep["next_actions"], 1):
            print(f"{i}. {a}")
    return rep["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
