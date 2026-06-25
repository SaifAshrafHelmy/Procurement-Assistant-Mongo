"""Re-export of the synthetic dataset generator (lives in the app layer).

Kept here so existing ``from evals.synthetic import make_synthetic`` imports
continue to work while the canonical generator lives in ``app.ingestion``.
"""

from __future__ import annotations

from app.ingestion.synthetic import DEPARTMENTS, ITEMS, SUPPLIERS, make_synthetic

__all__ = ["make_synthetic", "ITEMS", "DEPARTMENTS", "SUPPLIERS"]
