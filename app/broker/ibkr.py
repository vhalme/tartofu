"""Thin ib_insync wrapper. Returns None when TWS is unreachable so the rest
of the system stays usable without a running broker.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from ib_insync import IB, util

from app.config import settings

logger = logging.getLogger(__name__)

# ib_insync logs ERROR on every connection failure; our gate handles that
# gracefully, so quiet the library to WARNING+ to avoid duplicate noise.
logging.getLogger("ib_insync").setLevel(logging.WARNING)
logging.getLogger("ib_insync.client").setLevel(logging.CRITICAL)
logging.getLogger("ib_insync.wrapper").setLevel(logging.WARNING)


@dataclass
class Position:
    ticker: str
    quantity: float
    market_value: float
    avg_cost: float


@dataclass
class AccountSnapshot:
    net_liquidation: float
    cash: float
    positions: list[Position]

    def position_value(self, ticker: str) -> float:
        for p in self.positions:
            if p.ticker == ticker:
                return p.market_value
        return 0.0


def get_account_snapshot(timeout: float = 3.0) -> AccountSnapshot | None:
    """Connect, read positions + net liq, disconnect. None if TWS unreachable."""
    util.patchAsyncio()
    ib = IB()
    try:
        ib.connect(
            settings.ibkr_host,
            settings.ibkr_port,
            clientId=settings.ibkr_client_id,
            timeout=timeout,
            readonly=True,
        )
    except Exception as e:
        logger.info("IBKR unreachable at %s:%d — %s", settings.ibkr_host, settings.ibkr_port, e)
        return None

    try:
        summary = {row.tag: row.value for row in ib.accountSummary()}
        net_liq = float(summary.get("NetLiquidation") or 0.0)
        cash = float(summary.get("TotalCashValue") or 0.0)
        positions = [
            Position(
                ticker=p.contract.symbol,
                quantity=float(p.position),
                market_value=float(p.marketValue),
                avg_cost=float(p.avgCost),
            )
            for p in ib.positions()
        ]
        return AccountSnapshot(
            net_liquidation=net_liq, cash=cash, positions=positions
        )
    finally:
        ib.disconnect()
