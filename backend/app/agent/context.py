"""Dependency container shared by all agent nodes."""

from __future__ import annotations

from dataclasses import dataclass

from pymongo.collection import Collection

from app.config import Settings
from app.db.schema_introspector import SchemaCard
from app.llm.base import LLMClient


@dataclass
class AgentContext:
    llm: LLMClient
    collection: Collection
    schema_card: SchemaCard
    settings: Settings

    @property
    def schema_text(self) -> str:
        return self.schema_card.render()

    @property
    def known_fields(self) -> set[str]:
        return self.schema_card.field_names()
