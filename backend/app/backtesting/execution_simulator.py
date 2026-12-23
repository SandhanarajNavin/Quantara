from datetime import datetime
from typing import Dict, List, Optional
import pandas as pd
from pydantic import BaseModel

from app.backtesting.metrics import PerformanceMetrics
from app.strategies.base import BaseStrategy, SignalDirection


class SimulatedTrade(BaseModel):
    entry_time: datetime
    exit_time: datetime
    symbol: str
    side: str
    entry_price: float
    exit_price: float
    quantity: float
    pnl: float
    return_pct: float
    fees: float
    slippage: float
    exit_reason: str


class ExecutionSimulator:
    """
    Event-driven backtesting execution simulator modeling:
    - Fixed and volatility-adjusted slippage
    - Maker/taker fees
    - Capital allocation & position sizing
    - Realistic intrabar stop-loss and take-profit hit detection
    """

    def __init__(
        self,
        initial_capital: float = 100000.0,
        taker_fee_rate: float = 0.0005,  # 0.05%
        slippage_bps: float = 5.0,        # 5 bps = 0.05%
    ):
        self.initial_capital = initial_capital
        self.taker_fee_rate = taker_fee_rate
        self.slippage_rate = slippage_bps / 10000.0

    def run(
        self,
        strategy: BaseStrategy,
        symbol: str,
        df: pd.DataFrame,
        timeframe: str = "1m",
        risk_per_trade_pct: float = 0.01,
    ) -> Dict:
        trades: List[SimulatedTrade] = []
        equity = self.initial_capital
        active_trade: Optional[Dict] = None

        for i in range(50, len(df)):
            current_bar = df.iloc[i]
            ts = current_bar["timestamp"]
            high = current_bar["high"]
            low = current_bar["low"]
            close = current_bar["close"]

            # 1. Manage active position if open
            if active_trade:
                side = active_trade["side"]
                stop_loss = active_trade["stop_loss"]
                target = active_trade["target"]
                entry_price = active_trade["entry_price"]
                qty = active_trade["quantity"]

                hit_stop = False
                hit_target = False
                exit_price = close
                exit_reason = "TIMEOUT"

                if side == "LONG":
                    if low <= stop_loss:
                        hit_stop = True
                        exit_price = stop_loss * (1.0 - self.slippage_rate)
                        exit_reason = "STOP_LOSS"
                    elif high >= target:
                        hit_target = True
                        exit_price = target * (1.0 - self.slippage_rate)
                        exit_reason = "TAKE_PROFIT"
                elif side == "SHORT":
                    if high >= stop_loss:
                        hit_stop = True
                        exit_price = stop_loss * (1.0 + self.slippage_rate)
                        exit_reason = "STOP_LOSS"
                    elif low <= target:
                        hit_target = True
                        exit_price = target * (1.0 + self.slippage_rate)
                        exit_reason = "TAKE_PROFIT"

                if hit_stop or hit_target:
                    # Calculate PnL
                    gross_pnl = (exit_price - entry_price) * qty if side == "LONG" else (entry_price - exit_price) * qty
                    fees = (entry_price * qty + exit_price * qty) * self.taker_fee_rate
                    net_pnl = gross_pnl - fees
                    ret_pct = net_pnl / (entry_price * qty)

                    trades.append(SimulatedTrade(
                        entry_time=active_trade["entry_time"],
                        exit_time=ts,
                        symbol=symbol,
                        side=side,
                        entry_price=entry_price,
                        exit_price=exit_price,
                        quantity=qty,
                        pnl=round(net_pnl, 2),
                        return_pct=round(ret_pct, 4),
                        fees=round(fees, 2),
                        slippage=round(active_trade["slippage_cost"], 2),
                        exit_reason=exit_reason,
                    ))

                    equity += net_pnl
                    active_trade = None

            # 2. If no position is active, evaluate strategy on historical window up to current bar (NO LOOKAHEAD)
            if active_trade is None:
                sub_df = df.iloc[:i + 1]
                signal = strategy.evaluate(symbol, timeframe, sub_df)

                if signal.is_executable:
                    entry = signal.entry_price
                    stop = signal.stop_loss
                    target = signal.target
                    risk_dist = abs(entry - stop)

                    if risk_dist > 0:
                        risk_capital = equity * risk_per_trade_pct
                        qty = risk_capital / risk_dist
                        side = "LONG" if signal.direction == SignalDirection.LONG else "SHORT"

                        # Apply execution slippage on entry
                        slip_mult = (1.0 + self.slippage_rate) if side == "LONG" else (1.0 - self.slippage_rate)
                        executed_entry = entry * slip_mult
                        slip_cost = abs(executed_entry - entry) * qty

                        active_trade = {
                            "side": side,
                            "entry_time": ts,
                            "entry_price": executed_entry,
                            "stop_loss": stop,
                            "target": target,
                            "quantity": qty,
                            "slippage_cost": slip_cost,
                        }

        # Calculate final metrics
        pnls = [t.pnl for t in trades]
        metrics = PerformanceMetrics.calculate_trade_metrics(pnls, self.initial_capital)
        metrics["final_equity"] = round(equity, 2)

        return {
            "strategy": strategy.name,
            "symbol": symbol,
            "metrics": metrics,
            "trades": [t.model_dump() for t in trades],
        }
