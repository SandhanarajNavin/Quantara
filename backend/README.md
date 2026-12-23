# AI-Powered Multi-Timeframe Crypto Intraday Trading & Research Platform

A production-grade, modular quantitative cryptocurrency research and paper-trading engine enhanced with machine learning and specialized AI research agents.

> **CRITICAL NOTICE**: This platform operates strictly in **research and paper-trading mode**. It connects exclusively to public market data endpoints and does **not** support real-money order routing or private exchange API trading credentials.

---

## 1. Architectural Highlights

- **Modular Monolith**: Strict domain separation across 12 core domains without distributed network serialization latency.
- **Independent Quant Engine**: Market data ingestion, technical indicators, quantitative strategies, deterministic risk limits, and paper execution run with sub-10ms latency completely decoupled from LLM availability.
- **Point-in-Time Multi-Timeframe Alignment**: 1m, 5m, 15m, and 1h candle alignments utilize backward-merged completed bars (`direction='backward'`) to eliminate future-data lookahead bias.
- **Triple-Barrier Machine Learning**: Setup quality formulated as explicit trade outcomes (Target Hit vs. Stop Hit vs. Horizon Expired) calibrated with Brier score and walk-forward cross-validation.
- **PydanticAI Research Agents**: Specialist agents (*Market Analyst*, *Technical Analyst*, *Sentiment Analyst*, *ML Analyst*) equipped with typed read-only tools to synthesize structured explainability reports without hallucinating market data or overriding risk controls.
- **Deterministic Hard Risk Controls**: Non-bypassable pre-trade validation enforcing max risk per trade, max daily loss limits, portfolio exposure ceilings, and consecutive loss cooldowns.
- **Realistic Event-Driven Execution**: Simulates maker/taker fee tiers (0.02%/0.05%), fixed and volatility-scaled slippage, and mark-to-market position repricing.

---

## 2. Directory Structure

```text
backend/
├── app/
│   ├── main.py                     # FastAPI application entrypoint & lifespan
│   ├── config.py                   # Pydantic v2 settings & environment variables
│   │
│   ├── api/v1/                     # Versioned REST API endpoints
│   │   ├── market.py               # Symbols, tickers, candles, orderbook, funding
│   │   ├── analysis.py             # Regime classification, technical indicators, features
│   │   ├── strategies.py           # Strategy catalog, backtesting execution, performance
│   │   ├── ml.py                   # Models catalog, training triggers, predictions
│   │   ├── agents.py               # AI specialist research dossier generation
│   │   ├── signals.py              # Centralized signal proposals (LONG/SHORT/NO_TRADE)
│   │   ├── risk.py                 # Risk limits configuration & audit logs
│   │   └── paper_trading.py        # Paper accounts, positions, orders, trades
│   │
│   ├── core/                       # Core system infrastructure
│   │   ├── database.py             # Async SQLAlchemy 2.0 session factory
│   │   ├── redis.py                # Redis async client with in-memory fallback
│   │   ├── logging.py              # Structured JSON logging with ISO UTC timestamps
│   │   └── exceptions.py           # Domain exception hierarchy
│   │
│   ├── models/                     # TimescaleDB & SQLAlchemy 2.0 models
│   │   ├── market.py               # Exchanges, pairs, candles, orderbooks, funding
│   │   ├── features.py             # Indicators, features, regimes
│   │   ├── strategy.py             # Strategy definitions, signals, evaluations
│   │   ├── ml.py                   # Model registry and predictions
│   │   ├── backtest.py             # Backtest runs and simulated trades
│   │   ├── paper.py                # Paper accounts, positions, orders, trades
│   │   └── system.py               # Risk events, agent runs, audit records
│   │
│   ├── market_data/                # Market data ingestion & streaming
│   │   ├── collectors/             # Historical REST pagination & gap validators
│   │   ├── exchanges/              # CCXT exchange abstraction adapters
│   │   ├── websocket/              # Resilient WebSocket client & kline handler
│   │   ├── candle_builder.py       # Real-time multi-timeframe candle aggregator
│   │   └── validators.py           # OHLC integrity & freshness checks
│   │
│   ├── features/                   # Deterministic feature engineering
│   │   ├── technical.py            # EMA, RSI, MACD, ATR, Bollinger Bands, VWAP
│   │   ├── volume.py               # Relative volume, volume acceleration, imbalance
│   │   ├── market_structure.py     # Swing highs/lows, liquidity sweeps, VWAP dev
│   │   ├── derivatives.py          # Funding momentum, open interest deltas
│   │   └── pipeline.py             # Multi-timeframe backward alignment
│   │
│   ├── strategies/                 # Pluggable quantitative strategy suite
│   │   ├── base.py                 # Common strategy interface & signal contract
│   │   ├── vwap_pullback.py        # Trend-continuation pullback to VWAP
│   │   ├── liquidity_sweep.py      # Turtle-soup false breakout and reclaim
│   │   ├── momentum_breakout.py    # Bollinger squeeze breakout with volume
│   │   └── mean_reversion.py       # Extreme deviation in ranging markets
│   │
│   ├── regime/                     # Market regime classification
│   │   ├── base.py                 # Regime types and base classifier interface
│   │   ├── rule_based.py           # Trend, volatility, and breakout rules
│   │   └── ml_regime.py            # Probabilistic interface (GMM/HMM)
│   │
│   ├── ml/                         # Machine learning engine
│   │   ├── datasets.py             # Triple-barrier labeling & chronological splits
│   │   ├── training.py             # LightGBM, Random Forest, Logistic Regression
│   │   ├── evaluation.py           # ROC-AUC, Brier score, calibration metrics
│   │   ├── inference.py            # Calibrated probability inference service
│   │   └── registry.py             # Model versioning and active deployment
│   │
│   ├── agents/                     # PydanticAI research agent layer
│   │   ├── schemas.py              # Typed agent analysis schemas
│   │   ├── tools.py                # Read-only quant & market tools (MCP ready)
│   │   ├── market_analyst.py       # Regime & multi-timeframe analysis
│   │   ├── technical_analyst.py    # Price structure & invalidation levels
│   │   ├── sentiment_analyst.py    # Verified crypto headlines (no hallucination)
│   │   ├── ml_analyst.py           # Model uncertainty and probability assessment
│   │   └── orchestrator.py         # Synthesis dossier generation
│   │
│   ├── signals/                    # Signal aggregation & gating
│   │   ├── aggregator.py           # Multilateral confirmation (Regime + ML)
│   │   └── schemas.py              # Trade proposal contract
│   │
│   ├── risk/                       # Independent deterministic risk engine
│   │   ├── limits.py               # Risk limits configuration model
│   │   └── engine.py               # Hard constraints, sizing & breaker checks
│   │
│   ├── backtesting/                # Backtesting & validation
│   │   ├── metrics.py              # Sharpe, Max Drawdown, Expectancy, Win Rate
│   │   └── execution_simulator.py  # Realistic intrabar fills, slippage, fees
│   │
│   └── paper_trading/              # Virtual execution & portfolio management
│       ├── portfolio.py            # Cash, positions, margin, mark-to-market
│       ├── execution.py            # Virtual orders, trades, fee schedules
│       └── engine.py               # Simulation engine & position tracker
│
├── tests/                          # Automated Pytest suite
│   ├── test_foundation.py
│   ├── test_features.py
│   ├── test_strategies.py
│   ├── test_risk.py
│   ├── test_paper_trading.py
│   ├── test_ml.py
│   └── test_agents.py
│
├── docker-compose.yml              # TimescaleDB, Redis, Backend orchestration
├── Dockerfile                      # Production container image
├── pyproject.toml                  # Dependencies & packaging metadata
└── .env.example                    # Environment template
```

---

## 3. Quickstart & Execution

### 1. Local Environment Setup
```bash
cd backend
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
```

### 2. Run Database & Cache via Docker
```bash
docker compose up -d timescaledb redis
```

### 3. Start Application
```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```
Interactive OpenAPI documentation will be accessible at:
- **Swagger UI**: `http://localhost:8000/docs`
- **ReDoc**: `http://localhost:8000/redoc`

### 4. Run Test Suite
```bash
pytest -v
```
