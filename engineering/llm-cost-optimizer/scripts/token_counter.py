#!/usr/bin/env python3
"""
Token Counter - Count tokens in prompts and estimate costs across LLM models.

Token counts are heuristic estimates (character, word and piece counts blended; real
tokenizers differ by roughly 10-20%). Prices come from YOUR file (--prices FILE);
there are no built-in prices.

Exit codes: 0 report produced, 1 the text exceeds a model's context window,
2 unusable input (missing/empty/binary input, bad prices file, unknown model).

License: MIT
"""

import argparse
import json
import math
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Dict, Optional, Tuple


@dataclass
class ModelPricing:
    """Pricing information for an LLM model."""
    name: str
    provider: str
    input_per_million: float   # USD per 1M input tokens
    output_per_million: float  # USD per 1M output tokens
    context_window: int
    token_ratio: float = 1.0   # Multiplier vs. GPT-4 tokenizer baseline


def estimate_tokens(text: str, token_ratio: float = 1.0) -> int:
    """
    Estimate token count using heuristic methods.

    Uses multiple estimation strategies and averages them for accuracy:
    1. Character-based: ~4 chars per token for English
    2. Word-based: ~0.75 words per token
    3. Whitespace + punctuation based
    """
    if not text:
        return 0

    # Strategy 1: Character-based (4 chars per token average)
    char_estimate = len(text) / 4.0

    # Strategy 2: Word-based
    words = text.split()
    word_estimate = len(words) / 0.75

    # Strategy 3: More refined - split on whitespace and punctuation
    # Accounts for subword tokenization
    pieces = re.findall(r'\w+|[^\w\s]', text)
    piece_estimate = len(pieces) * 0.85  # Most pieces are 1 token, some merge

    # Strategy 4: Account for numbers (often multiple tokens)
    numbers = re.findall(r'\d+', text)
    number_extra = sum(max(0, len(n) // 3 - 1) for n in numbers)

    # Strategy 5: Account for code (different tokenization patterns)
    code_indicators = len(re.findall(r'[{}()\[\];:=<>]', text))
    code_adjustment = code_indicators * 0.3

    # Weighted average
    base_estimate = (char_estimate * 0.35 + word_estimate * 0.35 + piece_estimate * 0.30)
    adjusted = base_estimate + number_extra + code_adjustment

    # Apply model-specific ratio
    return max(1, int(math.ceil(adjusted * token_ratio)))


def estimate_costs(token_count: int, models: List[str],
                   assume_output_ratio: float = 1.5, catalog: Optional[Dict] = None) -> List[Dict]:
    """Estimate costs for given token count across models."""
    results = []

    for model_key in models:
        model = (catalog or {}).get(model_key)
        if not model:
            continue

        adjusted_tokens = int(token_count * model.token_ratio)
        estimated_output = int(adjusted_tokens * assume_output_ratio)

        input_cost = (adjusted_tokens / 1_000_000) * model.input_per_million
        output_cost = (estimated_output / 1_000_000) * model.output_per_million
        total_cost = input_cost + output_cost

        fits_context = adjusted_tokens <= model.context_window

        results.append({
            "model": model.name,
            "provider": model.provider,
            "estimated_input_tokens": adjusted_tokens,
            "estimated_output_tokens": estimated_output,
            "input_cost_usd": round(input_cost, 6),
            "output_cost_usd": round(output_cost, 6),
            "total_cost_usd": round(total_cost, 6),
            "cost_per_1k_requests": round(total_cost * 1000, 2),
            "cost_per_1m_requests": round(total_cost * 1_000_000, 2),
            "fits_context_window": fits_context,
            "context_window": model.context_window,
            "context_utilization_pct": round(adjusted_tokens / model.context_window * 100, 1),
        })

    results.sort(key=lambda x: x["total_cost_usd"])
    return results


def analyze_text_composition(text: str) -> Dict:
    """Analyze the composition of the text for optimization insights."""
    lines = text.split("\n")
    words = text.split()

    # Detect content types
    code_lines = sum(1 for l in lines if re.search(r'[{}()\[\];=].*[{}()\[\];=]', l))
    empty_lines = sum(1 for l in lines if not l.strip())
    comment_lines = sum(1 for l in lines if l.strip().startswith(("#", "//", "/*", "*", "<!--")))

    # Detect repetition
    unique_words = set(w.lower() for w in words)
    repetition_ratio = 1 - (len(unique_words) / max(len(words), 1))

    # Detect verbose patterns
    filler_words = {"please", "kindly", "basically", "actually", "essentially",
                    "literally", "honestly", "obviously", "clearly", "simply",
                    "just", "really", "very", "quite", "rather"}
    filler_count = sum(1 for w in words if w.lower() in filler_words)

    return {
        "total_characters": len(text),
        "total_words": len(words),
        "total_lines": len(lines),
        "empty_lines": empty_lines,
        "code_lines": code_lines,
        "comment_lines": comment_lines,
        "unique_word_ratio": round(1 - repetition_ratio, 3),
        "repetition_ratio": round(repetition_ratio, 3),
        "filler_word_count": filler_count,
        "avg_word_length": round(sum(len(w) for w in words) / max(len(words), 1), 1),
        "avg_line_length": round(sum(len(l) for l in lines) / max(len(lines), 1), 1),
    }


class OneLineParser(argparse.ArgumentParser):
    """argparse that reports usage errors as one line and exits 2."""

    def error(self, message):
        print(f"Error: {message}", file=sys.stderr)
        sys.exit(2)


def fail(msg):
    print(f"Error: {msg}", file=sys.stderr)
    sys.exit(2)


def load_prices(path):
    """Parse a price file into a catalog, or exit 2 with one line."""
    try:
        table = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        fail(f"cannot read --prices {path}: {exc}")
    if not isinstance(table, dict) or not table:
        fail(f"--prices {path} must be a non-empty JSON object keyed by model id")
    catalog = {}
    for key, v in table.items():
        if not isinstance(v, dict):
            fail(f"--prices entry '{key}' must be an object")
        for f in ("name", "provider", "input_per_million", "output_per_million", "context_window"):
            if f not in v:
                fail(f"--prices entry '{key}' is missing '{f}'")
        for f in ("input_per_million", "output_per_million", "context_window", "token_ratio"):
            if f in v and (isinstance(v[f], bool) or not isinstance(v[f], (int, float))
                           or not math.isfinite(v[f]) or v[f] < 0 or (f != "input_per_million" and f != "output_per_million" and v[f] == 0)):
                fail(f"--prices entry '{key}': '{f}' must be a positive number (prices may be 0), got {v[f]!r}")
        try:
            catalog[key] = ModelPricing(**v)
        except TypeError as exc:
            fail(f"--prices entry '{key}': {exc}")
    return catalog


def read_text_input(args):
    if args.file:
        path = Path(args.file)
        if not path.is_file():
            fail(f"not a readable file: {args.file}")
        try:
            raw = path.read_bytes()
        except OSError as exc:
            fail(f"cannot read {args.file}: {exc}")
        if b"\x00" in raw:
            fail(f"{args.file} looks binary (contains NUL bytes); pass a text file")
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            fail(f"{args.file} is not valid UTF-8 text")
    if args.text is not None:
        return args.text
    return sys.stdin.read()


def render_text(tokens, comp, costs, source, models_missing_context):
    out = ["TOKEN COUNT" + (" & COST ESTIMATE" if costs else "")]
    out.append(f"Read: {comp['total_characters']:,} characters, {comp['total_words']:,} words, "
               f"{comp['total_lines']:,} lines")
    out.append(f"Estimated input tokens: {tokens:,} (heuristic, +/-10-20% vs a real tokenizer)")
    out.append(f"Text: {comp['filler_word_count']} filler words, {comp['empty_lines']} empty lines, "
               f"unique-word ratio {comp['unique_word_ratio']:.0%}")
    out.append("")
    if costs:
        out.append(f"Prices: {source}. Output assumed at the --output-ratio multiple of input.")
        out.append("")
        out.append("| Model | Input tokens | Output tokens | USD/request | USD per 1K requests | Context |")
        out.append("|---|---|---|---|---|---|")
        for c in costs:
            ctx = f"{c['context_utilization_pct']}% used" if c["fits_context_window"] else "EXCEEDS"
            out.append(f"| {c['model']} | {c['estimated_input_tokens']:,} | {c['estimated_output_tokens']:,} | "
                       f"{c['total_cost_usd']:.6f} | {c['cost_per_1k_requests']:,.2f} | {ctx} |")
        out.append("")
        if len(costs) > 1 and costs[-1]["total_cost_usd"] > 0:
            lo, hi = costs[0], costs[-1]
            out.append(f"Cheapest {lo['model']} (${lo['total_cost_usd']:.6f}/request) vs "
                       f"dearest {hi['model']} (${hi['total_cost_usd']:.6f}/request). Compare at real "
                       "volume and only among models that pass your quality bar.")
            out.append("")
    else:
        out.append("No prices supplied, so no cost was computed. Pass --prices FILE "
                   "(shape: assets/sample_prices.json) for per-model cost.")
        out.append("")
    if models_missing_context:
        out.append("Context window exceeded:")
        for c in models_missing_context:
            out.append(f"  - {c['model']}: {c['estimated_input_tokens']:,} tokens > {c['context_window']:,}. "
                       "Fix: trim or chunk the input, or price a model with a larger window.")
        out.append("")
        out.append(f"FIX {len(models_missing_context)} issue(s): input exceeds a context window")
    else:
        out.append("PASS")
    return "\n".join(out)


def main():
    p = OneLineParser(
        description="Token Counter - estimate tokens and per-request cost. Prices come from --prices FILE.")
    p.add_argument("input", nargs="?", help="path to a text/prompt file (same as --file)")
    p.add_argument("--file", help="path to a text/prompt file")
    p.add_argument("--text", help="text string to count")
    p.add_argument("--stdin", action="store_true", help="read from stdin")
    p.add_argument("--prices", help='JSON price table: {"key": {"name", "provider", "input_per_million", '
                   '"output_per_million", "context_window", "token_ratio"(optional)}}; shape: assets/sample_prices.json')
    p.add_argument("--models", nargs="+", default=["all"],
                   help="model keys from the price table (default: all)")
    p.add_argument("--output-ratio", type=float, default=1.5,
                   help="assumed output/input token ratio (default 1.5; an assumption, measure yours)")
    p.add_argument("--format", choices=["text", "human", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    args = p.parse_args()

    if args.input and not args.file:
        args.file = args.input
    given = [x for x in (args.file, args.text is not None, args.stdin) if x]
    if len(given) != 1:
        fail("give exactly one input: a file path, --text, or --stdin")
    if not math.isfinite(args.output_ratio) or args.output_ratio < 0:
        fail(f"--output-ratio must be a finite number >= 0, got {args.output_ratio}")

    catalog, source = None, None
    if args.prices:
        catalog, source = load_prices(args.prices), f"from {args.prices}"
    elif args.models != ["all"]:
        fail("--models needs prices: pass --prices FILE")

    text = read_text_input(args)
    if not text.strip():
        fail("empty input")

    tokens = estimate_tokens(text)
    comp = analyze_text_composition(text)
    costs = []
    if catalog is not None:
        keys = list(catalog) if args.models == ["all"] else args.models
        unknown = [k for k in keys if k not in catalog]
        if unknown:
            fail(f"unknown model(s) {', '.join(unknown)}; available: {', '.join(catalog)}")
        costs = estimate_costs(tokens, keys, args.output_ratio, catalog)
    over = [c for c in costs if not c["fits_context_window"]]

    if args.json or args.format == "json":
        print(json.dumps({"verdict": "PASS" if not over else f"FIX {len(over)} issue(s)",
                          "prices": source, "estimated_tokens": tokens, "token_estimate_is_heuristic": True,
                          "composition": comp, "cost_estimates": costs}, indent=2))
    else:
        print(render_text(tokens, comp, costs, source, over))
    sys.exit(1 if over else 0)


if __name__ == "__main__":
    main()
