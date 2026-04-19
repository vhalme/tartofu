"""LLM I/O contracts for the decision loop.

`TradeProposal` is what Claude must emit as structured JSON. The fields match
docs/decision-gates.md exactly — gates downstream (edge, confirmation, portfolio)
read from this shape.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class KeyEvidence(BaseModel):
    source: str
    fact: str
    date: str | None = None


class TradeProposal(BaseModel):
    ticker: str
    action: Literal["buy", "sell", "hold"]
    conviction: int = Field(ge=0, le=10)
    expected_move_pct: float
    time_horizon_days: int
    thesis: str
    key_evidence: list[KeyEvidence] = []
    risks: list[str] = []


class GateResult(BaseModel):
    gate: str
    passed: bool
    reason: str
