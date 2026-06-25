"""Tests for schema introspection (no network; in-memory Mongo)."""

from __future__ import annotations

import mongomock

from app.db.schema_introspector import build_schema_card


def test_enumerates_low_card_and_flags_high_card():
    client = mongomock.MongoClient()
    coll = client["t"]["purchases"]
    coll.insert_many(
        [{"status": "A" if i % 2 else "B", "note": f"unique-{i}"} for i in range(60)]
    )

    card = build_schema_card(coll, max_distinct=25)
    by_name = {f.name: f for f in card.fields}

    # Low-cardinality categorical -> enumerated.
    assert by_name["status"].distinct_values == ["A", "B"]
    assert by_name["status"].high_cardinality is False

    # High-cardinality text -> flagged for regex, NOT enumerated (no wasted scan).
    assert by_name["note"].high_cardinality is True
    assert by_name["note"].distinct_values is None


def test_empty_collection_uses_fallback():
    client = mongomock.MongoClient()
    coll = client["t"]["purchases"]
    card = build_schema_card(coll)
    assert card.doc_count == 0
    assert card.field_names()  # canonical fallback fields present
