"""Run the live agent against ground-truth questions and write a graded report.

Ground truth was computed directly from MongoDB on the real dataset (not via the
agent), so this measures whether the LLM-driven agent reproduces correct answers.

COST: this calls the configured LLM provider and SPENDS MONEY. It is gated by the
same cost guard as the eval harness — pass --yes-spend to proceed.

    python -m evals.live_report --yes-spend
    python -m evals.live_report --yes-spend --max-spend-usd 0.20 --out ../report.md
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
import time
from pathlib import Path

from app.agent.context import AgentContext
from app.agent.service import ProcurementAgent
from app.config import get_settings
from app.db.mongo import create_client, get_collection
from app.db.schema_introspector import build_schema_card
from app.llm.factory import build_llm_client
from evals.cost_guard import preflight
from evals.matchers import name_matches, number_matches


def _num(expected):
    return {"kind": "number", "expected": expected, "check": lambda a: number_matches(expected, a)}


def _name(expected):
    return {"kind": "name", "expected": expected, "check": lambda a: name_matches(expected, a)}


# Each case: id, question, and a grader bound to the ground-truth value.
# Ground-truth values were computed directly in the Mongo shell on the real data.
CASES = [
    {"id": "total_line_items", "q": "How many line items are in the dataset in total?", **_num(346018)},
    {"id": "distinct_purchase_orders", "q": "How many distinct purchase orders are in the dataset?", **_num(200533)},
    {"id": "line_items_fy_2013_2014", "q": "How many line items were recorded in fiscal year 2013-2014?", **_num(120636)},
    {"id": "orders_q2_2014", "q": "How many orders were created in the second quarter of 2014?", **_num(40549)},
    {"id": "orders_jan_2014", "q": "How many orders were created in January 2014?", **_num(7473)},
    {"id": "total_spend_all", "q": "What is the total spending across all purchase orders?", **_num(151243580498)},
    {"id": "spend_fy_2014_2015", "q": "What was the total spending in fiscal year 2014-2015?", **_num(46860483904)},
    {"id": "top_department_by_spend", "q": "Which department had the highest total spending?", **_name("Health Care Services")},
    {"id": "corrections_total_spend", "q": "How much did the Department of Corrections and Rehabilitation spend in total?", **_num(4711857451)},
    {"id": "public_health_spend", "q": "What was the total spending by the Department of Public Health?", **_num(5621707894)},
    {"id": "most_frequent_item", "q": "What is the most frequently ordered line item?", **_name("Medical Supplies")},
    {"id": "top_supplier_by_orders", "q": "Which supplier received the most orders?", **_name("Voyager Fleet Systems")},
    {"id": "supplier_top_spend", "q": "Which supplier had the highest total spending?", **_name("Health Net Community Solutions")},
    {"id": "distinct_suppliers", "q": "How many distinct suppliers are there?", **_num(24732)},
    {"id": "distinct_departments", "q": "How many different departments are in the data?", **_num(111)},
    {"id": "avg_unit_price", "q": "What is the average unit price across all orders?", **_num(432665.14)},
    {"id": "max_line_item_value", "q": "What is the highest total_price on any single line item?", **_num(7337038064)},
    {"id": "top_acquisition_type", "q": "What is the most common acquisition type?", **_name("NON-IT Goods")},
    {"id": "top_acquisition_method", "q": "What is the most common acquisition method?", **_name("Informal Competitive")},
    {"id": "avg_order_value_2013", "q": "What was the average order value in 2013?", **_num(533679.01)},
    # ---- harder, multi-step questions (filter + group/aggregate combinations) ----
    {"id": "h_avg_itgoods_2014", "q": "What was the average order value for IT Goods purchases in 2014?", **_num(26621.59)},
    {"id": "h_publichealth_medsupplies", "q": "How much did the Department of Public Health spend on Medical Supplies?", **_num(76815)},
    {"id": "h_top_dept_fy1314", "q": "Which department spent the most in fiscal year 2013-2014?", **_name("Health Care Services")},
    {"id": "h_acqtype_top_spend", "q": "Which acquisition type had the highest total spending?", **_name("NON-IT Services")},
    {"id": "h_corrections_qty", "q": "What was the total quantity of items ordered by the Department of Corrections and Rehabilitation?", **_num(216161528)},
    {"id": "h_itgoods_q4_2013", "q": "How many IT Goods orders were placed in the fourth quarter of 2013?", **_num(3261)},
    {"id": "h_top_supplier_pct", "q": "What percentage of total spending came from the single top supplier?", **_num(8.98)},
    # ---- adversarial regression cases (previously-failed hard shapes) ----
    {"id": "adv_median", "q": "What is the median order value (not the average)?", **_num(3597.10)},
    {"id": "adv_yoy_growth", "q": "Which department's spending grew the most, in percent, from 2013 to 2014?", **_name("Traffic Safety")},
    {"id": "adv_line_items_per_po", "q": "What is the average number of line items per purchase order?", **_num(1.7255)},
    {"id": "adv_derived_vs_stored", "q": "Compute total spending as quantity times unit price - does it match the sum of total_price?", **_num(151243580498)},
    {"id": "adv_date_diff_days", "q": "On average, how many days pass between an order's creation date and its purchase date?", **_num(-62.34)},
    {"id": "adv_suppliers_gt10_depts", "q": "How many suppliers sold to more than 10 different departments?", **_num(347)},
    {"id": "adv_it_vs_else", "q": "How much was spent on IT purchases (Goods or Services) versus everything else?", **_num(6036087775)},
    {"id": "adv_top_item_per_dept", "q": "For each of the top 5 departments by total spending, what was their single most expensive line item?", **_num(7337038064)},
]


def _fmt_expected(case) -> str:
    exp = case["expected"]
    if case["kind"] == "number":
        return f"{exp:,}" if isinstance(exp, int) else f"{exp:,.2f}"
    return f'contains "{exp}"'


def _short(text: str, n: int = 70) -> str:
    text = (text or "").replace("\n", " ").strip()
    return text if len(text) <= n else text[: n - 1] + "…"


def build_report(rows, settings, doc_count: int, total_cost: float) -> str:
    passed = sum(1 for _, ok, _ in rows if ok)
    total = len(rows)
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    lines = [
        "# Live Agent Accuracy Report",
        "",
        f"- **Generated:** {now}",
        f"- **Provider:** {settings.llm_provider}  |  **models:** "
        f"{settings.llm_model_fast or '(default)'} / {settings.llm_model_smart or '(default)'}",
        f"- **Dataset:** {settings.mongo_db}.{settings.mongo_collection} ({doc_count:,} docs)",
        f"- **Score:** {passed}/{total} = {passed / total:.0%}",
        f"- **Estimated total LLM cost:** ${total_cost:.6f}",
        "",
        "> Ground truth was computed directly from MongoDB (not via the agent).",
        "> Grading is lenient: a numeric answer passes if the expected value appears in the",
        "> executed results (±1%) or the answer text; a name passes if it appears in either.",
        "",
        "## Summary",
        "",
        "| # | Question | Expected | Model answer | Grade |",
        "|---|----------|----------|--------------|-------|",
    ]
    for i, (case, ok, ans) in enumerate(rows, 1):
        grade = "✅ PASS" if ok else "❌ FAIL"
        lines.append(
            f"| {i} | {_short(case['q'], 60)} | {_fmt_expected(case)} "
            f"| {_short(ans.answer, 60)} | {grade} |"
        )

    lines += ["", "## Details", ""]
    for i, (case, ok, ans) in enumerate(rows, 1):
        grade = "PASS" if ok else "FAIL"
        cost = ans.cost.get("total_cost_usd", 0.0)
        lines += [
            f"### {i}. [{grade}] {case['q']}",
            "",
            f"- **Expected:** {_fmt_expected(case)}",
            f"- **Model answer:** {ans.answer}",
            f"- **Generated pipeline:** `{ans.pipeline}`",
            f"- **Returned results (first rows):** `{ans.results[:5]}`",
            f"- **retries:** {ans.retries}  |  **est. cost:** ${cost:.6f}",
            "",
        ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate a live agent accuracy report.")
    parser.add_argument("--yes-spend", action="store_true", help="Opt in to the PAID run.")
    parser.add_argument("--max-spend-usd", type=float, default=0.20)
    parser.add_argument("--out", default=None, help="Report path (default: evals/reports/<timestamp>.md)")
    args = parser.parse_args(argv)

    settings = get_settings()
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

    client = create_client(settings)
    collection = get_collection(client, settings)
    doc_count = collection.estimated_document_count()
    if doc_count == 0:
        print("Collection is empty — load the dataset first.")
        return 2

    print(f"Building agent (schema introspection over {doc_count:,} docs)...")
    ctx = AgentContext(
        llm=build_llm_client(settings),
        collection=collection,
        schema_card=build_schema_card(collection),
        settings=settings,
    )
    agent = ProcurementAgent(ctx)

    rows = []
    total_cost = 0.0
    for i, case in enumerate(CASES, 1):
        started = time.perf_counter()
        ans = agent.answer(case["q"])
        took = int((time.perf_counter() - started) * 1000)
        ok = case["check"](ans)
        total_cost += ans.cost.get("total_cost_usd", 0.0)
        rows.append((case, ok, ans))
        print(f"  [{'PASS' if ok else 'FAIL'}] {i:2d}/{len(CASES)} {took:5d}ms  {case['id']}")

    report = build_report(rows, settings, doc_count, total_cost)

    out_path = Path(args.out) if args.out else Path(
        f"evals/reports/live_report_{dt.datetime.now():%Y%m%d_%H%M%S}.md"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(report, encoding="utf-8")

    passed = sum(1 for _, ok, _ in rows if ok)
    print(f"\nScore: {passed}/{len(rows)} = {passed / len(rows):.0%}   cost: ${total_cost:.6f}")
    print(f"Report written to: {out_path.resolve()}")
    client.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
