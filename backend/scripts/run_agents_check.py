import asyncio
import pandas as pd
from app.agents.market_analyst import MarketAnalystAgent
from app.agents.technical_analyst import TechnicalAnalystAgent
from app.agents.sentiment_analyst import SentimentAnalystAgent
from app.agents.ml_analyst import MLAnalystAgent
from app.agents.orchestrator import ResearchOrchestrator

dates = pd.date_range("2026-01-01", periods=60, freq="min", tz="UTC")
close = pd.Series([65000.0 + i * 5.0 for i in range(60)])
df = pd.DataFrame({
    "timestamp": dates, "open": close - 2.0, "high": close + 10.0,
    "low": close - 10.0, "close": close, "volume": pd.Series([30.0] * 60),
    "ema_20": close - 5.0, "ema_50": close - 15.0, "ema_200": close - 40.0,
    "rsi_14": pd.Series([58.0] * 60), "atr_14": pd.Series([15.0] * 60),
    "relative_volume": pd.Series([1.2] * 60),
})

async def main():
    print("Testing Market Analyst...")
    m = await MarketAnalystAgent().analyze("BTC/USDT", df)
    print("Market Analyst success:", m.agent_name, m.summary[:50])

    print("Testing Technical Analyst...")
    t = await TechnicalAnalystAgent().analyze("BTC/USDT", "1m", df)
    print("Technical Analyst success:", t.agent_name, t.summary[:50])

    print("Testing Sentiment Analyst...")
    s = await SentimentAnalystAgent().analyze("BTC/USDT")
    print("Sentiment Analyst success:", s.sentiment_label)

    print("Testing ML Analyst...")
    ml = await MLAnalystAgent().analyze("BTC/USDT", {})
    print("ML Analyst success:", ml.agent_name)

    print("Testing Research Orchestrator...")
    dossier = await ResearchOrchestrator().generate_research_dossier("BTC/USDT", df)
    print("Orchestrator success:", dossier.symbol, "Confidence:", dossier.overall_confidence)
    print("ALL AGENT TESTS PASSED!")

if __name__ == "__main__":
    asyncio.run(main())
