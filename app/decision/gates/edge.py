"""Gate 2 — expected move must clear at least 2× trading friction.

Friction assumption is intentionally conservative: IBKR tiered on a liquid US
name runs ~0.05% commission + ~0.05-0.15% spread. Pad for slippage; revisit
per-market later.
"""
from __future__ import annotations

from app.schemas.decision import GateResult, TradeProposal

DEFAULT_FRICTION_PCT = 0.20  # commission + spread + slippage, one-way
FRICTION_MULTIPLIER = 2.0


def edge_gate(
    proposal: TradeProposal, friction_pct: float = DEFAULT_FRICTION_PCT
) -> GateResult:
    required = FRICTION_MULTIPLIER * friction_pct
    move = abs(proposal.expected_move_pct)
    passed = move >= required
    return GateResult(
        gate="edge",
        passed=passed,
        reason=(
            f"|expected_move_pct|={move:.2f}% "
            f"{'>=' if passed else '<'} {required:.2f}% (2×{friction_pct:.2f}%)"
        ),
    )
