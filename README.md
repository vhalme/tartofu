# Tartofu

LLM-in-the-loop trading decision app. Sniffs out theses across many data sources (filings, news, social, superinvestor moves, macro), runs them through a RAG + Claude decision layer with a multi-gate threshold, and queues proposed trades for human approval before sending to Interactive Brokers.

Named after Tofu (a Shiba Inu) and *tartufo* (Italian for truffle).

## Stack

- Python 3.12, uv
- FastAPI (service layer, workers, webhooks)
- Streamlit (phase 1 UI)
- Postgres + pgvector (facts + embeddings)
- DuckDB / Parquet (price history)
- `ib_insync` (Interactive Brokers)
- Anthropic SDK (Claude Haiku pre-filter + Sonnet decision)

## Getting started

One command:

```bash
make
```

This creates `.env` from the template if missing, starts Postgres (with `pgvector` enabled), syncs the Python venv, and launches API + UI with prefixed output. Ctrl+C stops both processes; Postgres keeps running.

- API: http://localhost:8000 (`/health`, `/health/db`)
- UI: http://localhost:8501

Other targets:

```bash
make down     # stop Postgres
make logs     # tail Postgres logs
make clean    # stop and wipe Postgres data
make reset    # clean + delete .venv
```

Prerequisites: `uv`, `docker`, `make` (pre-installed on macOS).

## Layout

```
app/       FastAPI service
workers/   scheduled & event-triggered jobs
ui/        Streamlit pages
tests/     pytest
docs/      design docs
```

## Docs

- [Architecture](docs/architecture.md) — system overview
- [Decision gates](docs/decision-gates.md) — 4-layer threshold on trade proposals
- [Discovery](docs/discovery.md) — multi-screen funnel for finding new candidates
