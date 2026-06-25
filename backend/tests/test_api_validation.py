"""Request-validation tests (no DB / no network)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.api.schemas import ChatRequest


def test_message_required():
    with pytest.raises(ValidationError):
        ChatRequest(message="")


def test_message_length_capped():
    # Oversized input is rejected before reaching the LLM (token-cost guard).
    with pytest.raises(ValidationError):
        ChatRequest(message="x" * 2001)


def test_valid_message_accepted():
    req = ChatRequest(message="How many orders in 2014?")
    assert req.session_id is None
