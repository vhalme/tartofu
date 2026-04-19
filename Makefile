.DEFAULT_GOAL := up
.PHONY: up down logs clean reset env deps db wait migrate revision seed ingest-13f ingest-form4 ingest-8k ingest-prices ingest-news ingest-earnings screens decisions

env:
	@test -f .env || (cp .env.example .env && echo "Created .env from template — edit it to add API keys")

deps:
	uv sync

db:
	docker compose up -d

wait:
	@echo "Waiting for Postgres..."
	@until docker compose exec -T postgres pg_isready -U tartofu >/dev/null 2>&1; do sleep 1; done
	@echo "Postgres ready."

migrate:
	uv run alembic upgrade head

revision:
	@test -n "$(MSG)" || (echo "Usage: make revision MSG=\"describe the change\""; exit 1)
	uv run alembic revision --autogenerate -m "$(MSG)"

seed:
	uv run python -m scripts.seed_superinvestors

ingest-13f:
	uv run python -m scripts.ingest_13f $(CIK)

ingest-form4:
	uv run python -m scripts.ingest_form4 $(if $(DAYS),--days $(DAYS),)

ingest-8k:
	uv run python -m scripts.ingest_8k $(if $(DAYS),--days $(DAYS),)

ingest-prices:
	uv run python -m scripts.ingest_prices $(if $(DAYS),--days $(DAYS),) $(if $(TICKERS),--tickers $(TICKERS),)

ingest-news:
	uv run python -m scripts.ingest_news $(if $(DAYS),--days $(DAYS),) $(if $(TICKERS),--tickers $(TICKERS),)

ingest-earnings:
	uv run python -m scripts.ingest_earnings $(if $(TICKERS),--tickers $(TICKERS),)

screens:
	uv run python -m scripts.run_screens

decisions:
	uv run python -m scripts.run_decisions $(if $(TOP),--top $(TOP),) $(if $(TICKERS),--tickers $(TICKERS),)

up: env db wait deps migrate
	@echo "Starting API (http://localhost:8000) and UI (http://localhost:8501)..."
	uv run honcho start

down:
	docker compose stop

logs:
	docker compose logs -f

clean:
	docker compose down -v

reset: clean
	rm -rf .venv
