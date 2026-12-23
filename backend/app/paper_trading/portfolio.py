from datetime import datetime, timezone
from typing import Dict, List, Optional
from pydantic import BaseModel, Field


class VirtualPosition(BaseModel):
    symbol: str
    side: str                         # LONG, SHORT
    quantity: float
    entry_price: float
    current_price: float
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    realized_pnl: float = 0.0
    unrealized_pnl: float = 0.0
    opened_at: datetime


class VirtualPortfolio:
    """Tracks simulated cash balance, positions, margin, and mark-to-market equity."""

    def __init__(self, initial_balance: float = 100000.0):
        self.initial_balance = initial_balance
        self.cash_balance = initial_balance
        self.positions: Dict[str, VirtualPosition] = {}
        self.realized_pnl = 0.0

    @property
    def total_unrealized_pnl(self) -> float:
        return sum(pos.unrealized_pnl for pos in self.positions.values())

    @property
    def equity(self) -> float:
        return self.cash_balance + self.total_unrealized_pnl

    @property
    def total_exposure_usd(self) -> float:
        return sum(pos.quantity * pos.current_price for pos in self.positions.values())

    def update_market_price(self, symbol: str, price: float) -> None:
        """Mark-to-market position repricing."""
        pos = self.positions.get(symbol)
        if pos:
            pos.current_price = price
            if pos.side == "LONG":
                pos.unrealized_pnl = (price - pos.entry_price) * pos.quantity
            else:
                pos.unrealized_pnl = (pos.entry_price - price) * pos.quantity
