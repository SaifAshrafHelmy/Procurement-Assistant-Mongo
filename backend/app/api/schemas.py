"""Pydantic request/response models for the API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="User's natural-language question.",
    )
    session_id: str | None = Field(
        None, description="Opaque conversation id; omit to start a new session."
    )


class ChatResponse(BaseModel):
    session_id: str
    answer: str
    category: str | None = None
    operation: str | None = None
    pipeline: list[dict[str, Any]] | None = None
    rationale: str | None = None
    results: list[dict[str, Any]] = []
    result_count: int = 0
    retries: int = 0
    warnings: list[str] = []
    cost: dict[str, Any] = {}
    took_ms: int = 0
    followups: list[str] = []
    is_truncated: bool = False


class SchemaResponse(BaseModel):
    collection: str
    doc_count: int
    fields: list[dict[str, Any]]
    rendered: str


class HealthResponse(BaseModel):
    status: str
    provider: str
    mongo_connected: bool
    doc_count: int
