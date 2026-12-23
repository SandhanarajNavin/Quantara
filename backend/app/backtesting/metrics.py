from typing import Dict, List
import numpy as np
import pandas as pd


class PerformanceMetrics:
    """
    Computes professional quantitative portfolio and trade performance metrics.
    Pure calculations, no fabricated figures.
    """

    @staticmethod
    def calculate_trade_metrics(pnls: List[float], initial_capital: float = 100000.0) -> Dict[str, float]:
        if not pnls:
            return {
                "total_trades": 0,
                "win_rate": 0.0,
                "profit_factor": 0.0,
                "expectancy": 0.0,
                "max_drawdown_pct": 0.0,
                "sharpe_ratio": 0.0,
                "total_pnl": 0.0,
            }

        pnl_arr = np.array(pnls)
        wins = pnl_arr[pnl_arr > 0]
        losses = pnl_arr[pnl_arr < 0]

        total_trades = len(pnl_arr)
        win_count = len(wins)
        loss_count = len(losses)
        win_rate = win_count / total_trades if total_trades > 0 else 0.0

        gross_profit = float(np.sum(wins)) if win_count > 0 else 0.0
        gross_loss = float(abs(np.sum(losses))) if loss_count > 0 else 0.0
        profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else (99.0 if gross_profit > 0 else 0.0)

        avg_win = float(np.mean(wins)) if win_count > 0 else 0.0
        avg_loss = float(abs(np.mean(losses))) if loss_count > 0 else 0.0
        expectancy = (win_rate * avg_win) - ((1.0 - win_rate) * avg_loss)

        # Equity curve & Max Drawdown
        equity_curve = initial_capital + np.cumsum(pnl_arr)
        running_max = np.maximum.accumulate(equity_curve)
        drawdown = (equity_curve - running_max) / running_max
        max_drawdown_pct = float(abs(np.min(drawdown))) if len(drawdown) > 0 else 0.0

        # Sharpe ratio on trade returns
        trade_returns = pnl_arr / initial_capital
        mean_ret = np.mean(trade_returns)
        std_ret = np.std(trade_returns)
        sharpe = float((mean_ret / (std_ret + 1e-10)) * np.sqrt(252)) if std_ret > 0 else 0.0

        return {
            "total_trades": total_trades,
            "win_rate": round(win_rate, 4),
            "profit_factor": round(profit_factor, 2),
            "expectancy": round(expectancy, 2),
            "max_drawdown_pct": round(max_drawdown_pct, 4),
            "sharpe_ratio": round(sharpe, 2),
            "total_pnl": round(float(np.sum(pnl_arr)), 2),
        }
