# Decision gates

The decision loop produces trade proposals. No proposal reaches the review queue until it clears **four independent gates**, stacked in order of cost (cheapest first so we fail fast).

The design goal: **the LLM should not be the single point of failure.** LLMs will rationalize any trade given enough context. Gates 2–4 are deterministic and LLM-independent — intentional guardrails.

## Gate 1 — LLM conviction (cheap, narrative)

Claude emits structured JSON:

```json
{
  "ticker": "HO.PA",
  "action": "buy" | "sell" | "hold",
  "conviction": 0-10,
  "expected_move_pct": number,
  "time_horizon_days": number,
  "thesis": "<1-3 sentences>",
  "key_evidence": [
    {"source": "...", "fact": "...", "date": "..."}
  ],
  "risks": ["..."]
}
```

Threshold: `conviction >= 7`. Anything lower is dropped before further checks.

## Gate 2 — Edge vs cost (cheap, deterministic)

Trade only if expected move pays for trading friction:

```
expected_move_pct >= 2 * (commission_pct + spread_pct + fx_drag_pct)
```

For IBKR tiered commissions on liquid names, friction is typically 0.1–0.3%. FX drag applies when the position currency differs from the portfolio base currency. Gate kills marginal trades that don't meaningfully clear costs.

## Gate 3 — Independent confirmation (medium, deterministic)

At least one non-LLM signal must agree with the LLM's direction:

- **Buy signals** — insider cluster buy in last 90d, 13F cluster add in last quarter, positive price structure (above key MAs, not extended), positive earnings surprise within 60d.
- **Sell signals** — insider cluster sell, 13F cluster trim, breakdown of key MAs, negative guidance revision.

Prevents pure-narrative trades where the LLM has woven a story unsupported by any measurable fact.

## Gate 4 — Portfolio-level limits (cheap, deterministic)

- **Max position size** as % of portfolio (default 5%)
- **Max sector concentration** (default 25%)
- **Max new trades per week** (default 3)
- **Min holding period** (default 5 trading days — prevents churn from the LLM changing its mind)
- **Max portfolio currency exposure** (e.g., USD ≤ 60% of NAV when EUR is base)

These are enforced against current positions + pending approvals, not just against the new proposal.

## Flow

```
LLM proposal
    ↓
  Gate 1 — conviction ≥ 7         → fail: drop
    ↓
  Gate 2 — edge > 2× friction     → fail: drop
    ↓
  Gate 3 — 1+ non-LLM signal agrees → fail: log as "narrative-only", drop
    ↓
  Gate 4 — fits portfolio limits   → fail: log + surface for review with "blocked: <reason>"
    ↓
  Review queue (human approves)
    ↓
  IBKR execution
```

## Where each gate lives in code

- Gate 1: in the LLM response parsing (`app/decision/parse.py`)
- Gate 2: `app/decision/gates/edge.py`
- Gate 3: `app/decision/gates/confirmation.py` — reads from the same screens the discovery funnel uses
- Gate 4: `app/decision/gates/portfolio.py` — reads from IBKR positions + pending proposals

Gates should be pure functions taking `(proposal, context) -> GateResult(passed, reason)`, easy to test and replay.
