# Recommendation Pipeline

End-to-end data flow from raw filings to a human-reviewable trade proposal.

## High-level stages

```mermaid
flowchart LR
    A[Ingest<br/>external sources] --> B[Screens<br/>signal detection]
    B --> C[Candidate selection<br/>+ Haiku pre-filter]
    C --> D[Context build<br/>per candidate]
    D --> E[Sonnet proposal<br/>LLM synthesis]
    E --> F[4-gate threshold]
    F --> G[Persist proposal]
    G --> H[Streamlit UI<br/>human approve/reject]

    classDef llm fill:#fef3c7,stroke:#f59e0b,color:#000
    classDef human fill:#dbeafe,stroke:#3b82f6,color:#000
    class C,E llm
    class H human
```

Yellow = LLM call. Blue = human-in-the-loop.

## Full pipeline

```mermaid
flowchart TB
    %% ---------- INGEST ----------
    subgraph ING[" 1. INGEST — external data sources "]
        direction LR
        SEC13F[SEC EDGAR<br/>13F-HR filings]:::src
        SECFORM4[SEC EDGAR<br/>Form 4 insider]:::src
        SEC8K[SEC EDGAR<br/>8-K filings]:::src
        YF[yfinance<br/>daily OHLCV]:::src
        FH_NEWS[Finnhub<br/>company news]:::src
        FH_EARN[Finnhub<br/>earnings surprise]:::src

        SEC13F --> T_13F[(thirteen_f_positions)]
        SECFORM4 --> T_INS[(insider_transactions)]
        SEC8K --> T_SEC[(sec_events)]
        YF --> T_PX[(daily_prices)]
        FH_NEWS --> T_NEWS[(news_items)]
        FH_EARN --> T_EARN[(earnings_surprises)]
    end

    %% ---------- SCREENS ----------
    subgraph SCR[" 2. SCREENS — independent signal detectors "]
        direction LR
        S1[13f_cluster_add<br/><i>≥2 superinvestors adding</i>]:::screen
        S2[insider_cluster_buy<br/><i>≥2 insiders buying</i>]:::screen
        S3[insider_big_bet<br/><i>$ value vs history</i>]:::screen
        S4[sec_event_signal<br/><i>material 8-K items</i>]:::screen
        S5[news_spike<br/><i>recent/baseline ≥3×</i>]:::screen
        S6[cross_signal<br/><i>ticker in ≥2 screens/90d</i>]:::meta

        S1 & S2 & S3 & S4 & S5 --> S6
        S1 & S2 & S3 & S4 & S5 & S6 --> T_CAND[(discovery_candidates)]
    end

    T_13F --> S1
    T_INS --> S2
    T_INS --> S3
    T_SEC --> S4
    T_NEWS --> S5

    %% ---------- SELECT ----------
    subgraph SEL[" 3. CANDIDATE SELECTION "]
        direction TB
        RANK[SQL rank:<br/>has_cross DESC,<br/>n_screens DESC,<br/>top_score DESC]
        POOL>Top 3× limit pool]
        HAIKU[[Haiku pre-filter<br/>claude-haiku-4-5]]:::llm
        PICKED>Top K tickers + reasons]

        RANK --> POOL --> HAIKU --> PICKED
    end
    T_CAND --> RANK

    %% ---------- CONTEXT ----------
    subgraph CTX[" 4. CONTEXT BUNDLE — per candidate "]
        direction LR
        B1[screens<br/>+ evidence JSON]
        B2[price<br/>close, %1d/5d/30d<br/>vs MA50/MA200]
        B3[recent_earnings<br/>last 4 quarters<br/>surprise_pct]
        B4[recent_news<br/>last 14d, 15 headlines]

        B1 & B2 & B3 & B4 --> BUNDLE>Context JSON<br/>~3-8 KB]
    end
    PICKED --> CTX
    T_CAND --> B1
    T_PX --> B2
    T_EARN --> B3
    T_NEWS --> B4

    %% ---------- LLM ----------
    subgraph LLM[" 5. LLM SYNTHESIS "]
        SONNET[[Sonnet<br/>claude-sonnet-4-6<br/>forced tool call<br/>emit_proposal]]:::llm
        PROP>TradeProposal<br/>ticker, action, conviction 0-10<br/>expected_move_pct, horizon_days<br/>thesis, key_evidence, risks]
        SONNET --> PROP
    end
    BUNDLE --> SONNET

    %% ---------- GATES ----------
    subgraph GATE[" 6. 4-GATE THRESHOLD "]
        direction LR
        G1[conviction<br/>≥7, hold always fails]:::gate
        G2[edge<br/>expected_move ≥ 2× friction]:::gate
        G3[confirmation<br/>buy-aligned screens present]:::gate
        G4[portfolio<br/>IBKR: position %,<br/>trades/week limit]:::gate
    end
    PROP --> G1 --> G2 --> G3 --> G4
    IBKR[IBKR TWS<br/>paper account]:::src -.optional.-> G4

    %% ---------- PERSIST + UI ----------
    G4 --> WRITE[(trade_proposals<br/>+ all_gates_passed)]
    WRITE --> UI[Streamlit<br/>Proposals page]:::ui
    UI --> DECIDE{Human:<br/>approve / reject}:::human
    DECIDE --> WRITE

    %% ---------- STYLES ----------
    classDef src fill:#e0f2fe,stroke:#0284c7,color:#000
    classDef screen fill:#f0fdf4,stroke:#16a34a,color:#000
    classDef meta fill:#dcfce7,stroke:#15803d,color:#000,font-weight:bold
    classDef llm fill:#fef3c7,stroke:#f59e0b,color:#000
    classDef gate fill:#fee2e2,stroke:#dc2626,color:#000
    classDef ui fill:#dbeafe,stroke:#3b82f6,color:#000
    classDef human fill:#bfdbfe,stroke:#1d4ed8,color:#000
```

## Stage notes

### 1. Ingest
Each source runs independently on its own cadence (Makefile targets:
`ingest-13f`, `ingest-form4`, `ingest-8k`, `ingest-prices`, `ingest-news`,
`ingest-earnings`). All writes are idempotent (`ON CONFLICT DO NOTHING`).

### 2. Screens
Screens read from one or more ingest tables and produce rows in
`discovery_candidates` tagged with the screen name, a 0–1 normalized score, and
an `evidence` JSONB blob. Screens are deliberately naïve — they're *signal
detectors*, not buy signals. `cross_signal` is a meta-screen that fires when a
ticker appears in ≥2 other screens within 90 days.

### 3. Candidate selection
Runner ranks candidates by confirmation strength (cross-signal first, then
distinct screen count, then top raw score). When the pool exceeds the limit,
Haiku ranks a 3× wider pool using compact per-ticker summaries (screens,
30d move, news count, latest earnings) and picks the top K worth Sonnet's
attention. Fails open if the API is unreachable.

### 4. Context bundle
Per-candidate JSON assembled from the canonical tables. Bounded by design:
last 90d of screen hits, a 220-day price window, 4 quarters of earnings, 15
recent headlines. Kept small so the prompt stays cheap.

### 5. LLM synthesis
Single Sonnet call with forced tool use (`emit_proposal`). The tool schema is
the `TradeProposal` Pydantic model, which guarantees structured output —
validation errors raise. System prompt instructs the model to use news to
disambiguate (e.g. insider "buys" during a secondary offering are dilutive,
not bullish) and weight earnings trends over single misses.

### 6. Gates
All four gates evaluate — none short-circuit — so the audit trail is complete
even for rejected proposals. Only `all_gates_passed=true` proposals surface
approve/reject buttons in the UI.

| Gate | Fails when |
|---|---|
| conviction | conviction < 7, or action = hold |
| edge | \|expected_move_pct\| < 2 × friction (0.20% default) |
| confirmation | no buy-aligned screen present (13f_cluster_add, insider_cluster_buy, insider_big_bet, cross_signal); sell always fails (no sell-side screens yet) |
| portfolio | position already ≥ max_position_pct; or trades_this_week ≥ max_new_trades_per_week; soft-passes when IBKR is unreachable |

### 7. Persist + UI
`trade_proposals` stores the proposal JSON, gate results, full context, and
`all_gates_passed`. `ui/pages/2_Proposals.py` renders the queue with filters
and per-proposal approve/reject buttons.
