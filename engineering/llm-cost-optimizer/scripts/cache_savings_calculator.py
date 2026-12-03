#!/usr/bin/env python3
"""Cache Savings Calculator - does prompt/context caching pay off for this reuse pattern?

Compares paying full input price for a stable prefix on every request against one
cache write followed by discounted cache reads. All prices and multipliers are
supplied by you (copy them from your provider's pricing page); there are no
built-in rates.

    naive_cost  = N * P * b
    cached_cost = P*b*w + (N-1) * P*b*r
    break_even  = ceil((w - r) / (1 - r))  requests   (needs r < 1)

P = cached prefix tokens, b = base input price per token, w = cache-write
multiplier, r = cache-read multiplier, N = requests sharing the prefix.
Volatile (uncached) tokens are billed the same either way and are reported only
in the totals.

Exit codes: 0 caching saves money at N requests, 1 it does not, 2 unusable input.
No network, standard library only.
"""

import argparse
import json
import math
import sys


def compute(requests, cached_tokens, uncached_tokens, write_mult, read_mult, base_price):
    N, P, b, w, r = requests, cached_tokens, base_price, write_mult, read_mult
    naive_prefix = N * P * b
    cached_prefix = P * b * w + max(0, N - 1) * P * b * r
    prefix_savings = naive_prefix - cached_prefix
    uncached_cost = N * uncached_tokens * b
    naive_total = naive_prefix + uncached_cost
    cached_total = cached_prefix + uncached_cost
    pct_prefix = prefix_savings / naive_prefix * 100 if naive_prefix else 0.0
    pct_total = prefix_savings / naive_total * 100 if naive_total else 0.0
    if r >= 1:
        break_even = None  # a read that is not a discount never recovers the write premium
    else:
        break_even = max(1, math.ceil(round((w - r) / (1 - r), 9)))
    return {
        "inputs": {"requests": N, "cached_tokens": P, "uncached_tokens": uncached_tokens,
                   "cache_write_multiplier": w, "cache_read_multiplier": r,
                   "base_input_price_per_token": b},
        "naive_prefix_cost": round(naive_prefix, 6),
        "cached_prefix_cost": round(cached_prefix, 6),
        "prefix_savings": round(prefix_savings, 6),
        "prefix_savings_pct": round(pct_prefix, 2),
        "naive_total_cost": round(naive_total, 6),
        "cached_total_cost": round(cached_total, 6),
        "total_savings_pct": round(pct_total, 2),
        "break_even_requests": break_even,
        "caching_worthwhile": prefix_savings > 0,
    }


def next_actions(res):
    inp = res["inputs"]
    be = res["break_even_requests"]
    if res["caching_worthwhile"]:
        return ["Cache the stable prefix: put it first in the prompt and the volatile text last.",
                f"Confirm the {inp['requests']:,} requests really share the prefix within the cache lifetime "
                "your provider documents; reads after expiry are billed as new writes."]
    if be is None:
        return ["Do not cache: a read multiplier of "
                f"{inp['cache_read_multiplier']} is not a discount, so the write premium is never recovered."]
    return [f"Do not cache at {inp['requests']:,} request(s): break-even is {be} requests. "
            f"Cache only if the prefix will be reused at least {be} times inside the cache lifetime.",
            "Otherwise leave the prompt uncached, or shorten the prefix and re-run."]


def render_text(res):
    inp = res["inputs"]
    out = []
    out.append("PROMPT CACHE SAVINGS (all prices supplied by you; price unit "
               f"{inp['base_input_price_per_token']} per token)")
    out.append(f"Read: {inp['requests']:,} requests, {inp['cached_tokens']:,} cached prefix tokens, "
               f"{inp['uncached_tokens']:,} uncached tokens/request, write x{inp['cache_write_multiplier']}, "
               f"read x{inp['cache_read_multiplier']}")
    out.append("")
    out.append("| Cost | Naive | Cached | Savings |")
    out.append("|---|---|---|---|")
    out.append(f"| Prefix | {res['naive_prefix_cost']:.6f} | {res['cached_prefix_cost']:.6f} | "
               f"{res['prefix_savings']:.6f} ({res['prefix_savings_pct']:.1f}%) |")
    out.append(f"| Total bill | {res['naive_total_cost']:.6f} | {res['cached_total_cost']:.6f} | "
               f"{res['naive_total_cost'] - res['cached_total_cost']:.6f} ({res['total_savings_pct']:.1f}%) |")
    out.append("")
    be = res["break_even_requests"]
    out.append("Break-even: never (read multiplier is not a discount)" if be is None
               else f"Break-even: {be} request(s) sharing the prefix")
    out.append("")
    out.append("Next actions:")
    for i, a in enumerate(next_actions(res), 1):
        out.append(f"  {i}. {a}")
    out.append("")
    out.append("PASS: caching saves money at this volume" if res["caching_worthwhile"]
               else "FIX 1 issue: caching does not pay off at this volume")
    return "\n".join(out)


class OneLineParser(argparse.ArgumentParser):
    """argparse that reports usage errors as one line and exits 2."""

    def error(self, message):
        print(f"Error: {message}", file=sys.stderr)
        sys.exit(2)


def fail(msg):
    print(f"Error: {msg}", file=sys.stderr)
    sys.exit(2)


def main():
    p = OneLineParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--requests", type=int, required=True, help="requests sharing the cached prefix (N)")
    p.add_argument("--cached-tokens", type=int, required=True, help="tokens in the stable prefix (P)")
    p.add_argument("--uncached-tokens", type=int, default=0,
                   help="volatile input tokens per request (default 0; reported in totals only)")
    p.add_argument("--cache-write-multiplier", type=float, required=True,
                   help="cache-write price as a multiple of base input price, from your provider's pricing page")
    p.add_argument("--cache-read-multiplier", type=float, required=True,
                   help="cache-read price as a multiple of base input price, from your provider's pricing page")
    p.add_argument("--base-input-price", type=float, default=1.0,
                   help="base input price per token in your currency (default 1.0 = a neutral price unit, not money)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()

    if a.requests < 1:
        fail("--requests must be >= 1")
    if a.cached_tokens < 1:
        fail("--cached-tokens must be >= 1 (nothing to cache)")
    if a.uncached_tokens < 0:
        fail("--uncached-tokens must be >= 0")
    for name, v in (("--cache-write-multiplier", a.cache_write_multiplier),
                    ("--cache-read-multiplier", a.cache_read_multiplier),
                    ("--base-input-price", a.base_input_price)):
        if not math.isfinite(v) or v < 0:
            fail(f"{name} must be a finite number >= 0, got {v}")

    res = compute(a.requests, a.cached_tokens, a.uncached_tokens,
                  a.cache_write_multiplier, a.cache_read_multiplier, a.base_input_price)
    res["next_actions"] = next_actions(res)
    res["verdict"] = "PASS" if res["caching_worthwhile"] else "FIX 1 issue"
    if a.json or a.format == "json":
        print(json.dumps(res, indent=2))
    else:
        print(render_text(res))
    sys.exit(0 if res["caching_worthwhile"] else 1)


if __name__ == "__main__":
    main()
