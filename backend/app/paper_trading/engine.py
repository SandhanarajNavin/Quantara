import logging
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional

from app.paper_trading.portfolio import VirtualPortfolio, VirtualPosition
from app.paper_trading.execution import OrderSide, OrderStatus, OrderType, VirtualOrder, VirtualTrade
from app.risk.engine import RiskEngine, RiskValidationResult
from app.signals.schemas import TradeProposal
from app.strategies.base import SignalDirection

logger = logging.getLogger(__name__)


class PaperTradingEngine:
    """
    Paper Trading Simulator:
    Operates on live or historical public market data.
    Simulates orders, realistic slippage, maker/taker fees, and maintains an auditable trade journal.
    """

    def __init__(
        self,
        initial_balance: float = 100000.0,
        taker_fee_rate: float = 0.0005,  # 0.05%
        slippage_bps: float = 5.0,        # 5 bps
        risk_engine: Optional[RiskEngine] = None
    ):
        self.portfolio = VirtualPortfolio(initial_balance)
        self.taker_fee_rate = taker_fee_rate
        self.slippage_rate = slippage_bps / 10000.0
        self.risk_engine = risk_engine or RiskEngine()
        self.orders: Dict[str, VirtualOrder] = {}
        self.trades: List[VirtualTrade] = []

    def execute_proposal(
        self,
        proposal: TradeProposal,
        current_market_price: float
    ) -> Optional[VirtualOrder]:
        """
        Validates trade proposal through RiskEngine and simulates market order execution.
        """
        # 1. Deterministic Risk Validation
        validation: RiskValidationResult = self.risk_engine.validate_proposal(
            proposal=proposal,
            account_equity=self.portfolio.equity,
            open_positions_count=len(self.portfolio.positions),
            total_open_exposure_usd=self.portfolio.total_exposure_usd,
            current_market_time=proposal.signal_timestamp
        )

        if not validation.is_approved:
            logger.warning(f"[PaperTradingEngine] Proposal rejected by RiskEngine: {validation.rejection_reason}")
            return None

        # 2. Simulate Execution with Slippage & Fees
        order_side = OrderSide.BUY if proposal.direction == SignalDirection.LONG else OrderSide.SELL
        slip_mult = (1.0 + self.slippage_rate) if order_side == OrderSide.BUY else (1.0 - self.slippage_rate)
        exec_price = round(current_market_price * slip_mult, 2)
        qty = validation.calculated_quantity
        fee = round(exec_price * qty * self.taker_fee_rate, 2)
        slippage_cost = round(abs(exec_price - current_market_price) * qty, 2)

        order_id = str(uuid.uuid4())[:8]
        order = VirtualOrder(
            order_id=order_id,
            symbol=proposal.symbol,
            side=order_side,
            order_type=OrderType.MARKET,
            quantity=qty,
            price=current_market_price,
            filled_quantity=qty,
            avg_fill_price=exec_price,
            status=OrderStatus.FILLED,
            fee=fee,
            slippage=slippage_cost,
            created_at=datetime.now(timezone.utc),
            filled_at=datetime.now(timezone.utc),
        )
        self.orders[order_id] = order

        trade = VirtualTrade(
            trade_id=str(uuid.uuid4())[:8],
            order_id=order_id,
            symbol=proposal.symbol,
            side=order_side,
            price=exec_price,
            quantity=qty,
            fee=fee,
            slippage=slippage_cost,
            executed_at=datetime.now(timezone.utc),
        )
        self.trades.append(trade)

        # 3. Update Portfolio
        pos_side = "LONG" if order_side == OrderSide.BUY else "SHORT"
        self.portfolio.positions[proposal.symbol] = VirtualPosition(
            symbol=proposal.symbol,
            side=pos_side,
            quantity=qty,
            entry_price=exec_price,
            current_price=exec_price,
            stop_loss=proposal.stop_loss,
            take_profit=proposal.target,
            realized_pnl=0.0,
            unrealized_pnl=0.0,
            opened_at=datetime.now(timezone.utc),
        )
        self.portfolio.cash_balance -= fee

        logger.info(
            f"[PaperTradingEngine] Filled {order_side.value} {qty} {proposal.symbol} @ {exec_price} (Fee: ${fee}, Slippage: ${slippage_cost})"
        )
        return order

    def check_open_positions(self, current_prices: Dict[str, float]) -> List[VirtualTrade]:
        """
        Evaluates active positions against stop-loss and take-profit limits on every candle/tick.
        """
        closed_trades: List[VirtualTrade] = []
        for symbol, price in current_prices.items():
            self.portfolio.update_market_price(symbol, price)
            pos = self.portfolio.positions.get(symbol)
            if not pos:
                continue

            hit_stop = False
            hit_target = False

            if pos.side == "LONG":
                if pos.stop_loss and price <= pos.stop_loss:
                    hit_stop = True
                elif pos.take_profit and price >= pos.take_profit:
                    hit_target = True
            elif pos.side == "SHORT":
                if pos.stop_loss and price >= pos.stop_loss:
                    hit_stop = True
                elif pos.take_profit and price <= pos.take_profit:
                    hit_target = True

            if hit_stop or hit_target:
                exit_side = OrderSide.SELL if pos.side == "LONG" else OrderSide.BUY
                slip_mult = (1.0 - self.slippage_rate) if exit_side == OrderSide.SELL else (1.0 + self.slippage_rate)
                exit_price = round(price * slip_mult, 2)
                fee = round(exit_price * pos.quantity * self.taker_fee_rate, 2)
                pnl = (exit_price - pos.entry_price) * pos.quantity if pos.side == "LONG" else (pos.entry_price - exit_price) * pos.quantity
                net_pnl = round(pnl - fee, 2)

                self.portfolio.cash_balance += net_pnl
                self.portfolio.realized_pnl += net_pnl
                self.risk_engine.record_trade_result(net_pnl)

                order_id = str(uuid.uuid4())[:8]
                trade = VirtualTrade(
                    trade_id=str(uuid.uuid4())[:8],
                    order_id=order_id,
                    symbol=symbol,
                    side=exit_side,
                    price=exit_price,
                    quantity=pos.quantity,
                    fee=fee,
                    slippage=0.0,
                    executed_at=datetime.now(timezone.utc),
                )
                self.trades.append(trade)
                closed_trades.append(trade)

                del self.portfolio.positions[symbol]
                reason = "Stop Loss" if hit_stop else "Take Profit"
                logger.info(f"[PaperTradingEngine] Closed {pos.side} {symbol} on {reason} @ {exit_price}. Net PnL: ${net_pnl}")

        return closed_trades
