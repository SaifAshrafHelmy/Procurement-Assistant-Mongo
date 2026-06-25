# AI Procurement Assistant

A conversational assistant for the **State of California large‑purchase dataset**
(~346,000 purchase‑order line items, 2012–2015). You ask a question in plain English;
it converts that into a **MongoDB aggregation query**, runs it against the real data,
and answers in natural language — with a chart and the exact query it used.

> Example: *"Which quarter had the highest spending?"* → it writes and runs the query,
> then replies *"Q2 2015, ~$28.8 billion"* and shows you the pipeline behind it.

---

## What it can do

- **Answer analytical questions** about spending, suppliers, departments, items,
  acquisition types, and time periods (year / quarter / month / fiscal year).
- **Hold a conversation** — follow‑ups like *"what about 2013?"* or *"show the top 10"*
  use the previous turns.
- **Handle multi‑part questions** — e.g. *"which quarter was highest **and** its top 3
  suppliers"* (it breaks this into steps and answers both).
- **Show its work** — every answer has a "Show query & data" panel with the generated
  MongoDB pipeline, the rows it returned, latency, and cost.
- **Stay honest** — it answers only from the executed query (never invents numbers) and
  declines questions the data can't support (e.g. "supplier performance ratings").

---

## Quick start (about 5 minutes)

**Prerequisites:** Docker, Python 3.11+, Node 18+.

> You can run the whole app with **no API key** — it defaults to a free, offline
> "mock" engine. For real LLM‑quality answers, add an OpenAI key (Step 5).

```bash
# 1) Start the database
docker compose up -d mongo

# 2) Backend (from the backend/ folder)
cd backend
python -m venv .venv
source .venv/Scripts/activate        # Windows (Git Bash). macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt  # app + test dependencies

# 3) Load data
#    a) Quick demo with built-in synthetic data (no download needed):
python -m app.ingestion.seed_demo
#    b) OR the real dataset — put the CSV in ../data/ and run:
# python -m app.ingestion.load_csv "../data/PURCHASE ORDER DATA EXTRACT 2012-2015_0.csv" --drop

# 4) Run the backend API  (http://localhost:8000, docs at /docs)
uvicorn app.main:app --reload

# 5) (Optional) Real LLM answers: copy the env file and add your key
#    cp ../.env.example ../.env   then set  LLM_PROVIDER=openai  and  OPENAI_API_KEY=sk-...

# 6) Frontend (in a second terminal, from the frontend/ folder)
cd frontend
npm install
npm run dev                          # http://localhost:5173
```

Open **http://localhost:5173** and start asking questions.

---

## Try these

Start simple, then push it:

```
What is the total spending across all purchase orders?
Which department had the highest total spending?
What are the most frequently ordered line items?
Which quarter had the highest spending, and who were the top 3 suppliers in that quarter?
How much did the Department of Public Health spend, and break that down by year.
```

---

## How it works

```
You ──▶ React UI ──HTTP──▶ FastAPI ──▶ Agent (LangGraph)
                                          │
   Router → Decompose → Planner → Validator → Executor → Synthesizer
   (intent)  (split      (writes    (safety    (runs on    (writes the
             multi‑part) the query) checks)    MongoDB)    answer)
                                          │
                                       MongoDB
```

This is **text‑to‑query**: the language model's job is to *translate* the question into
a database query — not to know the answer. The query is then:

1. **Validated** by plain code (read‑only only; rejects unsafe/malformed queries),
2. **Executed** against MongoDB,
3. and the answer is **written only from the rows it returned**.

If a query fails, the agent feeds the error back and retries (bounded). Multi‑part
questions are split into sub‑questions and answered together.

---

## Accuracy & tests

Accuracy is measured against **ground truth computed directly from MongoDB** (not via
the agent). The benchmark covers 35 questions — simple aggregates, date filters,
name matching, and hard multi‑step ones (median, year‑over‑year growth, percentages,
distinct counts). Results are in **[`backend/evals/ACCURACY_REPORT.md`](backend/evals/ACCURACY_REPORT.md)**.

```bash
cd backend
pytest                                 # 56 fast tests (no API key needed)
python -m evals.run_eval --mongo --provider mock   # free accuracy check on a sample
```

The generated MongoDB query is also shown in the UI for every answer, so results are
fully auditable.

---

## Project structure

```
backend/            FastAPI app + the agent
  app/agent/        the LangGraph agent: router, decompose, planner, validator, executor, synthesizer
  app/llm/          swappable LLM layer (OpenAI, Anthropic, Gemini, or a free mock)
  app/db/           MongoDB connection + automatic schema discovery
  app/ingestion/    CSV → MongoDB loader (typed dates/prices) + demo seeder
  evals/            accuracy benchmark with database-computed ground truth
  tests/            unit + end-to-end tests
frontend/           React + Vite chat UI (charts, query panel, follow-ups)
docker-compose.yml  one-command MongoDB
```

---

## Tech stack

| Layer | Choice |
|---|---|
| Backend | **Python / FastAPI** |
| Agent | **LangGraph** (state-machine agent) |
| Database | **MongoDB** (aggregation pipeline) |
| LLM | **OpenAI gpt‑4o‑mini** by default (swappable; free mock for no-key runs) |
| Frontend | **React + Vite + TypeScript** |

---

## Notes

- **No data is committed** to the repo (the dataset files are large and git‑ignored);
  use Step 3a for an instant demo, or 3b with the real CSV.
- The app boots even if MongoDB isn't reachable (it reports a degraded status), and no
  API key is required to run it on the default mock engine.
- Configuration lives in `.env` (see `.env.example`): database URL, LLM provider/model,
  and limits. The LLM layer is swappable without code changes.
