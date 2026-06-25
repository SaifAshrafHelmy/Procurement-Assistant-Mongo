"""Schema introspection -> a compact "schema card" for the LLM.

Grounding the model in the *real* field names, types, enumerated categorical
values, and date/price ranges is the single biggest accuracy lever — and it is
far cheaper than dumping data rows into the prompt. The card is built once at
startup and reused (and is prompt-cache friendly because it is static).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from pymongo.collection import Collection

from app.core.logging import get_logger
from app.domain import fields as F

logger = get_logger(__name__)

# Fields worth reporting a min/max range for in the card. Limited to indexed
# fields so the min/max lookups stay O(log n) (no unindexed in-memory sort).
_RANGE_FIELDS = (F.CREATION_DATE, F.PURCHASE_DATE, F.TOTAL_PRICE)


def _py_type_name(value: Any) -> str:
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, datetime):
        return "datetime"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    if value is None:
        return "null"
    return type(value).__name__


@dataclass
class FieldInfo:
    name: str
    types: list[str] = field(default_factory=list)
    distinct_values: list[Any] | None = None  # enumerated when low-cardinality
    high_cardinality: bool = False  # too many values to enumerate -> match via regex
    minimum: Any = None
    maximum: Any = None


@dataclass
class SchemaCard:
    collection: str
    doc_count: int
    fields: list[FieldInfo] = field(default_factory=list)

    def field_names(self) -> set[str]:
        return {f.name for f in self.fields}

    def render(self) -> str:
        """Render a compact, token-economical description for prompts."""
        if not self.fields:
            return f"Collection '{self.collection}' is empty; no schema available."
        lines = [
            f"Collection: {self.collection} (~{self.doc_count} documents)",
            "Fields (name: type — details):",
        ]
        for f in self.fields:
            types = "|".join(f.types) or "unknown"
            detail = ""
            if f.distinct_values is not None:
                vals = ", ".join(str(v) for v in f.distinct_values)
                detail = f" — values: [{vals}]"
            elif f.high_cardinality:
                detail = " — many distinct values (filter with a case-insensitive regex)"
            elif f.minimum is not None or f.maximum is not None:
                detail = f" — range: {f.minimum} .. {f.maximum}"
            lines.append(f"  - {f.name}: {types}{detail}")
        return "\n".join(lines)


def _fallback_card(collection_name: str) -> SchemaCard:
    """Card used when the collection is empty (data not yet loaded)."""
    canonical = [
        F.CREATION_DATE, F.PURCHASE_DATE, F.FISCAL_YEAR, F.ITEM_NAME,
        F.ITEM_DESCRIPTION, F.QUANTITY, F.UNIT_PRICE, F.TOTAL_PRICE,
        F.SUPPLIER_NAME, F.DEPARTMENT_NAME, F.ACQUISITION_TYPE, F.ACQUISITION_METHOD,
    ]
    return SchemaCard(
        collection=collection_name,
        doc_count=0,
        fields=[FieldInfo(name=n, types=["unknown"]) for n in canonical],
    )


def build_schema_card(
    collection: Collection,
    *,
    sample_size: int = 200,
    max_distinct: int = 25,
) -> SchemaCard:
    try:
        doc_count = collection.estimated_document_count()
    except Exception as exc:  # pragma: no cover - depends on live DB
        logger.warning("Could not count documents: %s", exc)
        doc_count = 0

    if doc_count == 0:
        logger.info("Collection empty; using fallback schema card.")
        return _fallback_card(collection.name)

    sample = list(collection.find({}).limit(sample_size))

    # Collect types per field across the sample (preserve first-seen order).
    types_by_field: dict[str, set[str]] = {}
    order: list[str] = []
    for doc in sample:
        for key, value in doc.items():
            if key == "_id":
                continue
            if key not in types_by_field:
                types_by_field[key] = set()
                order.append(key)
            types_by_field[key].add(_py_type_name(value))

    fields: list[FieldInfo] = []
    for name in order:
        info = FieldInfo(name=name, types=sorted(types_by_field[name]))
        is_stringy = types_by_field[name] <= {"string", "null"}

        # Enumerate values only for genuinely low-cardinality categorical fields.
        # We gate the (full-scan) distinct() behind a cheap sample-cardinality
        # check: if even the small sample already shows more than `max_distinct`
        # values, the field is high-cardinality (e.g. descriptions, supplier
        # names) — skip the scan and tell the model to filter it with a regex.
        if is_stringy:
            sample_values = {
                doc.get(name) for doc in sample if isinstance(doc.get(name), str)
            }
            if len(sample_values) <= max_distinct:
                try:
                    distinct = [d for d in collection.distinct(name) if d is not None]
                except Exception:  # pragma: no cover
                    distinct = []
                if 0 < len(distinct) <= max_distinct:
                    info.distinct_values = sorted(distinct)
                elif len(distinct) > max_distinct:
                    info.high_cardinality = True
            else:
                info.high_cardinality = True

        # Min/max for the important numeric/date fields.
        if name in _RANGE_FIELDS:
            try:
                info.minimum = _extreme(collection, name, ascending=True)
                info.maximum = _extreme(collection, name, ascending=False)
            except Exception:  # pragma: no cover - driver-specific edge cases
                pass

        fields.append(info)

    return SchemaCard(collection=collection.name, doc_count=doc_count, fields=fields)


def _extreme(collection: Collection, field_name: str, *, ascending: bool) -> Any:
    direction = 1 if ascending else -1
    doc = collection.find_one(
        {field_name: {"$ne": None}}, sort=[(field_name, direction)]
    )
    if not doc:
        return None
    value = doc.get(field_name)
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return value
