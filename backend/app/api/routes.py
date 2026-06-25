"""HTTP routes for the procurement assistant."""

from __future__ import annotations

import time
import uuid

from fastapi import APIRouter, Request

from app.agent.service import ProcurementAgent
from app.api.schemas import ChatRequest, ChatResponse, HealthResponse, SchemaResponse
from app.core.logging import get_logger
from app.db.schema_introspector import SchemaCard

router = APIRouter()
logger = get_logger(__name__)

# Cap stored history turns to keep token cost (and memory) bounded.
_MAX_HISTORY_TURNS = 8


@router.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest, request: Request) -> ChatResponse:
    agent: ProcurementAgent = request.app.state.agent
    sessions: dict[str, list[dict[str, str]]] = request.app.state.sessions

    session_id = req.session_id or str(uuid.uuid4())
    history = sessions.get(session_id, [])

    started = time.perf_counter()
    result = agent.answer(req.message, history=history)
    took_ms = int((time.perf_counter() - started) * 1000)

    # Persist the turn for follow-up questions (bounded).
    history = [
        *history,
        {"role": "user", "content": req.message},
        {"role": "assistant", "content": result.answer},
    ][-_MAX_HISTORY_TURNS * 2:]
    sessions[session_id] = history

    return ChatResponse(
        session_id=session_id,
        answer=result.answer,
        category=result.category,
        operation=result.operation,
        pipeline=result.pipeline,
        rationale=result.rationale,
        results=result.results,
        result_count=result.result_count,
        retries=result.retries,
        warnings=result.warnings,
        cost=result.cost,
        took_ms=took_ms,
        followups=result.followups,
        is_truncated=result.is_truncated,
    )


@router.get("/schema", response_model=SchemaResponse)
def schema(request: Request) -> SchemaResponse:
    card: SchemaCard = request.app.state.schema_card
    return SchemaResponse(
        collection=card.collection,
        doc_count=card.doc_count,
        fields=[
            {
                "name": f.name,
                "types": f.types,
                "distinct_values": f.distinct_values,
                "high_cardinality": f.high_cardinality,
                "minimum": f.minimum,
                "maximum": f.maximum,
            }
            for f in card.fields
        ],
        rendered=card.render(),
    )


@router.get("/health", response_model=HealthResponse)
def health(request: Request) -> HealthResponse:
    settings = request.app.state.settings
    client = request.app.state.mongo_client
    collection = request.app.state.collection

    mongo_connected = True
    doc_count = 0
    try:
        client.admin.command("ping")
        doc_count = collection.estimated_document_count()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Health check: Mongo not reachable: %s", exc)
        mongo_connected = False

    return HealthResponse(
        status="ok" if mongo_connected else "degraded",
        provider=settings.llm_provider,
        mongo_connected=mongo_connected,
        doc_count=doc_count,
    )
