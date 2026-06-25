"""Load the Kaggle procurement CSV into MongoDB with proper typing.

Run:
    python -m app.ingestion.load_csv ../data/purchases.csv [--drop]

Why typing matters: the dataset's headline questions need date bucketing
(quarter/month) and numeric ``$sum`` over prices. Strings like ``"$1,234.56"``
and ``"06/30/2014"`` break those aggregations, so we coerce:
- columns whose name implies a date   -> ``datetime`` (ISODate)
- columns whose name implies currency -> ``float``
- columns whose name implies quantity -> numeric
Headers are normalized to snake_case (see ``domain.fields``) so the agent and
the loader share one vocabulary.
"""

from __future__ import annotations

import argparse
import math
import re
import sys

import numpy as np
import pandas as pd
from pymongo.collection import Collection

from app.core.logging import get_logger
from app.db.mongo import create_client, get_collection
from app.domain import fields as F
from app.domain.fields import ColumnRole, detect_role, slugify

logger = get_logger(__name__)

_CURRENCY_CLEAN_RE = re.compile(r"[^0-9.\-]")

# Indexes created post-load (only for fields that actually exist).
_INDEX_FIELDS = (
    F.CREATION_DATE, F.PURCHASE_DATE, F.TOTAL_PRICE,
    F.ITEM_NAME, F.DEPARTMENT_NAME, F.SUPPLIER_NAME,
)


def _clean_currency(series: pd.Series) -> pd.Series:
    cleaned = (
        series.astype("string")
        .str.replace(r"\((.*)\)", r"-\1", regex=True)  # (123) -> -123
        .str.replace(_CURRENCY_CLEAN_RE, "", regex=True)
        .replace({"": None, "-": None, ".": None})
    )
    return pd.to_numeric(cleaned, errors="coerce")


def _clean_value(v):
    """Make a single cell BSON-safe (no NaN/NaT/numpy scalars)."""
    if isinstance(v, pd.Timestamp):
        return None if pd.isna(v) else v.to_pydatetime()
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(v, np.generic):
        return v.item()
    if isinstance(v, float) and math.isnan(v):
        return None
    return v


def _coerce_chunk(chunk: pd.DataFrame) -> pd.DataFrame:
    chunk = chunk.rename(columns={c: slugify(str(c)) for c in chunk.columns})
    for col in chunk.columns:
        role = detect_role(col)
        if role is ColumnRole.CURRENCY:
            chunk[col] = _clean_currency(chunk[col])
        elif role is ColumnRole.DATE:
            chunk[col] = pd.to_datetime(chunk[col], errors="coerce")
        elif role is ColumnRole.QUANTITY:
            chunk[col] = pd.to_numeric(chunk[col], errors="coerce")
    return chunk


def _records(chunk: pd.DataFrame) -> list[dict]:
    return [{k: _clean_value(v) for k, v in row.items()} for row in chunk.to_dict("records")]


def ingest_csv(
    path: str,
    collection: Collection,
    *,
    chunksize: int = 10_000,
    drop_existing: bool = False,
) -> int:
    if drop_existing:
        logger.info("Dropping existing collection '%s'.", collection.name)
        collection.drop()

    total = 0
    for i, chunk in enumerate(pd.read_csv(path, chunksize=chunksize, dtype=str)):
        coerced = _coerce_chunk(chunk)
        records = _records(coerced)
        if records:
            collection.insert_many(records, ordered=False)
            total += len(records)
            logger.info("Inserted chunk %d (%d docs, %d total).", i + 1, len(records), total)

    _create_indexes(collection)
    logger.info("Ingestion complete: %d documents in '%s'.", total, collection.name)
    return total


def _create_indexes(collection: Collection) -> None:
    sample = collection.find_one()
    present = set(sample.keys()) if sample else set()
    for field_name in _INDEX_FIELDS:
        if field_name in present:
            collection.create_index(field_name)
            logger.info("Created index on '%s'.", field_name)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load procurement CSV into MongoDB.")
    parser.add_argument("csv_path", help="Path to the dataset CSV.")
    parser.add_argument("--drop", action="store_true", help="Drop the collection first.")
    parser.add_argument("--chunksize", type=int, default=10_000)
    args = parser.parse_args(argv)

    client = create_client()
    collection = get_collection(client)
    try:
        ingest_csv(
            args.csv_path,
            collection,
            chunksize=args.chunksize,
            drop_existing=args.drop,
        )
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
