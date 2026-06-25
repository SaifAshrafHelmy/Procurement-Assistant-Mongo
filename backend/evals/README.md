# Evaluation harness

Measures the agent's **real accuracy**: each case generates a MongoDB pipeline,
executes it, and the returned numbers are compared against an **independent
pandas computation** of the ground truth — a reproducible measure of how often the
agent's executed query reproduces the correct answer.

## How it works

```
synthetic/CSV data ──► MongoDB ──► agent.answer(question) ──► executed results
        │                                                          │
        └──────── pandas ground truth ──────── compare ───────────┘
```

- **Provider-agnostic**: pass `--provider` or rely on `LLM_PROVIDER`. The default
  `mock` provider runs at **zero cost**, so the benchmark is free to run in CI.
- **Deterministic data**: a seeded synthetic dataset (`synthetic.py`) gives exact,
  reproducible ground truth without needing the Kaggle download or an API key.
- **Real data mode**: `--csv ../data/purchases.csv` evaluates against the actual
  dataset using the same type-coercion as ingestion.

## Cost guard

Paid providers are gated so an accidental run can't surprise-bill you:

1. **Opt-in required** — any non-`mock` provider is refused unless you pass
   `--yes-spend` (or type `yes` at the interactive prompt). No input / cancel = abort.
2. **Estimate vs. cap** — a rough cost ceiling is shown; if it already exceeds
   `--max-spend-usd` (default **$0.10**), the run is refused before any API call.
3. **Hard mid-run cap** — actual spend is accumulated and the run aborts the moment
   it crosses the cap.

The `mock` provider is free and bypasses all of this.

## Run it

```bash
cd backend

# Zero-cost benchmark against a real MongoDB (needed for date operators like $year):
python -m evals.run_eval --mongo --provider mock

# In-memory only (mongomock) — note: skips operators mongomock can't run:
python -m evals.run_eval --provider mock

# Against the real dataset with a PAID provider (REQUIRES opt-in; spends money):
python -m evals.run_eval --mongo --csv ../data/purchases.csv --provider openai \
    --yes-spend --max-spend-usd 0.10

# Gate CI on a threshold:
python -m evals.run_eval --mongo --provider mock --min-accuracy 0.9
```

## Sample output (mock provider, real MongoDB)

```
Accuracy: 6/6 = 100%    est. total LLM cost: $0.000000
```

## Adding cases

Append an `EvalCase` to `CASES` in `cases.py` with a `check(answer, df)` that
computes the expected value from the dataframe and compares it to the agent's
executed `answer.results`. Keep ground truth computed independently (pandas), not
derived from the agent — that's what makes it a real test.
