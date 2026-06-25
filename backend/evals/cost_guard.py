"""Cost guard for the evaluation harness.

Prevents an accidental paid run (e.g. ``--provider openai``) from surprise-billing.
Three layers:
1. **Opt-in**: any paid provider is refused unless ``--yes-spend`` is passed (or
   the user confirms at an interactive prompt).
2. **Estimate vs. cap**: a rough cost ceiling is shown; if it already exceeds the
   spend cap, the run is refused before any API call.
3. **Hard mid-run cap**: the runner accumulates *actual* cost and aborts the
   remaining cases the moment it crosses the cap (enforced in ``run_eval``).

The default provider (``mock``) is free and bypasses all of this.
"""

from __future__ import annotations

from collections.abc import Callable

from app.core.cost import PRICE_REGISTRY

PAID_PROVIDERS = {"anthropic", "openai", "gemini"}

# Rough per-case token estimates across router + planner + synthesizer calls.
_EST_INPUT_TOKENS_PER_CASE = 6000
_EST_OUTPUT_TOKENS_PER_CASE = 1000


def is_paid(provider: str) -> bool:
    return provider.lower() in PAID_PROVIDERS


def estimate_ceiling_usd(num_cases: int, smart_model: str, headroom: float = 1.5) -> float | None:
    """Rough upper-bound cost estimate, or ``None`` if the model price is unknown."""
    price = PRICE_REGISTRY.get(smart_model)
    if price is None:
        return None
    per_case = (
        _EST_INPUT_TOKENS_PER_CASE / 1_000_000 * price.input_per_mtok
        + _EST_OUTPUT_TOKENS_PER_CASE / 1_000_000 * price.output_per_mtok
    )
    return per_case * num_cases * headroom


def preflight(
    *,
    provider: str,
    num_cases: int,
    fast_model: str,
    smart_model: str,
    max_spend_usd: float,
    confirmed: bool,
    interactive: bool,
    input_fn: Callable[[str], str] = input,
    out: Callable[[str], None] = print,
) -> bool:
    """Return True if the run is allowed to proceed, False to abort."""
    if not is_paid(provider):
        return True  # mock / free — no guard needed.

    est = estimate_ceiling_usd(num_cases, smart_model)

    out("")
    out("=" * 74)
    out("  !! COST GUARD - this run uses a PAID provider and will call the API.")
    out("=" * 74)
    out(f"  provider : {provider}")
    out(f"  models   : fast={fast_model}  smart={smart_model}")
    out(f"  cases    : {num_cases}")
    if est is None:
        out(f"  estimate : UNKNOWN - '{smart_model}' not in price table; $ cap cannot be enforced")
    else:
        out(f"  estimate : up to ~${est:.4f} (rough)    cap: ${max_spend_usd:.4f}")
    out("=" * 74)

    # Layer 2: refuse if the estimate already exceeds the cap.
    if est is not None and est > max_spend_usd:
        out(f"  REFUSED: estimated ${est:.4f} exceeds cap ${max_spend_usd:.4f}.")
        out("  Raise it with --max-spend-usd if you really want to proceed.")
        return False

    # Layer 1: explicit opt-in.
    if confirmed:
        out("  Confirmed via --yes-spend. Proceeding.")
        return True
    if not interactive:
        out("  REFUSED: a paid run requires --yes-spend (no interactive terminal).")
        return False

    try:
        answer = input_fn("  Type 'yes' to spend real money and continue: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        # No input available / cancelled -> fail safe (abort, no spend).
        out("  Aborted - no API calls made.")
        return False
    allowed = answer in ("y", "yes")
    out("  Proceeding." if allowed else "  Aborted - no API calls made.")
    return allowed
