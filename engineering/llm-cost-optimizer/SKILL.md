---
name: llm-cost-optimizer
description: >
  Estimates LLM token counts and per-request cost from your own price file, flags wasteful prompt
  text with the rewritten line, and models prompt-cache break-even. Use when budgeting LLM spend,
  comparing models on cost, trimming prompt tokens, or deciding whether to cache a prompt prefix.
license: MIT + Commons Clause
metadata:
  version: 1.2.0
  author: borghei
  category: engineering
  domain: ai-cost-management
  updated: 2026-11-08
  tags: [llm, tokens, cost-optimization, prompt-engineering, pricing]
---

# LLM Cost Optimizer

The agent turns "what will this cost?" into a number with its assumptions shown: estimated tokens, cost per request and per 1,000 requests by model, savings from caching, and prompt text that costs tokens without changing the result. There are no built-in prices to trust: copy rates from each provider's pricing page into a JSON file and pass it with `--prices FILE` (shape: `assets/sample_prices.json`).

## When to Use

- Budgeting a new LLM feature, or comparing models on cost at expected volume.
- Finding token waste in a long system prompt (repetition, filler, reasoning scaffolds, shouting).
- Deciding whether prompt caching pays off for a given reuse pattern.

## Overview

The **LLM Cost Optimizer** skill provides tools for counting tokens, estimating costs across different LLM providers, and optimizing prompts to reduce token usage without sacrificing quality. Essential for teams managing LLM API budgets at scale.

## Clarify First

Before estimating or optimizing, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Input prompt/text:** the prompt file or text to count or optimize (the input via `--file`/`--text`/`--stdin`).
- **Target models:** which models to estimate cost for (sets `--models` and the pricing comparison).
- **Goal:** cost estimation vs prompt optimization, and any target reduction (selects `token_counter.py` vs `prompt_optimizer.py` and sets `--target-reduction`).

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Quick Start

```bash
# Token estimate and per-model cost from YOUR price file (copy current rates from each provider's pricing page)
python3 scripts/token_counter.py assets/sample_prompt.txt --prices assets/sample_prices.json

# Token estimate only (no prices, no cost)
python3 scripts/token_counter.py --text "Summarize the attached contract in five bullets."

# Find token waste in a prompt; every finding shows the rewritten line
python3 scripts/prompt_optimizer.py assets/flawed_prompt.txt

# Does prompt caching pay off? Multipliers come from your provider's pricing page
python3 scripts/cache_savings_calculator.py --requests 500 --cached-tokens 8000 --uncached-tokens 300 \
  --cache-write-multiplier 1.25 --cache-read-multiplier 0.1
```

Real output of the last command (the 1.25 / 0.1 multipliers here are example inputs, not any vendor's rates):

```
| Cost | Naive | Cached | Savings |
|---|---|---|---|
| Prefix | 4000000.000000 | 409200.000000 | 3590800.000000 (89.8%) |
| Total bill | 4150000.000000 | 559200.000000 | 3590800.000000 (86.5%) |

Break-even: 2 request(s) sharing the prefix
...
PASS: caching saves money at this volume
```

Real output excerpt of `prompt_optimizer.py assets/flawed_prompt.txt`:

```
2. [repetition] whole prompt, ~5 tokens, confidence high
   Rule: Sentence repeated (an earlier copy exists): keep one
   Before: Return the label as JSON
   After:  [delete the repeated sentence]
...
FIX 9 issues
```

`token_counter.py` has no built-in prices; without `--prices` it reports tokens only.

## Exit Codes

| Tool | 0 | 1 | 2 |
|------|---|---|---|
| `token_counter.py` | report produced | input exceeds a priced model's context window | missing/empty/binary input, bad or empty `--prices`, unknown model, `--models` without prices |
| `prompt_optimizer.py` | nothing to fix | one or more findings | missing/empty/binary input, fewer than 5 words, bad `--target-reduction` |
| `cache_savings_calculator.py` | caching saves money at N requests | caching does not pay at N requests | non-finite or negative numbers, `--requests` < 1, no prefix tokens |

Usage errors (bad flag value, missing argument) print one `Error:` line and exit 2. All three accept `--format text|json` (`--json` is an alias). Samples live in `assets/`; `assets/contract.json` lists the expected exit code for each.

## Tools Overview

| Tool | Purpose | Key Flags |
|------|---------|-----------|
| `token_counter.py` | Heuristic token count; per-model cost from a price file | `INPUT` or `--file/--text/--stdin`, `--prices FILE`, `--models`, `--output-ratio` |
| `prompt_optimizer.py` | Token waste with the rewritten line for each finding | `INPUT` or `--file/--text/--stdin`, `--target-reduction`, `--format` |
| `cache_savings_calculator.py` | Naive vs cached cost, break-even reuse count | `--requests`, `--cached-tokens`, `--uncached-tokens`, `--cache-write-multiplier`, `--cache-read-multiplier`, `--base-input-price` |

## Workflows

### Cost Estimation for New Project
1. Collect sample prompts (system prompt + user messages)
2. Run `token_counter.py` with target models
3. Multiply per-request cost by expected daily volume
4. Compare models on cost-quality tradeoff

### Prompt Optimization Sprint
1. Identify highest-cost prompts from usage logs
2. Run `prompt_optimizer.py` on each
3. Apply suggested optimizations
4. Re-count tokens to verify reduction
5. A/B test optimized vs. original for quality

## Scope & Limitations

**In Scope:**
- Token estimates for a prompt from a file, text or stdin, and per-request cost estimates for the models in your `--prices` file, using an assumed output/input ratio (`--output-ratio`, default 1.5).
- Rule-based prompt review with `prompt_optimizer.py`: repeated content, filler phrases, redundant instructions and formatting overhead, with estimated savings checked against an optional `--target-reduction`.
- Prompt-cache economics with `cache_savings_calculator.py`: naive versus cached cost, break-even reuse count and percentage savings from user-supplied prices and multipliers.
- Guidance on model tiering, caching, batch processing, reasoning effort and structured-output overhead in `references/`.

**Out of Scope:**
- Exact token counts from a provider tokenizer, or actual spend from a billing dashboard or usage API. The scripts make no network calls.
- Measuring whether a shortened prompt still performs as well (see `engineering/agentic-evaluation-framework/`).
- Running batch jobs (see `engineering/batch-api-orchestrator/`) or designing context and memory management (see `engineering/context-engine/`).
- Security, bias and safety review of prompts (see `engineering/prompt-governance/`).

**Important Caveats:**
- Token counts are heuristic estimates blended from character, word and piece counts with a per-model adjustment. The pricing guide notes that counts can differ by 10-20% between tokenizers.
- No script or reference file ships model prices. Use `--prices FILE` with rates copied from each provider's pricing page, and note the date.
- `prompt_optimizer.py` lists suggested edits. It does not rewrite the prompt or judge whether a removed phrase mattered, so each change needs a quality check against the original.
- The calculator has no default multipliers: both are required. Its base price defaults to a neutral unit of 1.0, so results are in price units unless you pass `--base-input-price`.
- Savings in `prompt_optimizer.py` are per-line capped estimates; overlapping findings are not double-counted, but the total is still a heuristic.

## Reference Documentation

- [LLM Pricing Guide](references/llm-pricing-guide.md) - Token estimation methods, tokenizer differences, where to get prices (no price table), cost strategies
- [Caching & Batch Economics](references/caching-and-batch-economics.md) - Prompt/context caching break-even math, batch-API cost tradeoff, reasoning-effort cost impact, structured-output token overhead (model-agnostic, user-supplied rates)

## Anti-Patterns

**Mistake:** Budgeting from a remembered or copied price list.
**Why it matters:** Prices and model lines change several times a year; a stale list can be off by a factor of two or more.
**Instead:** Pass `--prices` with rates copied from each provider's pricing page, and record the date.

**Mistake:** Picking the cheapest model from a one-request estimate.
**Why it matters:** At small sizes every model rounds to fractions of a cent; quality differences cost far more than the token bill.
**Instead:** Compare per-1K-request cost at real volume, and only among models that pass the quality bar.

**Mistake:** Applying every optimizer suggestion.
**Why it matters:** Some "redundant" text carries meaning; removing it can lower quality more than it saves.
**Instead:** Apply edits, then run the prompt's eval suite before shipping the shorter version.

## Common Patterns

### Token Reduction Techniques
- Remove redundant instructions and examples
- Use shorter variable names in few-shot examples
- Compress verbose system prompts
- Replace repeated context with references
- Use structured output formats (JSON) to reduce response tokens
- Batch multiple requests into single prompts where possible

### Cost-Effective Model Selection
- Use smaller models for classification/extraction tasks
- Reserve large models for complex reasoning
- Implement model routing based on query complexity
- Cache responses for identical or similar queries
- Cache the stable system-prompt/context/schema prefix (most-stable first, volatile last) and check the reuse break-even with `cache_savings_calculator.py`
- Route bulk, non-interactive work to the batch API (~half cost for added latency); right-size reasoning effort per route — high only where accuracy demands it
