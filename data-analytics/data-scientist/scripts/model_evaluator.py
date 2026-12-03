#!/usr/bin/env python3
"""Evaluate a model from its predictions file and say whether it beats doing nothing.

Classification (0/1 label + score or predicted class): confusion matrix at the threshold,
accuracy against the majority-class baseline, precision, recall, F1, ROC-AUC with a 95% CI
(Hanley & McNeil, 1982), average precision, Brier score against the base-rate predictor,
calibration by score quintile, and the F1-best threshold.
Regression (numeric label + numeric prediction): MAE, RMSE, R^2, bias, MAPE, and the MAE of
always predicting the mean.

Findings: BELOW_BASELINE, NO_SKILL, INVERTED_SCORES, SUSPICIOUSLY_PERFECT, WORSE_THAN_BASE_RATE,
MISCALIBRATED, THRESHOLD, FEW_POSITIVES (classification); WORSE_THAN_MEAN, BIASED (regression).

Usage:
    python3 model_evaluator.py predictions.csv
    python3 model_evaluator.py --file preds.csv --label-col churned --score-col p_churn --threshold 0.3
    python3 model_evaluator.py preds.csv --task regression --label-col revenue --score-col predicted --format json

Exit codes: 0 the model beats its baseline with no finding to act on, 1 findings, 2 unusable input.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import OrderedDict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from stats_lib import InputError, read_csv, require_columns, to_binary, to_float  # noqa: E402


def finding(rule, severity, problem, fix, threshold):
    return OrderedDict(rule=rule, severity=severity, problem=problem, fix=fix, threshold=threshold)


def auc_rank(y, s):
    """ROC-AUC as the Mann-Whitney probability, ties counted half."""
    order = sorted(range(len(s)), key=lambda i: s[i])
    ranks = [0.0] * len(s)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and s[order[j + 1]] == s[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    n1 = sum(y)
    n0 = len(y) - n1
    return (sum(r for r, t in zip(ranks, y) if t) - n1 * (n1 + 1) / 2) / (n1 * n0)


def average_precision(y, s):
    pairs = sorted(zip(s, y), key=lambda x: -x[0])
    tp, ap, total = 0, 0.0, sum(y)
    for k, (_, t) in enumerate(pairs, 1):
        if t:
            tp += 1
            ap += tp / k
    return ap / total if total else 0.0


def confusion(y, pred):
    tp = sum(1 for a, b in zip(y, pred) if a and b)
    fp = sum(1 for a, b in zip(y, pred) if not a and b)
    fn = sum(1 for a, b in zip(y, pred) if a and not b)
    tn = len(y) - tp - fp - fn
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    return OrderedDict(tp=tp, fp=fp, fn=fn, tn=tn, accuracy=round((tp + tn) / len(y), 4),
                       precision=round(prec, 4), recall=round(rec, 4), f1=round(f1, 4),
                       specificity=round(tn / (tn + fp), 4) if tn + fp else None)


def classification(rows, args):
    y, s, pred, skipped = [], [], [], []
    for i, r in enumerate(rows, 2):
        yt = to_binary(r.get(args.label_col, ""))
        sc = to_float(r.get(args.score_col, "")) if args.score_col else None
        pc = to_binary(r.get(args.pred_col, "")) if args.pred_col else None
        if yt is None or (args.score_col and sc is None) or (args.pred_col and not args.score_col and pc is None):
            skipped.append(i)
            continue
        y.append(yt)
        s.append(sc)
        pred.append(pc if args.pred_col else int(sc >= args.threshold))
    if len(skipped) > 0.5 * len(rows):
        line = skipped[0]
        r = rows[line - 2]
        raise InputError(f"{len(skipped)} of {len(rows)} rows have no usable label/score (line {line}: "
                         f"{args.label_col}='{r.get(args.label_col, '')}', {args.score_col}='{r.get(args.score_col, '')}'); "
                         "labels must be 0/1 (or true/false, yes/no) and scores numeric")
    n, pos = len(y), sum(y)
    if pos == 0 or pos == n:
        raise InputError(f"every usable row has label {y[0]}: a classifier cannot be evaluated on one class")
    findings = []
    prev = pos / n
    base_acc = max(prev, 1 - prev)
    cm = confusion(y, pred)
    m = OrderedDict(rows=n, skipped_rows=len(skipped), positives=pos, prevalence=round(prev, 4),
                    threshold=args.threshold if not args.pred_col else None,
                    majority_baseline_accuracy=round(base_acc, 4), **cm)
    if cm["accuracy"] <= base_acc:
        findings.append(finding("BELOW_BASELINE", "high",
                                f"accuracy {cm['accuracy']} is not above the {base_acc:.4f} of always predicting the "
                                f"majority class ({'1' if prev > 0.5 else '0'})",
                                "Do not ship on accuracy. Compare models on recall/precision at the operating point "
                                "or PR-AUC, and pick the threshold on validation data (see THRESHOLD).",
                                "a model must beat the majority-class baseline"))
    if args.score_col:
        auc = auc_rank(y, s)
        q1, q2 = auc / (2 - auc), 2 * auc * auc / (1 + auc)
        se = math.sqrt((auc * (1 - auc) + (pos - 1) * (q1 - auc * auc) + (n - pos - 1) * (q2 - auc * auc))
                       / (pos * (n - pos)))
        lo, hi = max(0.0, auc - 1.96 * se), min(1.0, auc + 1.96 * se)
        m["roc_auc"] = round(auc, 4)
        m["roc_auc_ci95"] = [round(lo, 4), round(hi, 4)]
        m["average_precision"] = round(average_precision(y, s), 4)
        m["average_precision_no_skill"] = round(prev, 4)
        if auc >= 0.99:
            findings.append(finding("SUSPICIOUSLY_PERFECT", "high", f"ROC-AUC {auc:.4f} is near perfect",
                                    "Check for target leakage (run feature_selector.py on the training table) and for "
                                    "evaluation rows that were also in training.", "heuristic: AUC >= 0.99"))
        elif hi < 0.5:
            findings.append(finding("INVERTED_SCORES", "high",
                                    f"ROC-AUC {auc:.4f} (95% CI {lo:.4f} to {hi:.4f}) is below 0.5",
                                    "Scores run the wrong way: check which class is positive and whether the score "
                                    "column is P(class 1). 1 - score would give AUC "
                                    f"{1 - auc:.4f}.", "AUC CI entirely below 0.5"))
        elif lo <= 0.5:
            findings.append(finding("NO_SKILL", "high",
                                    f"ROC-AUC {auc:.4f} with 95% CI {lo:.4f} to {hi:.4f} includes 0.5 (random ranking)",
                                    "The model's ranking is not distinguishable from chance on this data. Get more "
                                    "evaluation rows or better features before any threshold work.",
                                    "AUC 95% CI must exclude 0.5 (Hanley & McNeil, 1982)"))
        probs = all(0.0 <= v <= 1.0 for v in s)
        if probs:
            brier = sum((v - t) ** 2 for v, t in zip(s, y)) / n
            brier_base = prev * (1 - prev)
            m["brier"] = round(brier, 4)
            m["brier_base_rate"] = round(brier_base, 4)
            m["mean_score"] = round(sum(s) / n, 4)
            order = sorted(range(n), key=lambda i: s[i])
            bins = []
            for k in range(5):
                idx = order[k * n // 5:(k + 1) * n // 5]
                if idx:
                    bins.append(OrderedDict(quintile=k + 1, rows=len(idx),
                                            mean_score=round(sum(s[i] for i in idx) / len(idx), 4),
                                            observed_rate=round(sum(y[i] for i in idx) / len(idx), 4)))
            m["calibration"] = bins
            gap = max(abs(b["mean_score"] - b["observed_rate"]) for b in bins)
            if brier >= brier_base:
                findings.append(finding("WORSE_THAN_BASE_RATE", "high",
                                        f"Brier score {brier:.4f} is no better than {brier_base:.4f} from predicting "
                                        f"{prev:.4f} for everyone", "The probabilities add nothing: recalibrate "
                                        "(Platt or isotonic on validation data) or use scores only for ranking.",
                                        "Brier must be below the base-rate Brier"))
            elif gap > 0.1:
                worst = max(bins, key=lambda b: abs(b["mean_score"] - b["observed_rate"]))
                findings.append(finding("MISCALIBRATED", "medium",
                                        f"in score quintile {worst['quintile']} the mean score is {worst['mean_score']} "
                                        f"but the observed rate is {worst['observed_rate']}",
                                        "Recalibrate on validation data (Platt scaling or isotonic regression) before "
                                        "using the scores as probabilities.",
                                        "heuristic: score vs observed gap above 0.10 in any quintile"))
        else:
            findings.append(finding("SCORES_NOT_PROBABILITIES", "note",
                                    f"scores range {min(s)} to {max(s)}, outside 0 to 1",
                                    "Brier and calibration were skipped; pass probabilities if you need them.",
                                    "probabilities lie in [0, 1]"))
        if not args.pred_col:
            best = max(sorted(set(round(v, 4) for v in s)),
                       key=lambda t: confusion(y, [int(v >= t) for v in s])["f1"])
            best_f1 = confusion(y, [int(v >= best) for v in s])["f1"]
            m["best_f1_threshold"] = best
            m["best_f1"] = best_f1
            if best_f1 - cm["f1"] >= 0.05:
                findings.append(finding("THRESHOLD", "note",
                                        f"threshold {args.threshold} gives F1 {cm['f1']}; {best} would give {best_f1} "
                                        "on this data",
                                        f"Choose the threshold on a validation set (not this evaluation set) from the "
                                        f"cost of a false positive vs a false negative; {best} is the F1-best value here.",
                                        "heuristic: F1 gain >= 0.05 available"))
    if pos < 30 or n - pos < 30:
        findings.append(finding("FEW_POSITIVES", "medium",
                                f"only {min(pos, n - pos)} rows in the smaller class; every metric here has a wide interval",
                                "Evaluate on more labelled rows before comparing models.",
                                "heuristic: at least 30 rows per class"))
    return m, findings


def regression(rows, args):
    y, p, skipped = [], [], 0
    for r in rows:
        a, b = to_float(r.get(args.label_col, "")), to_float(r.get(args.score_col, ""))
        if a is None or b is None:
            skipped += 1
            continue
        y.append(a)
        p.append(b)
    if len(y) < 10:
        raise InputError(f"only {len(y)} rows with a numeric label and prediction; need at least 10")
    n = len(y)
    mean_y = sum(y) / n
    res = [b - a for a, b in zip(y, p)]
    mae = sum(abs(e) for e in res) / n
    rmse = math.sqrt(sum(e * e for e in res) / n)
    ss_tot = sum((a - mean_y) ** 2 for a in y)
    r2 = 1 - sum(e * e for e in res) / ss_tot if ss_tot else None
    base_mae = sum(abs(a - mean_y) for a in y) / n
    nz = [(a, b) for a, b in zip(y, p) if a != 0]
    mape = sum(abs((b - a) / a) for a, b in nz) / len(nz) if nz else None
    bias = sum(res) / n
    m = OrderedDict(rows=n, skipped_rows=skipped, mae=round(mae, 4), rmse=round(rmse, 4),
                    r2=round(r2, 4) if r2 is not None else None, bias_mean_residual=round(bias, 4),
                    mape_pct=round(100 * mape, 2) if mape is not None else None,
                    mean_predictor_mae=round(base_mae, 4), zero_labels_excluded_from_mape=n - len(nz))
    findings = []
    if r2 is not None and r2 <= 0:
        findings.append(finding("WORSE_THAN_MEAN", "high",
                                f"R^2 {r2:.4f}: predicting the mean ({mean_y:.4g}) for every row does at least as well "
                                f"(MAE {base_mae:.4g} vs model {mae:.4g})",
                                "Check that predictions and labels are aligned row by row and in the same units, then "
                                "revisit features.", "R^2 must be above 0"))
    if abs(bias) > 0.1 * (sum(abs(a) for a in y) / n):
        findings.append(finding("BIASED", "medium",
                                f"mean residual {bias:+.4g}: the model {'over' if bias > 0 else 'under'}-predicts on "
                                "average by more than 10% of the mean |label|",
                                "Look for a shift between training and evaluation periods; subtract the bias only "
                                "after confirming it is stable.", "heuristic: |bias| <= 10% of mean |label|"))
    if n - len(nz):
        findings.append(finding("MAPE_ZEROS", "note", f"{n - len(nz)} label(s) are 0 and are left out of MAPE",
                                "Report MAE or a weighted percentage error (WAPE) instead of MAPE.",
                                "MAPE is undefined at 0"))
    return m, findings


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate a model from a predictions CSV against its no-skill baseline.",
        epilog="Exit codes: 0 beats the baseline with nothing to act on, 1 findings, 2 unusable input.")
    parser.add_argument("input", nargs="?", help="CSV with one row per prediction")
    parser.add_argument("--file", help="same as the positional input")
    parser.add_argument("--label-col", default="y_true", help="true label column (default y_true)")
    parser.add_argument("--score-col", default="y_score", help="score/probability (or numeric prediction) column")
    parser.add_argument("--pred-col", help="predicted class column (classification without scores)")
    parser.add_argument("--threshold", type=float, default=0.5, help="score threshold for class 1 (default 0.5)")
    parser.add_argument("--task", choices=["auto", "classification", "regression"], default="auto")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    args = parser.parse_args()
    path = args.input or args.file
    try:
        if not path:
            raise InputError("give a predictions CSV, e.g. model_evaluator.py preds.csv")
        header, rows = read_csv(path)
        if args.pred_col and args.score_col not in header:
            args.score_col = None
        require_columns(header, args.label_col, args.score_col, args.pred_col)
        task = args.task
        if task == "auto":
            labels = [r.get(args.label_col, "") for r in rows if r.get(args.label_col, "").strip()]
            task = "classification" if labels and sum(to_binary(v) is not None for v in labels) >= 0.5 * len(labels) \
                or not labels else "regression"
        metrics, findings = (classification if task == "classification" else regression)(rows, args)
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    acting = [f for f in findings if f["severity"] != "note"]
    verdict = (f"FIX {len(acting)} issue(s) before relying on this model" if acting
               else "PASS: the model beats its no-skill baseline")
    rep = OrderedDict(verdict=verdict, task=task, source=path, metrics=metrics, findings=acting,
                      notes=[f for f in findings if f["severity"] == "note"],
                      next_actions=[f"{f['rule']}: {f['fix']}" for f in acting[:3]], exit_code=1 if acting else 0)
    table = ["| Metric | Value |", "|---|---|"]
    for k, v in metrics.items():
        if k != "calibration":
            table.append(f"| {k} | {v} |")
    rep["metrics_table_markdown"] = "\n".join(table)
    if args.json or args.format == "json":
        print(json.dumps(rep, indent=2))
        return rep["exit_code"]
    print(verdict)
    print(f"Read {metrics['rows']} rows from {path} ({metrics['skipped_rows']} skipped); task: {task}.\n")
    print(rep["metrics_table_markdown"])
    if metrics.get("calibration"):
        print("\nCalibration by score quintile:")
        print("| Quintile | Rows | Mean score | Observed rate |\n|---|---|---|---|")
        for b in metrics["calibration"]:
            print(f"| {b['quintile']} | {b['rows']} | {b['mean_score']} | {b['observed_rate']} |")
    for title, items in (("Findings", acting), ("Notes", rep["notes"])):
        if items:
            print(f"\n## {title}")
        for i, f in enumerate(items, 1):
            print(f"\n{i}. [{f['severity']}] {f['rule']}")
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
