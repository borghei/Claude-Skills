#!/usr/bin/env python3
"""Estimate realtime vs. batch LLM cost and decide whether to batch.

Standard library only, no network. Every price and the batch discount are
supplied by the user (flags or --input JSON); nothing is defaulted, because a
made-up price gives a made-up answer.

Exit codes: 0 batch is appropriate and saves money, 1 findings (do not batch,
or no saving), 2 unusable input.
"""

import argparse
import json
import math
import sys

PER = 1_000_000
INTERACTIVE = {"realtime"}
BATCHABLE = {"minutes", "hours", "days"}
FIELDS = {
    "requests": int, "avg_input_tokens": int, "avg_output_tokens": int,
    "realtime_input_price": float, "realtime_output_price": float,
    "batch_discount": float, "latency_tolerance": str,
}


class InputError(Exception):
    pass


def load_inputs(args):
    vals = {}
    if args.input:
        try:
            with open(args.input, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError) as exc:
            raise InputError("cannot read {}: {}".format(args.input, exc))
        if not isinstance(data, dict):
            raise InputError("{} must hold a JSON object".format(args.input))
        vals.update({k: v for k, v in data.items() if k in FIELDS})
    for k in FIELDS:
        v = getattr(args, k)
        if v is not None:
            vals[k] = v
    missing = [k for k in FIELDS if k not in vals]
    if missing:
        raise InputError("missing input(s): {} (give flags or --input JSON)".format(
            ", ".join(missing)))
    out = {}
    for k, typ in FIELDS.items():
        try:
            if typ is int and isinstance(vals[k], float) and vals[k] != int(vals[k]):
                raise ValueError
            out[k] = typ(vals[k]) if not isinstance(vals[k], bool) else None
            if out[k] is None:
                raise ValueError
        except (TypeError, ValueError, OverflowError):
            raise InputError("{} has an invalid value: {!r}".format(k, vals[k]))
    for k, v in out.items():
        if isinstance(v, float) and not math.isfinite(v):
            raise InputError("{} must be a finite number, got {!r}".format(k, v))
    if out["latency_tolerance"] not in INTERACTIVE | BATCHABLE:
        raise InputError("latency_tolerance must be one of {}".format(
            ", ".join(sorted(INTERACTIVE | BATCHABLE))))
    if out["requests"] <= 0:
        raise InputError("requests must be positive")
    if out["avg_input_tokens"] < 0 or out["avg_output_tokens"] < 0 or \
            out["avg_input_tokens"] + out["avg_output_tokens"] == 0:
        raise InputError("token counts must be non-negative and not both zero")
    if out["realtime_input_price"] < 0 or out["realtime_output_price"] < 0 or \
            out["realtime_input_price"] + out["realtime_output_price"] == 0:
        raise InputError("prices (per 1M tokens) must be non-negative and not both zero")
    if not 0.0 <= out["batch_discount"] < 1.0:
        raise InputError("batch_discount must be in [0, 1), e.g. 0.5 for half price")
    return out


def estimate(i):
    tin = i["requests"] * i["avg_input_tokens"]
    tout = i["requests"] * i["avg_output_tokens"]
    rin = tin / PER * i["realtime_input_price"]
    rout = tout / PER * i["realtime_output_price"]
    rt = rin + rout
    bt = rt * (1.0 - i["batch_discount"])
    sav = rt - bt
    pct = sav / rt * 100.0
    findings = []
    tol = i["latency_tolerance"]
    if tol in INTERACTIVE:
        verdict = "realtime"
        findings.append({
            "rule": "latency tolerance is 'realtime'",
            "input": "latency_tolerance={}".format(tol),
            "threshold": "batch results arrive in minutes to hours, not milliseconds",
            "fix": "Keep this workload on realtime/streaming. Re-run with "
                   "--latency-tolerance minutes|hours only if no person waits on each answer.",
        })
    elif i["batch_discount"] == 0.0:
        verdict = "realtime"
        findings.append({
            "rule": "no batch discount supplied",
            "input": "batch_discount=0",
            "threshold": "batch only pays if the discount is above 0",
            "fix": "Confirm your provider's batch discount and re-run with --batch-discount <fraction>.",
        })
    else:
        verdict = "batch"
    return {
        "verdict": verdict,
        "read": dict(i),
        "totals": {"input_tokens": tin, "output_tokens": tout},
        "realtime_cost": {"input": round(rin, 4), "output": round(rout, 4), "total": round(rt, 4)},
        "batch_cost": {"total": round(bt, 4), "discount": i["batch_discount"]},
        "savings": {"absolute": round(sav, 4), "percent": round(pct, 2)},
        "findings": findings,
        "next_actions": (
            ["Pilot a few hundred items, then plan chunks with scripts/batch_job_planner.py."]
            if verdict == "batch" else
            ["Stay on realtime for this workload.",
             "Batch only the non-interactive parts (evals, backfills) and cost them separately."]),
    }


def text(r):
    i = r["read"]
    L = ["Batch vs. Realtime Cost Estimate",
         "Read: {:,} requests, {:,} in / {:,} out tokens each, ${} / ${} per 1M, discount {:.0%}, tolerance {}".format(
             i["requests"], i["avg_input_tokens"], i["avg_output_tokens"],
             i["realtime_input_price"], i["realtime_output_price"],
             i["batch_discount"], i["latency_tolerance"]),
         "Realtime: ${:,.2f}  (input ${:,.2f}, output ${:,.2f})".format(
             r["realtime_cost"]["total"], r["realtime_cost"]["input"], r["realtime_cost"]["output"]),
         "Batch:    ${:,.2f}".format(r["batch_cost"]["total"]),
         "Saving if batched: ${:,.2f} ({:.1f}%)".format(
             r["savings"]["absolute"], r["savings"]["percent"])]
    for f in r["findings"]:
        L.append("FINDING: {} [{}] threshold: {}".format(f["rule"], f["input"], f["threshold"]))
        L.append("  fix: " + f["fix"])
    L.append("Next: " + " ".join(r["next_actions"]))
    if r["verdict"] == "batch":
        L.append("PASS: batch recommended, saves ${:,.2f}".format(r["savings"]["absolute"]))
    else:
        L.append("FIX {} issue(s): realtime recommended".format(len(r["findings"])))
    return "\n".join(L)


def main(argv=None):
    p = argparse.ArgumentParser(
        description="Estimate realtime vs. batch LLM cost. Prices are per 1M tokens and must be "
                    "supplied by you. Exit 0 batch, 1 realtime/findings, 2 bad input.")
    p.add_argument("--input", help="JSON file with the same keys as the flags (snake_case).")
    p.add_argument("--requests", type=int)
    p.add_argument("--avg-input-tokens", dest="avg_input_tokens", type=int)
    p.add_argument("--avg-output-tokens", dest="avg_output_tokens", type=int)
    p.add_argument("--realtime-input-price", dest="realtime_input_price", type=float,
                   help="Your realtime input price per 1M tokens.")
    p.add_argument("--realtime-output-price", dest="realtime_output_price", type=float,
                   help="Your realtime output price per 1M tokens.")
    p.add_argument("--batch-discount", dest="batch_discount", type=float,
                   help="Fractional batch discount, 0 <= d < 1 (0.5 = half price).")
    p.add_argument("--latency-tolerance", dest="latency_tolerance",
                   choices=sorted(INTERACTIVE | BATCHABLE))
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="Alias for --format json.")
    args = p.parse_args(argv)
    try:
        r = estimate(load_inputs(args))
    except InputError as exc:
        print("error: {}".format(exc), file=sys.stderr)
        return 2
    if args.json or args.format == "json":
        print(json.dumps(r, indent=2))
    else:
        print(text(r))
    return 0 if r["verdict"] == "batch" else 1


if __name__ == "__main__":
    sys.exit(main())
