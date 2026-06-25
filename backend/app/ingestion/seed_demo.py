"""Seed the configured collection with synthetic demo data.

Lets you test the assistant immediately — no Kaggle download, no LLM, **no API
cost**. Replace with the real dataset later via ``load_csv.py``.

Run:
    python -m app.ingestion.seed_demo            # 400 docs into the configured collection
    python -m app.ingestion.seed_demo --n 1000
"""

from __future__ import annotations

import argparse
import sys

from pymongo.collection import Collection

from app.core.logging import get_logger
from app.db.mongo import create_client, get_collection
from app.ingestion.load_csv import _clean_value
from app.ingestion.synthetic import make_synthetic

logger = get_logger(__name__)

_INDEX_FIELDS = ("creation_date", "total_price", "item_name", "department_name", "supplier_name")


def seed(collection: Collection, *, n: int = 400, drop: bool = True) -> int:
    if drop:
        collection.drop()
    df = make_synthetic(n=n)
    records = [{k: _clean_value(v) for k, v in row.items()} for row in df.to_dict("records")]
    collection.insert_many(records)
    for field_name in _INDEX_FIELDS:
        collection.create_index(field_name)
    return len(records)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed synthetic demo data (no API cost).")
    parser.add_argument("--n", type=int, default=400)
    parser.add_argument("--keep", action="store_true", help="Do not drop existing docs first.")
    args = parser.parse_args(argv)

    client = create_client()
    collection = get_collection(client)
    try:
        count = seed(collection, n=args.n, drop=not args.keep)
        logger.info("Seeded %d synthetic documents into '%s'.", count, collection.name)
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
