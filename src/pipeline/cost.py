"""W4 REFERENCE — src/pipeline/cost.py

Real cost computation. response.usage tells you tokens; this module turns
tokens into USD.
"""

# Order-of-magnitude rates as of late 2025. Confirm against
# https://artificialanalysis.ai before quoting in production.
# USD per 1M tokens, (input_rate, output_rate).
RATES: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o":      (2.50, 10.00),
    # Ollama models are free locally — keep them in the table so the same
    # compute_cost_usd() works for the take-home activity.
    "llama3.2:3b": (0.0, 0.0),
}


# W10: OpenAI's prompt cache (Layer 2) bills cached input tokens at a lower rate. USD per 1M tokens.
CACHED_INPUT_RATES: dict[str, float] = {
    "gpt-4o-mini": 0.075,
    "gpt-4o":      1.25,
}


def compute_cost_usd(model: str, prompt_tokens: int, completion_tokens: int, cached_tokens: int = 0) -> float:
    """Convert a usage tuple into USD.

    Returns 0.0 for unknown models rather than raising — a missing rate
    shouldn't break a batch run; it just means we can't price that call.
    cached_tokens (W10): the part of prompt_tokens served from OpenAI's prompt
    cache (usage.prompt_tokens_details.cached_tokens), billed at the cached rate.
    """
    rates = RATES.get(model)
    if rates is None:
        return 0.0
    in_rate, out_rate = rates
    cached = min(max(cached_tokens, 0), prompt_tokens)
    cached_rate = CACHED_INPUT_RATES.get(model, in_rate)
    return ((prompt_tokens - cached) * in_rate + cached * cached_rate
            + completion_tokens * out_rate) / 1_000_000.0


def cached_tokens_of(usage) -> int:
    """usage.prompt_tokens_details.cached_tokens, or 0 when the SDK / provider doesn't report it."""
    details = getattr(usage, "prompt_tokens_details", None) if usage is not None else None
    return int(getattr(details, "cached_tokens", 0) or 0)


# W6: embedding models are billed on input tokens only. USD per 1M tokens.
EMBED_RATES: dict[str, float] = {
    "text-embedding-3-small": 0.02,
    "text-embedding-3-large": 0.13,
}


def compute_embed_cost_usd(model: str, tokens: int) -> float:
    """Embedding cost in USD; 0.0 for an unknown model, as compute_cost_usd does."""
    return tokens * EMBED_RATES.get(model, 0.0) / 1_000_000.0
