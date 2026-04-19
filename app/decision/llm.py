"""Single Sonnet call to turn a context bundle into a structured TradeProposal.

Kept to one model, one pass. The Haiku pre-filter from the design doc is
deferred — candidate counts are small enough (~150) that Sonnet-only is fine
for now.
"""
from __future__ import annotations

import json
import logging
from typing import Any

from anthropic import Anthropic
from pydantic import ValidationError

from app.config import settings
from app.schemas.decision import TradeProposal

logger = logging.getLogger(__name__)

MODEL = "claude-sonnet-4-6"

SYSTEM_PROMPT = """You are an investment analyst. You are given a candidate \
ticker surfaced by independent screens (13F cluster adds, insider transactions, \
SEC 8-K filings), a recent price snapshot, recent quarterly earnings \
(actual vs estimate), and recent news headlines. Your job is to produce ONE \
structured trade proposal in JSON. No prose outside the JSON.

Rules:
- `action` is one of "buy", "sell", or "hold".
- `conviction` is an integer 0-10. Reserve 7+ for proposals you would stake real money on.
- `expected_move_pct` is the price move you expect over the time horizon, signed (negative for sells).
- Use the news headlines to disambiguate the signal. Insider "buys" during a secondary stock offering are not conviction signals. Management-change 8-Ks can be positive (strategic refresh) or negative (turmoil) — check the news for the reason.
- Use the earnings history for quality: consistent beats (positive `surprise_pct`) support buys; a recent big miss after beats suggests a regime change worth weighting in risks. An isolated miss on a single volatile quarter is less meaningful than a trend.
- Be honest about risks and weak evidence. "hold" with low conviction is the right answer when signals are conflicting or thin.
- Cite specific facts in `key_evidence` — the screen name, the filer, the item, the headline, the earnings quarter, the date.
- Prefer conservatism. This is not a single-shot bet; the same analyst will see many candidates.
"""

RESPONSE_SCHEMA = {
    "type": "object",
    "required": [
        "ticker",
        "action",
        "conviction",
        "expected_move_pct",
        "time_horizon_days",
        "thesis",
        "key_evidence",
        "risks",
    ],
    "properties": {
        "ticker": {"type": "string"},
        "action": {"type": "string", "enum": ["buy", "sell", "hold"]},
        "conviction": {"type": "integer", "minimum": 0, "maximum": 10},
        "expected_move_pct": {"type": "number"},
        "time_horizon_days": {"type": "integer", "minimum": 1},
        "thesis": {"type": "string"},
        "key_evidence": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["source", "fact"],
                "properties": {
                    "source": {"type": "string"},
                    "fact": {"type": "string"},
                    "date": {"type": "string"},
                },
            },
        },
        "risks": {"type": "array", "items": {"type": "string"}},
    },
}


def propose(context: dict[str, Any]) -> TradeProposal:
    """Call Sonnet and return a validated TradeProposal."""
    if not settings.anthropic_api_key:
        raise RuntimeError("ANTHROPIC_API_KEY not set")

    client = Anthropic(api_key=settings.anthropic_api_key)

    user_msg = (
        "Here is the candidate data:\n\n"
        + json.dumps(context, indent=2, default=str)
        + "\n\nReturn a single JSON object matching the required schema. "
        "Use the `emit_proposal` tool."
    )

    resp = client.messages.create(
        model=MODEL,
        max_tokens=1024,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_msg}],
        tools=[
            {
                "name": "emit_proposal",
                "description": "Emit the single trade proposal for this candidate.",
                "input_schema": RESPONSE_SCHEMA,
            }
        ],
        tool_choice={"type": "tool", "name": "emit_proposal"},
    )

    for block in resp.content:
        if block.type == "tool_use" and block.name == "emit_proposal":
            try:
                return TradeProposal.model_validate(block.input)
            except ValidationError as e:
                logger.error("LLM returned invalid proposal: %s", e)
                raise

    raise RuntimeError("LLM did not emit a tool_use block")
