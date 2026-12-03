"""Shared statistics for the A/B test tools (standard library only)."""
import json
import math
import argparse
import sys


class InputError(Exception):
    """Unusable input: the tools print one line and exit 2."""


class OneLineParser(argparse.ArgumentParser):
    """argparse that reports usage errors as one BLOCKED line and exits 2."""

    def error(self, message):
        print("BLOCKED: %s" % message.replace("\n", " "))
        sys.exit(2)


def norm_cdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def norm_ppf(p):
    """Inverse normal CDF: A&S 26.2.23 start, refined by Newton steps on erf (error < 1e-12)."""
    if not 0 < p < 1:
        raise InputError("probability must be strictly between 0 and 1, got %r" % p)
    if p < 0.5:
        return -norm_ppf(1 - p)
    t = math.sqrt(-2 * math.log(1 - p))
    x = t - (2.515517 + 0.802853 * t + 0.010328 * t * t) / (
        1 + 1.432788 * t + 0.189269 * t * t + 0.001308 * t ** 3)
    for _ in range(4):
        pdf = math.exp(-x * x / 2) / math.sqrt(2 * math.pi)
        x -= (norm_cdf(x) - p) / pdf
    return x


def chi2_sf_1df(x):
    return math.erfc(math.sqrt(max(x, 0.0) / 2))


def adjusted_alpha(alpha, variants):
    """Bonferroni: each treatment-vs-control comparison runs at alpha/(variants-1)."""
    return alpha / max(variants - 1, 1)


def sample_per_variant(baseline, mde_rel, alpha=0.05, power=0.80, two_sided=True):
    """Visitors needed in EACH arm for a two-proportion z-test (unpooled-variance form)."""
    p2 = baseline * (1 + mde_rel)
    if not 0 < p2 < 1:
        raise InputError("baseline x (1 + mde) = %.4f is outside (0, 1)" % p2)
    za = norm_ppf(1 - alpha / 2) if two_sided else norm_ppf(1 - alpha)
    zb = norm_ppf(power)
    pbar = (baseline + p2) / 2
    num = (za * math.sqrt(2 * pbar * (1 - pbar)) +
           zb * math.sqrt(baseline * (1 - baseline) + p2 * (1 - p2))) ** 2
    return math.ceil(num / (p2 - baseline) ** 2), p2, za, zb


def mde_for_sample(baseline, n_per_variant, alpha=0.05, power=0.80, two_sided=True):
    """Smallest relative lift detectable with n per arm (bisection on sample_per_variant)."""
    lo, hi = 1e-4, (0.999 / baseline - 1)
    if hi <= lo:
        return None
    if sample_per_variant(baseline, hi, alpha, power, two_sided)[0] > n_per_variant:
        return None
    for _ in range(60):
        mid = (lo + hi) / 2
        if sample_per_variant(baseline, mid, alpha, power, two_sided)[0] > n_per_variant:
            lo = mid
        else:
            hi = mid
    return hi


def load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError("cannot read %s: %s" % (path, exc))
    if not text.strip():
        raise InputError("%s is empty" % path)
    try:
        return json.loads(text)
    except ValueError as exc:
        raise InputError("%s is not valid JSON: %s" % (path, exc))


def num(d, key, lo=None, hi=None, integer=False, required=True):
    """Fetch a number from dict d, rejecting bools, strings and out-of-range values."""
    if key not in d or d[key] is None:
        if required:
            raise InputError("missing required field '%s'" % key)
        return None
    v = d[key]
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v in (float("inf"), float("-inf")):
        raise InputError("field '%s' must be a number, got %r" % (key, v))
    if integer and v != int(v):
        raise InputError("field '%s' must be a whole number, got %r" % (key, v))
    if lo is not None and v <= lo:
        raise InputError("field '%s' must be > %s, got %r" % (key, lo, v))
    if hi is not None and v >= hi:
        raise InputError("field '%s' must be < %s, got %r" % (key, hi, v))
    return v


def fail(msg):
    print("BLOCKED: %s" % msg)
    sys.exit(2)
