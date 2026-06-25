"""Deterministic synthetic dataset generator.

Used both by the demo seeder (``seed_demo.py``) and the eval harness so the same
data shape backs offline testing and accuracy measurement. A fixed seed makes
results reproducible.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta

import pandas as pd

ITEMS = ["PEN", "DESK", "LAPTOP", "CHAIR", "MONITOR"]
DEPARTMENTS = ["Health", "Transportation", "Education"]
SUPPLIERS = ["Acme Corp", "Globex", "Initech"]


def make_synthetic(n: int = 400, seed: int = 42) -> pd.DataFrame:
    rng = random.Random(seed)
    start = datetime(2013, 1, 1)
    rows = []
    for _ in range(n):
        day = start + timedelta(days=rng.randint(0, 729))  # spans 2013–2014
        qty = rng.randint(1, 25)
        unit = round(rng.uniform(5, 500), 2)
        rows.append(
            {
                "creation_date": day,
                "item_name": ITEMS[rng.randrange(len(ITEMS))],
                "department_name": DEPARTMENTS[rng.randrange(len(DEPARTMENTS))],
                "supplier_name": SUPPLIERS[rng.randrange(len(SUPPLIERS))],
                "quantity": qty,
                "unit_price": unit,
                "total_price": round(qty * unit, 2),
            }
        )
    df = pd.DataFrame(rows)
    df["creation_date"] = pd.to_datetime(df["creation_date"])
    return df
