import logging
import os
import threading

from fastapi import FastAPI
from sqlalchemy import text

from vektor.core import errors
from vektor.core.db import get_engine
from vektor.core.security import OriginCheck
from vektor.registry import load_modules


def create_app() -> FastAPI:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    # httpx logs full request URLs at INFO; Telegram URLs contain the bot token -> never log them
    logging.getLogger("httpx").setLevel(logging.WARNING)
    load_modules()
    from vektor.ai.router import router as ai_router
    from vektor.modules.admin.service import router as admin_router
    from vektor.modules.admin.users import router as users_router
    from vektor.modules.analyst.service import router as analyst_router
    from vektor.modules.backtest.service import router as backtest_router
    from vektor.modules.bot.router import router as bot_router
    from vektor.modules.exchange.service import router as exchange_router
    from vektor.modules.identity.invites import router as invites_router
    from vektor.modules.identity.router import router as identity_router
    from vektor.modules.marketdata.router import router as market_router
    from vektor.modules.notify.router import router as notify_router
    from vektor.modules.notify.webapp import router as webapp_router
    from vektor.modules.research.discovery import router as discovery_router
    from vektor.modules.research.service import router as research_router
    from vektor.modules.sentiment.service import router as sentiment_router
    from vektor.modules.signals.router import router as signals_router
    from vektor.modules.watch.service import router as watch_router

    app = FastAPI(title="VEKTOR API", docs_url=None, redoc_url=None, openapi_url="/api/openapi.json")
    app.add_middleware(OriginCheck)
    errors.install(app)
    app.include_router(identity_router, prefix="/api")
    app.include_router(invites_router, prefix="/api")
    app.include_router(ai_router, prefix="/api")
    app.include_router(market_router, prefix="/api")
    app.include_router(signals_router, prefix="/api")
    app.include_router(bot_router, prefix="/api")
    app.include_router(notify_router, prefix="/api")
    app.include_router(webapp_router, prefix="/api")
    app.include_router(backtest_router, prefix="/api")
    app.include_router(admin_router, prefix="/api")
    app.include_router(users_router, prefix="/api")
    app.include_router(exchange_router, prefix="/api")
    app.include_router(sentiment_router, prefix="/api")
    app.include_router(research_router, prefix="/api")
    app.include_router(discovery_router, prefix="/api")
    app.include_router(analyst_router, prefix="/api")
    app.include_router(watch_router, prefix="/api")

    if os.environ.get("VEKTOR_WARMUP") == "1":
        from vektor.modules.marketdata.service import warm_up

        threading.Thread(target=warm_up, name="market-warm-up", daemon=True).start()

    @app.get("/api/healthz")
    def healthz():
        with get_engine().connect() as conn:
            conn.execute(text("select 1"))
        return {"ok": True}

    return app


app = create_app()
