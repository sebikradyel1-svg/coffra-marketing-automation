"""Token, cost and latency metering around the pipeline's call_claude (no pipeline changes)."""

from __future__ import annotations

import time
from typing import Any, Callable

# USD per million tokens, claude-sonnet-5, from the official pricing page, checked 2026-12-29:
# https://platform.claude.com/docs/en/about-claude/pricing
PRICES = {"claude-sonnet-5": {"input": 2.0, "output": 10.0}}


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float | None:
    price = PRICES.get(model)
    if price is None:  # unknown model: report no cost rather than a wrong one
        return None
    return (input_tokens * price["input"] + output_tokens * price["output"]) / 1_000_000


class Meter:
    """Wraps call_claude and records one entry per call. Latency includes throttling and retries."""

    def __init__(self, call_claude: Callable[..., Any]):
        self._call = call_claude
        self.calls: list[dict[str, Any]] = []

    def __call__(self, client: Any, **kwargs: Any) -> Any:
        start = time.perf_counter()
        response = self._call(client, **kwargs)
        seconds = time.perf_counter() - start
        tokens_in, tokens_out = response.usage.input_tokens, response.usage.output_tokens
        self.calls.append({
            "model": kwargs["model"], "input_tokens": tokens_in, "output_tokens": tokens_out,
            "seconds": round(seconds, 3), "cost_usd": cost_usd(kwargs["model"], tokens_in, tokens_out),
        })
        return response


def totals(calls: list[dict[str, Any]]) -> dict[str, Any]:
    costs = [c["cost_usd"] for c in calls]
    return {
        "calls": len(calls),
        "input_tokens": sum(c["input_tokens"] for c in calls),
        "output_tokens": sum(c["output_tokens"] for c in calls),
        "seconds": round(sum(c["seconds"] for c in calls), 3),
        "cost_usd": None if None in costs else round(sum(costs), 6),
    }
