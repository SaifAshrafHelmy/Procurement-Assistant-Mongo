"""Canonical field names and column-role detection.

Raw CSV headers from the Kaggle dataset (e.g. ``"Total Price"``, ``"Creation
Date"``) are normalized to snake_case on ingestion. MongoDB queries, prompts,
and the mock provider all reference these normalized names — keeping a single
source of truth here prevents drift between the loader and the agent.
"""

from __future__ import annotations

import re
from enum import StrEnum

# --- Canonical (normalized) names for the fields the agent reasons about. ---
# These equal ``slugify()`` of the corresponding raw CSV headers.
CREATION_DATE = "creation_date"
PURCHASE_DATE = "purchase_date"
FISCAL_YEAR = "fiscal_year"
ITEM_NAME = "item_name"
ITEM_DESCRIPTION = "item_description"
QUANTITY = "quantity"
UNIT_PRICE = "unit_price"
TOTAL_PRICE = "total_price"
SUPPLIER_NAME = "supplier_name"
DEPARTMENT_NAME = "department_name"
ACQUISITION_TYPE = "acquisition_type"
ACQUISITION_METHOD = "acquisition_method"


class ColumnRole(StrEnum):
    """Semantic role used to pick a type-coercion strategy on ingestion."""

    DATE = "date"
    CURRENCY = "currency"
    QUANTITY = "quantity"
    TEXT = "text"


_SLUG_RE = re.compile(r"[^a-z0-9]+")


def slugify(header: str) -> str:
    """Normalize a raw CSV header to a snake_case Mongo-friendly field name."""
    return _SLUG_RE.sub("_", header.strip().lower()).strip("_")


def detect_role(field_name: str) -> ColumnRole:
    """Best-effort role detection from a normalized field name.

    Heuristic and name-based so ingestion stays resilient to small header
    variations between dataset versions.
    """
    name = field_name.lower()
    if "date" in name:
        return ColumnRole.DATE
    if any(token in name for token in ("price", "cost", "amount", "total")):
        return ColumnRole.CURRENCY
    if any(token in name for token in ("quantity", "qty")):
        return ColumnRole.QUANTITY
    return ColumnRole.TEXT
