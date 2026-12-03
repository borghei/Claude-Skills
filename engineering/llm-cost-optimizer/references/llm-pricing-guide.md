# LLM Pricing Guide

## Token Estimation

### What is a Token?
Tokens are the basic units LLMs process. Roughly:
- 1 token ~ 4 characters in English
- 1 token ~ 0.75 words
- 100 tokens ~ 75 words
- 1,000 tokens ~ 750 words

### Tokenizer Differences
Different models use different tokenizers:
- **GPT-4/GPT-4o**: cl100k_base (100K vocabulary)
- **Claude**: Custom BPE tokenizer (~100K vocabulary)
- **Llama/Mistral**: SentencePiece-based
- **Gemini**: SentencePiece-based

Token counts can vary 10-20% between tokenizers for the same text.

## Where Prices Come From

This guide carries no price table. Provider prices, context windows and model names change several times a year, and a copied table goes stale without warning. For any budget:

1. Open each provider's own pricing page and copy input, output and (if you use them) cache-write and cache-read rates.
2. Record the date you copied them and the page URL next to the file.
3. Put them in a JSON file shaped like `assets/sample_prices.json` and run `python3 scripts/token_counter.py PROMPT --prices FILE`.

For self-hosted models, compute your own figure: GPU price per hour divided by measured tokens per hour at your real batch size and utilisation. A vendor benchmark number does not transfer to your traffic.

## Cost Optimization Strategies

### 1. Model Tiering
Route requests to the cheapest model that meets quality requirements:
- **Tier 1** (cheap): Classification, extraction, formatting -> your provider's smallest tier
- **Tier 2** (mid): Summarization, Q&A, code review -> a mid tier
- **Tier 3** (premium): Complex reasoning, creative writing -> the top tier

### 2. Prompt Compression
- Remove filler words and redundant instructions
- Use abbreviations in system prompts
- Replace examples with schema definitions
- Savings depend on the prompt; measure with `prompt_optimizer.py` (heuristic)

### 3. Response Caching
- Cache responses for identical prompts (exact match)
- Use semantic caching for similar prompts (embedding similarity)
- Savings depend on your repeat rate; measure hit rate on real traffic

### 4. Batching
- Combine multiple small requests into one prompt
- Use structured output to parse multiple results
- Savings depend on how much fixed overhead each request carries; measure it

### 5. Context Window Management
- Summarize long conversations instead of sending full history
- Use RAG to inject only relevant context
- Implement sliding window for chat applications
