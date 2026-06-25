"""FastAPI application entrypoint.

On startup we connect to MongoDB, build the schema card once (grounding +
prompt-cache friendly), construct the configured LLM client, and compile the
agent graph. All of this is held on ``app.state`` and shared across requests.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.agent.context import AgentContext
from app.agent.service import ProcurementAgent
from app.api.routes import router
from app.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.db.mongo import create_client, get_collection
from app.db.schema_introspector import build_schema_card
from app.llm.factory import build_llm_client

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    settings = get_settings()

    client = create_client(settings)
    collection = get_collection(client, settings)
    schema_card = build_schema_card(collection)
    llm = build_llm_client(settings)

    ctx = AgentContext(
        llm=llm, collection=collection, schema_card=schema_card, settings=settings
    )

    app.state.settings = settings
    app.state.mongo_client = client
    app.state.collection = collection
    app.state.schema_card = schema_card
    app.state.agent = ProcurementAgent(ctx)
    app.state.sessions = {}

    logger.info(
        "Startup complete: provider=%s, docs=%s, fields=%d",
        settings.llm_provider,
        schema_card.doc_count,
        len(schema_card.fields),
    )
    try:
        yield
    finally:
        client.close()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="AI Procurement Assistant",
        version=__version__,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)
    return app


app = create_app()
