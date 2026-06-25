"""Static validation of LLM-generated MongoDB queries.

Runs *before* execution, with no LLM call, so it is fast and free. It enforces
what we never delegate to the model:
1. **Safety** — read-only only; reject write/JS/server-side/metadata operators.
2. **Structure** — well-formed pipeline; valid ``$group`` shapes; no ``$$`` operator
   keys; cap unbounded output with ``$limit``.

Field-existence is a *soft* signal (warnings only). It is tracked stage-by-stage
so a ``$match`` on a field computed by an earlier ``$group``/``$project`` does not
produce a false "unknown field" warning.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Operators that write data, run server-side code, or read server metadata —
# none are needed for read-only analytics on one collection.
FORBIDDEN_OPERATORS = {
    "$out", "$merge", "$function", "$accumulator", "$where",
    "$unionWith", "$collStats", "$indexStats", "$planCacheStats",
}

# Stages that already bound or terminate output.
_TERMINAL_STAGES = {"$count", "$limit"}


@dataclass
class ValidationResult:
    ok: bool
    pipeline: list[dict]
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    limit_applied: int | None = None  # set if we injected a $limit


def _scan_forbidden(obj, found: set[str]) -> None:
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key in FORBIDDEN_OPERATORS:
                found.add(key)
            _scan_forbidden(value, found)
    elif isinstance(obj, list):
        for item in obj:
            _scan_forbidden(item, found)


def _scan_double_dollar_keys(obj, found: set[str]) -> None:
    """Find dict KEYS starting with '$$' (invalid operators like '$$eq').

    Values such as '$$ROOT' or '$$dept' are fine — those are variable references.
    """
    if isinstance(obj, dict):
        for key, value in obj.items():
            if isinstance(key, str) and key.startswith("$$"):
                found.add(key)
            _scan_double_dollar_keys(value, found)
    elif isinstance(obj, list):
        for item in obj:
            _scan_double_dollar_keys(item, found)


def _check_group_shapes(pipeline: list[dict], errors: list[str]) -> None:
    """Each $group output field (except _id) must be ONE accumulator.

    Catches the common LLM mistake of nesting accumulators, e.g.
    {"order_count": {"$sum": 1, "total_value": {"$sum": "$total_price"}}}.
    """
    for stage in pipeline:
        if not isinstance(stage, dict) or "$group" not in stage:
            continue
        group = stage["$group"]
        if not isinstance(group, dict):
            errors.append("$group must be an object.")
            continue
        for key, value in group.items():
            if key == "_id":
                continue
            if not isinstance(value, dict) or len(value) != 1 or not next(iter(value)).startswith("$"):
                errors.append(
                    f"Invalid $group field '{key}': each output field must be a single "
                    'accumulator like {"$sum": ...}; do not nest accumulators.'
                )


def _walk_match(match, fields: set[str]) -> None:
    if isinstance(match, dict):
        for key, value in match.items():
            if key in ("$and", "$or", "$nor"):
                if isinstance(value, list):
                    for sub in value:
                        _walk_match(sub, fields)
            elif not key.startswith("$"):  # plain field key (skips $expr, etc.)
                fields.add(key.split(".")[0])


def _field_issues(pipeline: list[dict], known_fields: set[str]) -> tuple[list[str], list[str]]:
    """Track available fields stage-by-stage and flag bad ``$match`` references.

    Returns (errors, warnings):
    - **error** when a ``$match`` references a real SOURCE field that an earlier
      ``$group``/``$project`` already dropped — the tell-tale sign of a
      "$match-after-$group" ordering bug (it would silently return 0 rows).
      Raising it as an error triggers the agent's retry loop to fix the order.
    - **warning** for an otherwise-unknown field (possible typo / field we don't
      know about), which we don't hard-block to avoid false positives.
    """
    if not known_fields:
        return [], []
    errors: list[str] = []
    warnings: list[str] = []
    available = set(known_fields)

    for stage in pipeline:
        if not isinstance(stage, dict):
            continue
        if "$match" in stage:
            refs: set[str] = set()
            _walk_match(stage["$match"], refs)
            for f in sorted(refs - available):
                if f in known_fields:
                    errors.append(
                        f"$match references '{f}', which is not available here because an "
                        "earlier $group/$project dropped it. Put this $match BEFORE the $group."
                    )
                else:
                    warnings.append(f"Query references unknown field '{f}'.")
        if "$group" in stage and isinstance(stage["$group"], dict):
            available = {"_id"} | {k for k in stage["$group"] if k != "_id"}
        elif "$project" in stage and isinstance(stage["$project"], dict):
            proj = stage["$project"]
            available = {k for k, v in proj.items() if v not in (0, False)}
            if proj.get("_id", 1) not in (0, False):
                available.add("_id")
        elif "$addFields" in stage or "$set" in stage:
            add = stage.get("$addFields") or stage.get("$set") or {}
            if isinstance(add, dict):
                available |= set(add.keys())
        elif "$unset" in stage:
            names = stage["$unset"]
            names = [names] if isinstance(names, str) else (names if isinstance(names, list) else [])
            available -= set(names)
        elif "$facet" in stage and isinstance(stage["$facet"], dict):
            available = set(stage["$facet"].keys())
        elif "$count" in stage and isinstance(stage["$count"], str):
            available = {stage["$count"]}
    return errors, warnings


def validate_query(
    operation: str,
    pipeline,
    *,
    known_fields: set[str],
    result_limit: int,
) -> ValidationResult:
    errors: list[str] = []

    if operation not in ("aggregate", "find"):
        errors.append(f"Unsupported operation '{operation}'. Use 'aggregate' or 'find'.")

    if not isinstance(pipeline, list):
        errors.append("Pipeline must be a list of stages.")
        return ValidationResult(ok=False, pipeline=[], errors=errors)

    for i, stage in enumerate(pipeline):
        if not isinstance(stage, dict):
            errors.append(f"Stage {i} is not an object.")

    forbidden: set[str] = set()
    _scan_forbidden(pipeline, forbidden)
    if forbidden:
        errors.append(f"Forbidden operator(s): {', '.join(sorted(forbidden))}.")

    double_dollar: set[str] = set()
    _scan_double_dollar_keys(pipeline, double_dollar)
    if double_dollar:
        errors.append(
            f"Invalid operator key(s): {', '.join(sorted(double_dollar))}. "
            "Operators use one '$'; '$$' is only for variable references (as values like '$$ROOT')."
        )

    _check_group_shapes(pipeline, errors)

    if errors:
        return ValidationResult(ok=False, pipeline=pipeline, errors=errors)

    field_errors, warnings = _field_issues(pipeline, known_fields)
    if field_errors:
        # A $match on a dropped source field would silently return 0 rows — fail so
        # the agent retries and fixes the stage order (e.g. $match before $group).
        return ValidationResult(ok=False, pipeline=pipeline, errors=field_errors, warnings=warnings)

    # Ensure output is bounded.
    safe_pipeline = list(pipeline)
    stage_ops = {op for stage in safe_pipeline for op in stage}
    limit_applied: int | None = None
    if not (_TERMINAL_STAGES & stage_ops):
        safe_pipeline.append({"$limit": result_limit})
        limit_applied = result_limit

    return ValidationResult(
        ok=True, pipeline=safe_pipeline, warnings=warnings, limit_applied=limit_applied
    )
