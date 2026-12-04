"""Favourite coins and price alerts.

An alert fires once when the last price is at or beyond its level (above: >=, below: <=); the user gets a
Telegram message and the alert is kept as history. Prices come from the one shared list of all tickers, so
checking every alert costs a single exchange request per minute.
"""

import logging
import uuid
from datetime import timedelta
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from vektor.core.db import get_db, utcnow
from vektor.core.errors import AppError, not_found
from vektor.jobs import queue
from vektor.jobs.models import Job
from vektor.modules.identity.deps import current
from vektor.modules.identity.service import Authenticated
from vektor.modules.marketdata import service as market
from vektor.modules.watch.models import FavoriteCoin, PriceAlert

log = logging.getLogger(__name__)
router = APIRouter()
MAX_FAVORITES = 50
MAX_ALERTS = 30  # waiting alerts per user
KEEP_FIRED = timedelta(days=30)


def _known(symbol: str) -> None:
    try:
        ok = market.is_spot_usdt(market.client(), symbol)
    except Exception as exc:  # noqa: BLE001 - exchange unreachable
        raise AppError("market_unavailable", 503) from exc
    if not ok:
        raise AppError("unknown_symbol", 404)


@router.get("/me/favorites")
def favorites(auth: Authenticated = Depends(current), db: Session = Depends(get_db)) -> list[str]:
    return list(
        db.scalars(
            select(FavoriteCoin.symbol).where(FavoriteCoin.owner_id == auth.user.id).order_by(FavoriteCoin.symbol)
        )
    )


class SymbolIn(BaseModel):
    symbol: str = Field(min_length=3, max_length=30)


@router.post("/me/favorites")
def add_favorite(data: SymbolIn, auth: Authenticated = Depends(current), db: Session = Depends(get_db)) -> list[str]:
    if db.get(FavoriteCoin, (auth.user.id, data.symbol)) is None:
        count = db.scalar(select(func.count()).select_from(FavoriteCoin).where(FavoriteCoin.owner_id == auth.user.id))
        if (count or 0) >= MAX_FAVORITES:
            raise AppError("too_many_favorites", 409)
        _known(data.symbol)
        db.add(FavoriteCoin(owner_id=auth.user.id, symbol=data.symbol))
        db.flush()
    return favorites(auth, db)


@router.delete("/me/favorites")
def remove_favorite(symbol: str, auth: Authenticated = Depends(current), db: Session = Depends(get_db)) -> list[str]:
    db.execute(delete(FavoriteCoin).where(FavoriteCoin.owner_id == auth.user.id, FavoriteCoin.symbol == symbol))
    db.flush()
    return favorites(auth, db)


def _alert(a: PriceAlert) -> dict:
    return {
        "id": str(a.id),
        "symbol": a.symbol,
        "direction": a.direction,
        "price": str(a.price),
        "created_at": a.created_at.isoformat() if a.created_at else None,
        "triggered_at": a.triggered_at.isoformat() if a.triggered_at else None,
        "triggered_price": None if a.triggered_price is None else str(a.triggered_price),
    }


@router.get("/me/alerts")
def alerts(auth: Authenticated = Depends(current), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(
        select(PriceAlert)
        .where(PriceAlert.owner_id == auth.user.id)
        .order_by(PriceAlert.triggered_at.is_not(None), PriceAlert.created_at.desc())
        .limit(100)
    )
    return [_alert(a) for a in rows]


class AlertIn(BaseModel):
    symbol: str = Field(min_length=3, max_length=30)
    direction: Literal["above", "below"]
    price: Decimal = Field(gt=0, max_digits=28, decimal_places=12)


@router.post("/me/alerts", status_code=201)
def add_alert(data: AlertIn, auth: Authenticated = Depends(current), db: Session = Depends(get_db)) -> dict:
    waiting = db.scalar(
        select(func.count())
        .select_from(PriceAlert)
        .where(PriceAlert.owner_id == auth.user.id, PriceAlert.triggered_at.is_(None))
    )
    if (waiting or 0) >= MAX_ALERTS:
        raise AppError("too_many_alerts", 409)
    _known(data.symbol)
    a = PriceAlert(owner_id=auth.user.id, symbol=data.symbol, direction=data.direction, price=data.price)
    db.add(a)
    db.flush()
    return _alert(a)


@router.delete("/me/alerts/{alert_id}", status_code=204)
def remove_alert(alert_id: uuid.UUID, auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    a = db.get(PriceAlert, alert_id)
    if a is None or a.owner_id != auth.user.id:
        raise not_found()
    db.delete(a)
    return Response(status_code=204)


TEXT = {
    "ru": ("🔔 <b>{symbol}</b> {verb} {level}\nСейчас: {price}", "выше", "ниже"),
    "de": ("🔔 <b>{symbol}</b> {verb} {level}\nJetzt: {price}", "über", "unter"),
    "en": ("🔔 <b>{symbol}</b> {verb} {level}\nNow: {price}", "above", "below"),
}


def _fmt(v: Decimal) -> str:
    return f"{v.normalize():f}"


def check(db: Session, prices: dict[str, float]) -> int:
    """Fire every waiting alert whose level was reached. Returns how many fired."""
    from vektor.modules.notify import texts
    from vektor.modules.notify.service import notify

    fired = 0
    for a in db.scalars(select(PriceAlert).where(PriceAlert.triggered_at.is_(None))):
        last = prices.get(a.symbol)
        if last is None:
            continue
        now = Decimal(str(last))
        if (a.direction == "above" and now >= a.price) or (a.direction == "below" and now <= a.price):
            a.triggered_at, a.triggered_price = utcnow(), now
            tpl, up, down = TEXT.get(texts.locale(db, a.owner_id), TEXT["en"])
            text = tpl.format(
                symbol=a.symbol, verb=up if a.direction == "above" else down, level=_fmt(a.price), price=_fmt(now)
            )
            notify(db, a.owner_id, "alert", text)
            fired += 1
    db.execute(delete(PriceAlert).where(PriceAlert.triggered_at < utcnow() - KEEP_FIRED))
    return fired


@queue.handler("watch.alerts")
def alerts_job(db: Session, job: Job) -> None:
    if db.scalar(select(PriceAlert.id).where(PriceAlert.triggered_at.is_(None)).limit(1)) is None:
        return  # nothing waits: no exchange request
    rows = market.all_tickers(market.client())
    check(db, {r["symbol"]: r["last"] for r in rows if r["last"] is not None})
