from contextlib import asynccontextmanager
import logging
import time
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import settings
from app.core.database import check_database_health
from app.core.logging import setup_logging
from app.core.redis import redis_manager
from app.api.v1 import api_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Setup structured JSON logging
    setup_logging(settings.LOG_LEVEL)
    logger.info("Starting Crypto Quant Trading Platform...")

    # Initialize Redis connection pool / mock
    await redis_manager.connect()

    yield

    # Cleanup resources on shutdown
    logger.info("Shutting down Crypto Quant Trading Platform...")
    await redis_manager.close()


app = FastAPI(
    title=settings.APP_NAME,
    description="Production-grade AI-powered Cryptocurrency Intraday Quantitative Trading and Paper-Trading Platform.",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url=f"{settings.API_V1_PREFIX}/openapi.json",
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register versioned API v1 routes
app.include_router(api_router, prefix=settings.API_V1_PREFIX)


@app.middleware("http")
async def add_process_time_header(request: Request, call_next):
    start_time = time.perf_counter()
    response = await call_next(request)
    process_time = time.perf_counter() - start_time
    response.headers["X-Process-Time-Sec"] = f"{process_time:.6f}"
    return response


@app.get("/health", tags=["System"])
async def health_check():
    """Health check endpoint indicating whether the application process is running."""
    return {
        "status": "healthy",
        "app": settings.APP_NAME,
        "environment": settings.ENVIRONMENT,
        "mode": "research_and_paper_trading_only",
    }


@app.get("/ready", tags=["System"])
async def readiness_check():
    """Readiness check indicating whether downstream resources (DB, Redis) are reachable."""
    db_ok = await check_database_health()
    redis_ok = await redis_manager.ping()

    is_ready = db_ok or settings.ENVIRONMENT == "development"
    status_code = status.HTTP_200_OK if is_ready else status.HTTP_503_SERVICE_UNAVAILABLE

    return JSONResponse(
        status_code=status_code,
        content={
            "status": "ready" if is_ready else "degraded",
            "database_connected": db_ok,
            "redis_connected": redis_ok,
            "is_paper_trading": True,
        }
    )


@app.get("/metrics", tags=["System"])
async def metrics_endpoint():
    """Prometheus-compatible or JSON metrics reporting core platform health."""
    return {
        "uptime_sec": time.time(),
        "active_exchange": settings.DEFAULT_EXCHANGE,
        "supported_symbols": settings.SUPPORTED_SYMBOLS,
        "default_timeframes": settings.DEFAULT_TIMEFRAMES,
        "max_risk_per_trade_pct": settings.MAX_RISK_PER_TRADE_PCT,
    }
