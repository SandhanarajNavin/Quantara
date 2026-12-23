import pytest
import pandas as pd
from datetime import datetime, timezone
from app.agents.market_analyst import MarketAnalystAgent
from app.agents.technical_analyst import TechnicalAnalystAgent
from app.agents.sentiment_analyst import SentimentAnalystAgent
from app.agents.ml_analyst import MLAnalystAgent
from app.agents.orchestrator import ResearchOrchestrator


def run_coro(coro):
    try:
        coro.send(None)
    except StopIteration as e:
        return e.value


@pytest.fixture
def agent_test_df():
    dates = pd.date_range("2026-01-01", periods=60, freq="min", tz="UTC")
    close = pd.Series([65000.0 + i * 5.0 for i in range(60)])
    return pd.DataFrame({
        "timestamp": dates,
        "open": close - 2.0,
        "high": close + 10.0,
        "low": close - 10.0,
        "close": close,
        "volume": pd.Series([30.0] * 60),
        "ema_20": close - 5.0,
        "ema_50": close - 15.0,
        "ema_200": close - 40.0,
        "rsi_14": pd.Series([58.0] * 60),
        "atr_14": pd.Series([15.0] * 60),
        "relative_volume": pd.Series([1.2] * 60),
    })


def test_specialist_agents(agent_test_df):
    market_agent = MarketAnalystAgent()
    res_m = run_coro(market_agent.analyze("BTC/USDT", agent_test_df))
    assert res_m.agent_name == "market_analyst"
    assert res_m.confidence > 0

    tech_agent = TechnicalAnalystAgent()
    res_t = run_coro(tech_agent.analyze("BTC/USDT", "1m", agent_test_df))
    assert res_t.agent_name == "technical_analyst"
    assert len(res_t.key_findings) > 0

    sentiment_agent = SentimentAnalystAgent(has_news_provider=False)
    res_s = run_coro(sentiment_agent.analyze("BTC/USDT"))
    assert res_s.sentiment_label == "UNAVAILABLE"

    ml_agent = MLAnalystAgent()
    res_ml = run_coro(ml_agent.analyze("BTC/USDT", {}))
    assert "untrained" in res_ml.summary.lower()


def test_research_orchestrator(agent_test_df):
    orchestrator = ResearchOrchestrator()
    dossier = run_coro(orchestrator.generate_research_dossier("BTC/USDT", agent_test_df))
    assert dossier.symbol == "BTC/USDT"
    assert dossier.executive_summary is not None
    assert dossier.overall_confidence > 0
    assert len(dossier.market_context) > 0

