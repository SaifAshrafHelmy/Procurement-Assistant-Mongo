"""Tests for the eval cost guard. No network, no API calls."""

from __future__ import annotations

from evals.cost_guard import estimate_ceiling_usd, is_paid, preflight


def _sink():
    lines: list[str] = []
    return lines, lines.append


def _preflight(**kwargs) -> bool:
    lines, out = _sink()
    defaults = dict(
        provider="openai",
        num_cases=6,
        fast_model="gpt-4o-mini",
        smart_model="gpt-4o-mini",
        max_spend_usd=0.10,
        confirmed=False,
        interactive=False,
        out=out,
    )
    defaults.update(kwargs)
    return preflight(**defaults)


def test_is_paid():
    assert is_paid("openai") and is_paid("anthropic") and is_paid("gemini")
    assert not is_paid("mock")


def test_mock_always_allowed_without_prompt():
    assert _preflight(provider="mock") is True


def test_paid_noninteractive_without_optin_refused():
    assert _preflight(confirmed=False, interactive=False) is False


def test_paid_with_yes_spend_allowed():
    assert _preflight(confirmed=True) is True


def test_paid_interactive_yes_allowed():
    assert _preflight(interactive=True, input_fn=lambda _p: "yes") is True


def test_paid_interactive_no_refused():
    assert _preflight(interactive=True, input_fn=lambda _p: "n") is False


def test_estimate_exceeds_cap_refused_even_if_confirmed():
    # Tiny cap forces a refusal regardless of confirmation.
    assert _preflight(confirmed=True, max_spend_usd=0.0000001) is False


def test_unknown_model_has_no_estimate_but_still_gated():
    assert estimate_ceiling_usd(6, "some-unlisted-model") is None
    # Unknown price -> cannot enforce $ cap, but opt-in still applies.
    assert _preflight(smart_model="some-unlisted-model", confirmed=False, interactive=False) is False
    assert _preflight(smart_model="some-unlisted-model", confirmed=True) is True


def test_estimate_known_model_is_positive():
    est = estimate_ceiling_usd(6, "gpt-4o-mini")
    assert est is not None and est > 0
