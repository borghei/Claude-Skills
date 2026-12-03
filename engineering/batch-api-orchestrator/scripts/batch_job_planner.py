#!/usr/bin/env python3
"""Plan a bulk LLM batch job: chunking, idempotency keys, retries, reconciliation.

Standard library only, no network. Checks the plan against a provider request
limit that YOU pass (--provider-max-requests); no limit is assumed.

Exit codes: 0 plan is sound, 1 findings about the plan, 2 unusable input.
"""

import argparse
import json
import math
import sys

RETRY = {
    "none": "Do not retry; failed items go straight to the dead-letter set.",
    "fixed": "Retry failed items with a constant backoff.",
    "exponential": "Retry failed items with exponentially growing backoff.",
}
GIANT_CHUNK = 1000  # internal heuristic, not a vendor figure


class InputError(Exception):
    pass


def plan(a):
    total, size = a.total_items, a.max_batch_size
    n = math.ceil(total / size)
    chunks = []
    for idx in range(n):
        start = idx * size
        count = min(size, total - start)
        chunks.append({
            "chunk_id": "chunk-{:04d}".format(idx),
            "index_start": start, "index_end": start + count - 1, "item_count": count,
            "idempotency_key_prefix": "{}::chunk-{:04d}::v{}".format(a.job_id, idx, a.job_version),
        })
    findings = []
    lim = a.provider_max_requests
    if lim is not None and size > lim:
        findings.append({
            "rule": "batch size exceeds provider request limit",
            "input": "--max-batch-size {}".format(size),
            "threshold": "--provider-max-requests {}".format(lim),
            "fix": "Use --max-batch-size {} or lower ({} chunks of at most {}).".format(
                lim, math.ceil(total / lim), lim),
        })
    if n == 1 and total >= GIANT_CHUNK:
        findings.append({
            "rule": "whole job in a single chunk (heuristic: >= {} items)".format(GIANT_CHUNK),
            "input": "--total-items {} with --max-batch-size {}".format(total, size),
            "threshold": "one bad prompt or schema error fails the entire run",
            "fix": "Use --max-batch-size {} to get {} chunks and pilot the first one.".format(
                max(1, total // 10), math.ceil(total / max(1, total // 10))),
        })
    if a.retry_policy == "none":
        findings.append({
            "rule": "retry policy 'none'",
            "input": "--retry-policy none",
            "threshold": "transient per-item failures are normal in bulk jobs",
            "fix": "Use --retry-policy exponential --max-retries 3.",
        })
    verdict = "FIX" if findings else "PASS"
    return {
        "verdict": verdict,
        "read": {"total_items": total, "max_batch_size": size, "retry_policy": a.retry_policy,
                 "max_retries": a.max_retries, "job_id": a.job_id, "job_version": a.job_version,
                 "provider_max_requests": lim},
        "chunking": {"num_chunks": n, "last_chunk_size": chunks[-1]["item_count"], "chunks": chunks},
        "idempotency": {
            "scheme": "per-item key = hash(job_id, job_version, item_index, input_payload)",
            "key_prefix_example": chunks[0]["idempotency_key_prefix"]},
        "retry": {"policy": a.retry_policy, "description": RETRY[a.retry_policy],
                  "max_retries": 0 if a.retry_policy == "none" else a.max_retries,
                  "scope": "per item: re-enqueue failed request ids only, never the whole chunk"},
        "reconciliation": {
            "match_by": "custom_id echoed in each result, never output order",
            "dead_letter": "results with no request, and requests with no result",
            "done_when": "all chunks terminal and matched + dead_letter == {}".format(total)},
        "completion_signal": "polling" if n <= 50 else "callback",
        "findings": findings,
        "next_actions": ["Run a pilot chunk of a few hundred items and check reconciliation counts."],
    }


def text(r):
    c = r["chunking"]
    L = ["Batch Job Plan",
         "Read: {total_items:,} items, max {max_batch_size:,} per chunk, retry {retry_policy}".format(**r["read"]),
         "Chunks: {} (last chunk {} items)".format(c["num_chunks"], c["last_chunk_size"])]
    for ch in c["chunks"][:3]:
        L.append("  {chunk_id}: items {index_start}-{index_end} key {idempotency_key_prefix}".format(**ch))
    if c["num_chunks"] > 3:
        L.append("  ... {} more (see --format json)".format(c["num_chunks"] - 3))
    L.append("Idempotency: " + r["idempotency"]["scheme"])
    L.append("Retry: {} (max {}), {}".format(r["retry"]["policy"], r["retry"]["max_retries"], r["retry"]["scope"]))
    L.append("Reconcile: match by {}; done when {}".format(
        r["reconciliation"]["match_by"], r["reconciliation"]["done_when"]))
    L.append("Completion: {}".format(r["completion_signal"]))
    for f in r["findings"]:
        L.append("FINDING: {} [{}] threshold: {}".format(f["rule"], f["input"], f["threshold"]))
        L.append("  fix: " + f["fix"])
    L.append("Next: " + r["next_actions"][0])
    L.append("PASS" if r["verdict"] == "PASS" else "FIX {} issue(s)".format(len(r["findings"])))
    return "\n".join(L)


def main(argv=None):
    p = argparse.ArgumentParser(
        description="Plan a bulk LLM batch job. Exit 0 sound, 1 findings, 2 bad input.")
    p.add_argument("--total-items", type=int, required=True)
    p.add_argument("--max-batch-size", type=int, required=True,
                   help="Max items per chunk (provider limit and/or blast-radius cap).")
    p.add_argument("--provider-max-requests", type=int,
                   help="Your provider's per-batch request limit; checked if given.")
    p.add_argument("--retry-policy", default="exponential", choices=sorted(RETRY))
    p.add_argument("--max-retries", type=int, default=3)
    p.add_argument("--job-id", default="job")
    p.add_argument("--job-version", type=int, default=1)
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="Alias for --format json.")
    a = p.parse_args(argv)
    bad = None
    if a.total_items <= 0:
        bad = "--total-items must be positive"
    elif a.max_batch_size <= 0:
        bad = "--max-batch-size must be positive"
    elif a.max_retries < 0:
        bad = "--max-retries must be non-negative"
    elif a.provider_max_requests is not None and a.provider_max_requests <= 0:
        bad = "--provider-max-requests must be positive"
    if bad:
        print("error: " + bad, file=sys.stderr)
        return 2
    r = plan(a)
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else text(r))
    return 0 if r["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
