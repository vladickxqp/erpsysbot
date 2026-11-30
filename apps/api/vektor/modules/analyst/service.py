"""AI market analyst: a structured, explainable reading of the computed analysis.

The model only describes what the numbers show. It never places orders, never changes the bot and cannot
bypass the Risk Manager; its text is shown next to the data it was given. Without a configured provider the
endpoint answers `ai_not_configured`.
"""

import json
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from vektor.ai import gateway
from vektor.ai.roles import Role, wrap_material
from vektor.core import ratelimit
from vektor.core.config import get_settings
from vektor.core.db import get_db
from vektor.core.errors import AppError
from vektor.modules.analysis import service as analysis
from vektor.modules.identity.deps import current
from vektor.modules.identity.service import Authenticated
from vektor.modules.sentiment.service import latest as fear_greed
from vektor.modules.signals.models import TradingSignal

INSTRUCTIONS = (
    "Write a short market report for one spot pair from the computed indicators, market regime, levels, "
    "recent strategy signals and the Fear & Greed index you are given. Use only these numbers; if something "
    "is missing or contradictory, say so. Describe scenarios with the condition that would confirm or cancel "
    "each one. Do not give personal financial advice, do not promise outcomes, do not tell the reader to buy "
    "or sell. Write in the requested language. Keep pair names, numbers and indicator names exactly as given; "
    "express regime labels such as sideways or low_volatility as ordinary words of that language."
)
LANG = {"de": "German", "en": "English", "ru": "Russian"}


class Scenario(BaseModel):
    name: str = Field(max_length=60)
    condition: str = Field(max_length=300)
    invalidation: str = Field(max_length=300)


class MarketReport(BaseModel):
    summary: str = Field(max_length=700)
    regime: str = Field(max_length=300)
    scenarios: list[Scenario] = Field(max_length=3)
    risks: list[str] = Field(max_length=5)
    data_gaps: list[str] = Field(max_length=5)
    confidence: Literal["low", "medium", "high"]


def material(db: Session, symbol: str) -> dict:
    [ov] = analysis.overview(db, [symbol], live=False)
    signals = db.scalars(
        select(TradingSignal).where(TradingSignal.symbol == symbol).order_by(TradingSignal.candle_time.desc()).limit(5)
    )
    fg = fear_greed(db, days=7)
    return {
        "symbol": symbol,
        "h1": ov["h1"],
        "h4": ov["h4"],
        "data": ov["data"],
        "recent_signals": [
            {"strategy": s.strategy_id, "time": s.candle_time.isoformat(), "status": s.status} for s in signals
        ],
        "fear_greed": {"latest": fg["latest"], "last_7_days": fg["history"]},
    }


router = APIRouter()


class ReportIn(BaseModel):
    symbol: str
    locale: Literal["de", "en", "ru"] = "en"


@router.post("/analyst/report")
def report(data: ReportIn, auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    if data.symbol not in get_settings().symbols:
        raise AppError("invalid_input", 422)
    ratelimit.hit(db, f"analyst:{auth.user.id}", limit=20, window_seconds=3600)
    db.commit()
    facts = material(db, data.symbol)
    out = gateway.complete_json(
        db,
        task="market_report",
        role=Role.ANALYST,
        user=f"Language: {LANG[data.locale]}\n" + wrap_material(json.dumps(facts, default=str)),
        schema=MarketReport,
        owner_id=auth.user.id,
        tier="fast",
        instructions=INSTRUCTIONS,
        max_tokens=1500,
        cache_days=1,
    )
    return {
        "symbol": data.symbol,
        "report": out.model_dump(),
        "based_on": facts["data"],
        "fear_greed": facts["fear_greed"]["latest"],
    }
