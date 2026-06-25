"""Token-usage and cost accounting.

Cost is a first-class concern for this project, so every LLM call reports a
``TokenUsage`` and the agent aggregates it per request. Prices live in a single
registry that is filled in once a real provider/model is chosen — until then the
``mock`` provider reports zero cost.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    cached_input_tokens: int = 0

    def __add__(self, other: TokenUsage) -> TokenUsage:
        return TokenUsage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            cached_input_tokens=self.cached_input_tokens + other.cached_input_tokens,
        )

    def as_dict(self) -> dict[str, int]:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cached_input_tokens": self.cached_input_tokens,
        }


@dataclass(frozen=True)
class ModelPrice:
    """USD per 1M tokens."""

    input_per_mtok: float
    output_per_mtok: float
    cached_input_per_mtok: float = 0.0


# Fill in real prices when a provider/model is selected. Keys are model ids.
# Example placeholders are commented to show the intended shape.
PRICE_REGISTRY: dict[str, ModelPrice] = {
    "mock-fast": ModelPrice(0.0, 0.0, 0.0),
    "mock-smart": ModelPrice(0.0, 0.0, 0.0),
    # OpenAI — approximate USD/1M tokens; verify against current pricing.
    # These only affect the *estimated* cost shown in the UI/eval report.
    "gpt-4o-mini": ModelPrice(input_per_mtok=0.15, output_per_mtok=0.60, cached_input_per_mtok=0.075),
    "gpt-4.1-mini": ModelPrice(input_per_mtok=0.40, output_per_mtok=1.60, cached_input_per_mtok=0.10),
    "gpt-4.1-nano": ModelPrice(input_per_mtok=0.10, output_per_mtok=0.40, cached_input_per_mtok=0.025),
    # "claude-haiku-4-5-20251001": ModelPrice(input_per_mtok=..., output_per_mtok=...),
}


def estimate_cost_usd(model: str, usage: TokenUsage) -> float:
    price = PRICE_REGISTRY.get(model)
    if price is None:
        return 0.0
    billable_input = max(usage.input_tokens - usage.cached_input_tokens, 0)
    return (
        billable_input / 1_000_000 * price.input_per_mtok
        + usage.cached_input_tokens / 1_000_000 * price.cached_input_per_mtok
        + usage.output_tokens / 1_000_000 * price.output_per_mtok
    )


@dataclass
class CostEntry:
    node: str
    model: str
    usage: TokenUsage
    cost_usd: float


@dataclass
class CostTracker:
    """Accumulates LLM usage/cost across a single agent run."""

    entries: list[CostEntry] = field(default_factory=list)

    def record(self, *, node: str, model: str, usage: TokenUsage) -> None:
        self.entries.append(
            CostEntry(
                node=node,
                model=model,
                usage=usage,
                cost_usd=estimate_cost_usd(model, usage),
            )
        )

    @property
    def total_usage(self) -> TokenUsage:
        total = TokenUsage()
        for e in self.entries:
            total = total + e.usage
        return total

    @property
    def total_cost_usd(self) -> float:
        return sum(e.cost_usd for e in self.entries)

    def summary(self) -> dict:
        return {
            "total_usage": self.total_usage.as_dict(),
            "total_cost_usd": round(self.total_cost_usd, 6),
            "llm_calls": len(self.entries),
            "by_node": [
                {
                    "node": e.node,
                    "model": e.model,
                    "usage": e.usage.as_dict(),
                    "cost_usd": round(e.cost_usd, 6),
                }
                for e in self.entries
            ],
        }
