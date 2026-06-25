"""Safe execution of a validated pipeline against MongoDB.

The LLM emits dates as Extended JSON (``{"$date": "..."}``); ``bson.json_util``
converts those markers into real BSON types before execution, and serializes
results back into JSON-safe structures for the API and the synthesizer.
"""

from __future__ import annotations

import json
from typing import Any

from bson import json_util
from pymongo.collection import Collection


def to_bson(spec: Any) -> Any:
    """Convert Extended-JSON markers (e.g. {"$date": ...}) into BSON types."""
    return json_util.loads(json.dumps(spec))


def to_jsonable(docs: list[dict]) -> list[dict]:
    """Convert BSON results (datetime/ObjectId) into JSON-safe structures."""
    return json.loads(json_util.dumps(docs))


def execute_pipeline(
    collection: Collection,
    pipeline: list[dict],
    *,
    timeout_ms: int,
) -> list[dict]:
    bson_pipeline = to_bson(pipeline)
    # allowDiskUse lets large $sort/$group spill to disk instead of erroring at the
    # 100MB in-memory limit; maxTimeMS bounds runtime.
    cursor = collection.aggregate(bson_pipeline, maxTimeMS=timeout_ms, allowDiskUse=True)
    return to_jsonable(list(cursor))
