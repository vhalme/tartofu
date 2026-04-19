# Discovery

## Goal

Surface new candidate tickers to add to the watchlist, from the full US+EU large-cap universe. Discovery is **separate from the decision loop** — candidates do not directly become trades. The user promotes candidates to the watchlist via the UI; only watchlist names are eligible for the decision loop.

## Universe

S&P 500 (US) + Stoxx 600 (EU) ≈ 1100 names. Large enough to surface interesting finds, small enough that data is cheap and clean. Wider universes (Russell 3000, small-caps) deferred until the pipeline is proven.

## Approach — multi-screen funnel

No single screen finds the best names. Run many cheap screens in parallel, merge their outputs, rank by multi-screen agreement — same philosophy as the decision gates: **multiple independent signals > one strong signal**.

```
Universe (~1100)
      ↓
┌─────────────────────────────────────────┐
│ Parallel screens (each cheap):           │
│  • 13F superinvestor cluster adds        │  ← phase A
│  • Insider Form 4 cluster buys           │  ← phase A
│  • Earnings surprise + momentum          │  ← phase B
│  • News attention spike                  │  ← phase B
│  • Similarity to watchlist (embeddings)  │  ← phase B
│  • LLM thematic hunt                     │  ← phase C
└─────────┬────────────────────────────────┘
          ↓
   candidates table
   (ticker, screen, score, evidence, seen_at)
          ↓
   Aggregator ranks by:
     - # distinct screens hit (multi-signal rare → valuable)
     - total normalized score
          ↓
   LLM thesis writer (top N, weekly)
     - writes thesis or kills candidate
          ↓
   Streamlit "Discoveries" view
     - user promotes → watchlist
     - user dismisses → screen cooldown
```

## Cadence

**Weekly** (Sunday evening). Discovery is slow-signal work — 13F lag is ~45 days, insider cluster buys need weeks of window, earnings surprises play out over months. Running daily would waste compute without finding genuinely new information. Event triggers (a fresh 13F filing, a big insider buy) can short-circuit and surface a candidate immediately.

## Screens

### 13F superinvestor cluster adds  *(phase A — build first)*

- **Input**: tracked list of ~30–50 "superinvestor" filers (Buffett, Burry, Ackman, Klarman, Marks, Tepper, Loeb, Point72, Third Point, Pershing Square, Baupost, …). Maintained in `config/superinvestors.yaml`.
- **Signal**: a ticker newly appears in, or is meaningfully increased in (>25%), **≥3** of the tracked portfolios in the most recent quarter.
- **Data**: SEC EDGAR 13F-HR filings (quarterly, 45-day lag).
- **Score**: number of distinct filers adding × size-weighting factor (a large position added counts more than a token toe-hold).
- **Why high signal**: these are public, legal, and dramatically underused by retail. Cluster adds historically outperform single-investor adds.

### Insider cluster buys  *(phase A — build first)*

- **Input**: full universe + tracked roster.
- **Signal**: **≥3** distinct insiders at the same company with **open-market buys** (not exercises, not gifts) in the last 90 days, totaling ≥$500k.
- **Data**: SEC EDGAR Form 4 filings (near-real-time — usually filed within 2 business days of transaction).
- **Score**: number of distinct insiders × total $ value × seniority weight (CEO/CFO > director).
- **Why high signal**: insider clusters have decades of academic evidence for outperformance. Non-US filings are thinner; this screen is US-biased.
- **Non-US equivalent**: EU requires Market Abuse Regulation (MAR) Article 19 disclosures — each national regulator publishes PDMR (persons discharging managerial responsibilities) notifications. Data is messier than EDGAR. Defer EU insider ingest to phase B.

### Earnings surprise + momentum  *(phase B)*

- **Signal**: last earnings beat consensus by ≥5% on revenue AND EPS, AND price is above 50-day MA AND within 10% of 52-week high.
- **Data**: Finnhub earnings + our price history.
- **Score**: magnitude of beat × price strength.

### News attention spike  *(phase B)*

- **Signal**: daily news mention count >3σ above the ticker's 90-day baseline, with **positive** average sentiment, for a ticker not currently in watchlist.
- **Data**: Finnhub/Marketaux news + sentiment (our own Haiku-scored if we don't trust theirs).
- **Score**: z-score of mention count × avg sentiment.
- **Pitfall**: scandals also spike mentions. Sentiment filter helps. Cool-down on the same ticker for 14 days after a hit.

### Similarity to watchlist  *(phase B)*

- **Signal**: ticker is a top-N nearest neighbor (by embedded company description + recent filings) to a watchlist name we currently have a positive thesis on.
- **Data**: pgvector over our existing embeddings.
- **Score**: cosine similarity × source-thesis conviction.
- **Why useful**: finds rotation/pair candidates. "You like Thales → consider Leonardo, Saab."

### LLM thematic hunt  *(phase C — deferred)*

- **Flow**: a human (or a scheduled prompt) writes a thematic brief ("NATO defense spending surge", "GLP-1 impact on consumer staples", "EU AI Act compliance deadline"). Claude returns a ranked list of tickers with exposure. Each is verified against the universe + fundamentals lookup (filter hallucinations).
- **Cost**: highest of all screens. Defer until other screens are stable and we can benchmark whether thematic discovery adds real value over cluster-based approaches.

## Aggregator

For each ticker with ≥1 recent screen hit (last 60 days):

- `screen_count` = number of distinct screens that have hit it
- `total_score` = sum of per-screen normalized scores (each screen normalized to 0-1 internally)
- `recency_decay` = exponential decay on evidence older than 30 days

Rank = `screen_count * total_score * recency_decay`. `screen_count` dominates intentionally — a ticker hit by 3 screens with modest scores outranks a ticker hit by 1 screen with a huge score.

## LLM thesis writer

For the top N (default 10) aggregated candidates, Claude Sonnet receives:

- Company description
- Recent news headlines (last 30d)
- The evidence from each screen that fired
- Analyst ratings if available

…and produces a short report with the same structured schema as the decision loop's proposals (`thesis`, `key_evidence`, `risks`, plus a `promote_to_watchlist: bool` recommendation). The user reviews and approves/rejects — nothing auto-promotes.

## Storage

Tables (details in [schema.md](schema.md) — to be written):

- `superinvestors` — tracked filer roster
- `thirteen_f_filings` — raw 13F filings
- `thirteen_f_positions` — holdings per filing, ticker, quarter
- `insider_transactions` — Form 4 rows
- `discovery_candidates` — outputs of each screen run
- `discovery_proposals` — LLM-written theses for top candidates
- `discovery_decisions` — user promote / dismiss / snooze actions

## UI

A "Discoveries" page in Streamlit, separate from the review queue:

- **Queue tab** — pending candidates, ranked. Each shows: ticker, screens that fired, short LLM thesis (if written), "Promote" / "Dismiss" / "Snooze 30d" buttons.
- **History tab** — past discoveries, which were promoted, which outperformed.
- **Screens tab** — raw output of each screen (for debugging).

## Phasing

- **Phase A** (near-term, cheap): 13F cluster adds + insider cluster buys from EDGAR. Storage tables, screen code, aggregator, a minimal Discoveries UI.
- **Phase B** (after news + price ingest exist): earnings/momentum, news-spike, similarity screens.
- **Phase C** (stable baseline): LLM thematic hunt.

Discovery phase A is the first concrete work on the Tartofu decision pipeline — it uses EDGAR, which we need for the main decision loop anyway, so both features progress in parallel.
