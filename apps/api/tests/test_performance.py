from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest

from tests.test_bot import NOW, add_signal, quote, running_bot, setup_market, user  # noqa: F401 - fixture
from vektor.core.db import new_session
from vektor.modules.bot import performance, service
from vektor.modules.bot.models import Position
from vektor.modules.notify import texts


def closed(
    db,
    owner,
    pnl,
    risk="0.5",
    entry="100",
    stop="98",
    mfe="104",
    mae="99",
    when=NOW,
    strategy="donchian_trend",
    fees=("0.01", "0.01"),
    signal=None,
):
    p = Position(
        owner_id=owner,
        mode="demo",
        status="closed",
        exchange="bybit",
        symbol="BTC/USDT",
        strategy_id=strategy,
        strategy_version="1",
        client_order_id=f"c{pnl}{when.timestamp()}{strategy}",
        qty=D("0.25"),
        entry_price=D(entry),
        entry_fee=D(fees[0]),
        exit_fee=D(fees[1]),
        stop=D(stop),
        take=D("106"),
        initial_risk=D(risk),
        opened_at=when - timedelta(hours=5),
        checked_until=when,
        closed_at=when,
        pnl=D(str(pnl)),
        mfe=D(mfe),
        mae=D(mae),
        signal_id=signal,
    )
    db.add(p)
    return p


def test_numbers_can_be_checked_by_hand(user):  # noqa: F811
    with new_session() as db:
        service.get_or_create(db, user)
        closed(db, user, 1.0, when=NOW - timedelta(days=3))  # +2 R
        closed(db, user, -0.5, when=NOW - timedelta(days=2), mfe="101", mae="98")  # -1 R
        closed(db, user, 0.25, when=NOW - timedelta(days=1))  # +0.5 R
        closed(db, user, -9.0, when=NOW - timedelta(days=1), strategy="test")  # check trades do not count
        db.commit()
        r = performance.report(db, user, now=NOW)
    assert r["trades"] == 3
    assert r["expectancy_r"] == pytest.approx(0.5) and r["total_r"] == pytest.approx(1.5)
    assert r["profit_factor"] == pytest.approx(2.5) and r["win_rate"] == pytest.approx(200 / 3)
    assert r["fees"] == pytest.approx(0.06)
    # all fees (0.06) against the gross profit of the winners (1.02 + 0.27): what the costs take away
    assert r["fee_share_of_gross"] == pytest.approx(0.06 / 1.29 * 100)
    assert r["mfe_r_avg"] == pytest.approx((2 + 0.5 + 2) / 3) and r["mae_r_avg"] == pytest.approx((-0.5 - 1 - 0.5) / 3)
    # winner 1: +2 R of a 2 R move (100 %); winner 3: +0.5 R of 2 R (25 %)
    assert r["winners_kept_of_mfe"] == pytest.approx(0.625)
    # 100 -> 101 (high, day -3) -> 100.5 -> 100.75: below that high for 3 days now
    assert r["days_in_drawdown"] == pytest.approx(3.0)


def test_drawdown_and_sortino_helpers():
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    pts = [(t0, 100), (t0 + timedelta(days=5), 95), (t0 + timedelta(days=20), 101), (t0 + timedelta(days=25), 99)]
    now, longest = performance.drawdown_days(pts, t0 + timedelta(days=30))
    assert now == 10 and longest == 20
    assert performance.sortino([0.01] * 5) is None  # too little history
    assert performance.sortino([0.01, -0.005] * 10) > 0


def test_weekly_card_and_api(client, user):  # noqa: F811
    with new_session() as db:
        service.get_or_create(db, user)
        closed(db, user, 1.0)
        db.commit()
        msg = texts.performance_msg("ru", performance.report(db, user, now=NOW + timedelta(hours=1), days=30))
        assert "Ожидание" in msg and "+2.00 R" in msg
        assert "Сделок пока нет" in texts.performance_msg("ru", performance.report(db, user, days=1))
    r = client.get("/api/performance").json()
    assert r["trades"] == 1 and r["targets"]["sortino"] == 1.5
