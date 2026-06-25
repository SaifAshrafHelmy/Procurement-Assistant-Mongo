"""Evaluation runner.

Loads data (synthetic by default, or a real CSV), inserts it into a target
(in-memory mongomock by default, or the configured MongoDB), builds the agent
with the configured/overridden provider, runs every case, and prints an
accuracy + cost report.

Examples:
    # Offline, zero-cost smoke benchmark (in-memory + mock provider):
    python -m evals.run_eval --mongo            # real Mongo for date operators
    python -m evals.run_eval --provider mock --mongo

    # Against the real dataset + a real provider:
    python -m evals.run_eval --mongo --csv ../data/purchases.csv --provider anthropic
"""

from __future__ import annotations

import argparse
import sys
import time

import mongomock
import pandas as pd

from app.agent.context import AgentContext
from app.agent.service import ProcurementAgent
from app.config import get_settings
from app.db.mongo import create_client
from app.db.schema_introspector import build_schema_card
from app.ingestion.load_csv import _clean_value, _coerce_chunk
from app.llm.factory import build_llm_client
from evals.cases import CASES
from evals.cost_guard import preflight
from evals.synthetic import make_synthetic


def _load_dataframe(csv: str | None, limit: int | None) -> pd.DataFrame:
    if csv:
        df = pd.read_csv(csv, dtype=str)
        if limit:
            df = df.head(limit)
        return _coerce_chunk(df)
    return make_synthetic()


def _records(df: pd.DataFrame) -> list[dict]:
    return [{k: _clean_value(v) for k, v in row.items()} for row in df.to_dict("records")]


def _make_collection(settings, use_real: bool, coll_name: str, df: pd.DataFrame):
    client = create_client(settings) if use_real else mongomock.MongoClient()
    coll = client[settings.mongo_db][coll_name]
    coll.drop()
    coll.insert_many(_records(df))
    return client, coll


def _report(rows, settings) -> float:
    passed = sum(1 for _, res, _, _ in rows if res.passed)
    total = len(rows)
    print("=" * 74)
    print(f"Procurement Assistant - Evaluation (provider={settings.llm_provider})")
    print("=" * 74)
    total_cost = 0.0
    for case, res, ans, took in rows:
        mark = "PASS" if res.passed else "FAIL"
        total_cost += ans.cost.get("total_cost_usd", 0.0)
        print(f"[{mark}] {case.id:22s} {took:5d}ms  retries={ans.retries}")
        print(f"       Q: {case.question}")
        print(f"       expected={res.expected!r}  actual={res.actual!r}")
    print("-" * 74)
    acc = passed / total if total else 0.0
    print(f"Accuracy: {passed}/{total} = {acc:.0%}    est. total LLM cost: ${total_cost:.6f}")
    print("=" * 74)
    return acc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the procurement-agent evaluation.")
    parser.add_argument("--provider", default=None, help="Override LLM_PROVIDER for this run.")
    parser.add_argument("--mongo", action="store_true", help="Use the configured MongoDB (else mongomock).")
    parser.add_argument("--csv", default=None, help="Evaluate against a real CSV instead of synthetic data.")
    parser.add_argument("--limit", type=int, default=None, help="Row cap when using --csv.")
    parser.add_argument("--collection", default="eval_purchases", help="Target collection name.")
    parser.add_argument("--min-accuracy", type=float, default=0.0, help="Exit non-zero below this.")
    parser.add_argument("--yes-spend", action="store_true", help="Opt in to a PAID provider run.")
    parser.add_argument("--max-spend-usd", type=float, default=0.10, help="Hard spend cap (USD).")
    args = parser.parse_args(argv)

    overrides = {"llm_provider": args.provider} if args.provider else {}
    settings = get_settings().model_copy(update=overrides)

    # Cost guard: refuse accidental paid runs BEFORE constructing any client or
    # making an API call. Model names come from settings so no client is needed.
    allowed = preflight(
        provider=settings.llm_provider,
        num_cases=len(CASES),
        fast_model=settings.llm_model_fast or "(provider default)",
        smart_model=settings.llm_model_smart or "(provider default)",
        max_spend_usd=args.max_spend_usd,
        confirmed=args.yes_spend,
        interactive=sys.stdin.isatty(),
    )
    if not allowed:
        return 2

    df = _load_dataframe(args.csv, args.limit)
    client, coll = _make_collection(settings, args.mongo, args.collection, df)
    try:
        ctx = AgentContext(
            llm=build_llm_client(settings),  # built only after the guard passes
            collection=coll,
            schema_card=build_schema_card(coll),
            settings=settings,
        )
        agent = ProcurementAgent(ctx)

        rows = []
        spent = 0.0
        for case in CASES:
            started = time.perf_counter()
            ans = agent.answer(case.question)
            took = int((time.perf_counter() - started) * 1000)
            rows.append((case, case.check(ans, df), ans, took))

            # Layer 3: hard mid-run ceiling — stop before doing more damage.
            spent += ans.cost.get("total_cost_usd", 0.0)
            if spent > args.max_spend_usd:
                print(
                    f"\n!! COST CAP HIT: spent ${spent:.4f} > cap ${args.max_spend_usd:.4f}. "
                    f"Stopping after {len(rows)}/{len(CASES)} cases."
                )
                break

        accuracy = _report(rows, settings)
    finally:
        if hasattr(client, "close"):
            client.close()

    return 0 if accuracy >= args.min_accuracy else 1


if __name__ == "__main__":
    sys.exit(main())
