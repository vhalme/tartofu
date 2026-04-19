"""Gate 1 — LLM conviction threshold. Dropped proposals never reach Gate 2."""
from __future__ import annotations

from app.schemas.decision import GateResult, TradeProposal

MIN_CONVICTION = 7


def conviction_gate(proposal: TradeProposal) -> GateResult:
    if proposal.action == "hold":
        return GateResult(
            gate="conviction",
            passed=False,
            reason="hold proposals are never actioned",
        )
    passed = proposal.conviction >= MIN_CONVICTION
    return GateResult(
        gate="conviction",
        passed=passed,
        reason=f"conviction {proposal.conviction} {'>=' if passed else '<'} {MIN_CONVICTION}",
    )
