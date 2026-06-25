"""Unit tests for the static query validator (no DB / no LLM needed)."""

from __future__ import annotations

from app.agent.validation import validate_query

KNOWN = {"creation_date", "total_price", "item_name", "department_name"}


def test_rejects_unsupported_operation():
    res = validate_query("update", [{"$match": {}}], known_fields=KNOWN, result_limit=100)
    assert not res.ok
    assert any("operation" in e.lower() for e in res.errors)


def test_rejects_nested_group_accumulator():
    # The exact malformed shape gpt-4o-mini produced.
    pipeline = [{"$group": {"_id": "$department_name",
                            "order_count": {"$sum": 1, "total": {"$sum": "$total_price"}}}}]
    res = validate_query("aggregate", pipeline, known_fields=KNOWN, result_limit=100)
    assert not res.ok
    assert any("$group" in e for e in res.errors)


def test_accepts_valid_multi_accumulator_group():
    pipeline = [{"$group": {"_id": "$department_name",
                            "orders": {"$sum": 1}, "avg_value": {"$avg": "$total_price"}}}]
    res = validate_query("aggregate", pipeline, known_fields=KNOWN, result_limit=100)
    assert res.ok


def test_rejects_double_dollar_operator_key():
    pipeline = [{"$match": {"$expr": {"$$eq": ["$a", "$b"]}}}]
    res = validate_query("aggregate", pipeline, known_fields=KNOWN, result_limit=100)
    assert not res.ok
    assert any("$$" in e for e in res.errors)


def test_allows_double_dollar_variable_as_value():
    # "$$ROOT" as a VALUE is valid (variable reference), not an operator key.
    pipeline = [{"$group": {"_id": "$department_name", "top": {"$first": "$$ROOT"}}}]
    res = validate_query("aggregate", pipeline, known_fields=KNOWN, result_limit=100)
    assert res.ok


def test_no_false_warning_on_computed_field_after_group():
    pipeline = [
        {"$group": {"_id": "$department_name", "orders": {"$sum": 1}}},
        {"$match": {"orders": {"$gte": 5}}},
    ]
    res = validate_query("aggregate", pipeline, known_fields=KNOWN, result_limit=100)
    assert res.ok
    assert not any("orders" in w for w in res.warnings)


def test_rejects_match_on_source_field_dropped_by_group():
    # The "$match-after-$group" bug: filtering creation_date AFTER grouping, where
    # it no longer exists -> would silently return 0 rows. Must be a hard error.
    pipeline = [
        {"$group": {"_id": "$supplier_name", "order_count": {"$sum": 1}}},
        {"$match": {"creation_date": {"$gte": {"$date": "2014-01-01T00:00:00Z"}}}},
        {"$sort": {"order_count": -1}},
        {"$limit": 5},
    ]
    res = validate_query("aggregate", pipeline, known_fields=KNOWN, result_limit=100)
    assert not res.ok
    assert any("creation_date" in e for e in res.errors)


def test_rejects_unionwith_stage():
    res = validate_query("aggregate", [{"$unionWith": "secret"}], known_fields=KNOWN, result_limit=100)
    assert not res.ok


def test_limit_applied_is_reported():
    res = validate_query("aggregate", [{"$match": {"item_name": "PEN"}}],
                         known_fields=KNOWN, result_limit=250)
    assert res.ok
    assert res.limit_applied == 250


def test_rejects_forbidden_operators():
    pipeline = [{"$match": {"x": 1}}, {"$out": "evil"}]
    res = validate_query("aggregate", pipeline, known_fields=KNOWN, result_limit=100)
    assert not res.ok
    assert any("$out" in e for e in res.errors)


def test_rejects_where_injection():
    pipeline = [{"$match": {"$where": "function(){return true}"}}]
    res = validate_query("aggregate", pipeline, known_fields=KNOWN, result_limit=100)
    assert not res.ok


def test_injects_limit_when_unbounded():
    pipeline = [{"$match": {"item_name": "PEN"}}]
    res = validate_query("aggregate", pipeline, known_fields=KNOWN, result_limit=250)
    assert res.ok
    assert res.pipeline[-1] == {"$limit": 250}


def test_no_limit_when_count_present():
    pipeline = [{"$match": {"item_name": "PEN"}}, {"$count": "n"}]
    res = validate_query("aggregate", pipeline, known_fields=KNOWN, result_limit=250)
    assert res.ok
    assert all("$limit" not in stage for stage in res.pipeline)


def test_warns_on_unknown_match_field():
    pipeline = [{"$match": {"made_up_field": 1}}]
    res = validate_query("aggregate", pipeline, known_fields=KNOWN, result_limit=250)
    assert res.ok  # soft check -> warning, not failure
    assert any("made_up_field" in w for w in res.warnings)


def test_pipeline_must_be_list():
    res = validate_query("aggregate", {"$match": {}}, known_fields=KNOWN, result_limit=100)
    assert not res.ok
