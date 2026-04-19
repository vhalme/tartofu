# Tartofu — architecture

## What it is

An LLM-in-the-loop trading decision system. Ingests many data sources (filings, news, social, superinvestor moves, macro), runs them through a RAG + Claude decision layer with a multi-gate threshold, queues proposed trades for human approval, and executes approved trades against Interactive Brokers.

Universe: US + EU large-caps (S&P 500 + Stoxx 600).
Cadence: daily EOD + event-triggered. Not day-trading.

## System diagram

```
┌─────────────────────────────────────────────────────────┐
│                      Data sources                       │
│  SEC EDGAR (13F, Form 4, 10-K/Q)                        │
│  Finnhub (news, earnings, ratings)                      │
│  Reddit / StockTwits (sentiment)                        │
│  FRED (macro)                                           │
│  Superinvestor trackers (Dataroma / WhaleWisdom)        │
│  Price history (yfinance / IBKR delayed)                │
└───────────────────────┬─────────────────────────────────┘
                        ↓
              ┌──────────────────────┐
              │   Ingest workers     │  APScheduler + event hooks
              │   (app/workers/)     │
              └──────────┬───────────┘
                         ↓
          ┌──────────────────────────────┐
          │  Postgres + pgvector         │  facts + embeddings
          │  DuckDB / Parquet            │  price history
          └──────┬─────────────┬─────────┘
                 ↓             ↓
       ┌──────────────┐   ┌────────────────────────────┐
       │  Discovery   │   │  Decision loop (watchlist) │
       │  (screens +  │   │  RAG → Claude → JSON       │
       │  LLM hunt)   │   │  → 4-gate threshold        │
       └──────┬───────┘   └─────────────┬──────────────┘
              ↓                         ↓
       candidates table          review queue
              │                         │
              └─────> Streamlit UI <────┘
                           ↓
                   [human approves]
                           ↓
                  IBKR (via ib_insync)
                           ↓
                    trade log + outcome tracking
```

## Key design principles

1. **LLM is not the only gate.** Risk controls, edge-vs-cost checks, and portfolio limits are deterministic and live outside the prompt. See [decision-gates.md](decision-gates.md).
2. **Multi-signal confirmation everywhere.** Both the decision loop and the discovery funnel rank by how many independent signals agree, not by a single LLM score.
3. **Hybrid over pure LLM.** LLMs extract structured signals from text; deterministic rules act on them. Pure "ask the LLM what to buy" has unproven alpha.
4. **Paper-first, approval gate always on** through the early phases. Approval gate can be loosened only after weeks of paper results.
5. **Cost discipline.** Haiku pre-filters, Sonnet decides on survivors, prompt caching on stable context. Budget target ~$20–50/month on ~20-ticker daily loops.
6. **One-command dev.** `make` brings up everything. New services extend the Makefile — no multi-step READMEs.

## Stack

- Python 3.12 + `uv`
- FastAPI (service layer, workers, webhooks)
- Streamlit (phase 1 UI — upgrade path to HTMX/React later)
- Postgres + pgvector (facts + embeddings in one DB)
- DuckDB / Parquet (price history columnar)
- `ib_insync` (Interactive Brokers)
- Anthropic SDK (Haiku pre-filter + Sonnet decisions)
- APScheduler (scheduled runs), FastAPI endpoints (event triggers)
- honcho + Procfile (dev process orchestration)

## Layout

```
app/
  main.py          FastAPI entrypoint
  config.py        settings (pydantic-settings)
  db.py            SQLAlchemy engine
  models/          SQLAlchemy ORM (Postgres tables)
  schemas/         Pydantic (API + LLM I/O contracts)
  ingest/          per-source fetchers (edgar, finnhub, reddit, ...)
  discovery/       screens + aggregator + llm_writer
  decision/        RAG, prompt, gate layer
  broker/          ib_insync wrapper
workers/           scheduled jobs
ui/                Streamlit pages
tests/
scripts/           one-off scripts, SQL init
docs/              design docs
```

## Subsystem docs

- [Discovery funnel](discovery.md) — how new candidate tickers are surfaced.
- [Decision gates](decision-gates.md) — the 4-layer threshold that protects against LLM narrative trades.
