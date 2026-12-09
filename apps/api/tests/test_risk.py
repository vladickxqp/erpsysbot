from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest

from vektor.modules.risk.manager import (
    AccountState,
    Instrument,
    Market,
    Proposal,
    RiskSettings,
    approve,
    ceil_step,
    floor_step,
    lock_state,
)

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
S = RiskSettings()
BTC = Instrument("BTC/EUR", qty_step=D("0.00001"), min_qty=D("0.00001"), min_notional=D("5"), price_tick=D("0.1"))


def account(**kw):
    base = dict(equity=D("100"), available=D("100"), peak_equity=D("100"), day_start_equity=D("100"))
    return AccountState(**{**base, **kw})


def market(**kw):
    base = dict(bid=D("60000"), ask=D("60010"), data_time=NOW - timedelta(minutes=5), quote_volume_24h=D("50000000"))
    return Market(**{**base, **kw})


def proposal(**kw):
    base = dict(symbol="BTC/EUR", entry=D("60010"), stop=D("58810"), take=D("62410"), signal_id="s1")
    return Proposal(**{**base, **kw})


def test_position_size_respects_risk_per_trade_including_costs():
    d = approve(proposal(), S, account(), BTC, market(), NOW)
    assert d.approved, d.reasons
    assert d.risk_amount <= D("0.50")  # 0.5 % of 100 EUR
    assert d.risk_amount > D("0.45")  # and uses almost all of it
    assert d.qty == floor_step(d.qty, BTC.qty_step)
    assert d.entry > D("60010")  # slippage on top of the ask


def test_reserve_and_exposure_cap_the_position():
    # Tight stop -> risk sizing would want a huge position; reserve (30 %) caps notional at ~70 EUR.
    d = approve(proposal(stop=D("59990")), S, account(), BTC, market(), NOW)
    assert d.approved
    assert d.notional <= D("70")


def test_not_enough_free_money():
    d = approve(proposal(), S, account(available=D("25")), BTC, market(), NOW)
    assert not d.approved and d.reasons == ["insufficient_balance"]


def test_below_minimum_order_is_refused_not_rounded_up():
    big_min = replace(BTC, min_notional=D("80"))
    d = approve(proposal(), S, account(), big_min, market(), NOW)
    assert not d.approved and d.reasons == ["below_min_order"]


@pytest.mark.parametrize(
    ("state", "lock"),
    [
        (dict(equity=D("98.5"), day_start_equity=D("100")), "daily_loss"),
        (dict(equity=D("96"), day_start_equity=D("96.5"), week_start_equity=D("100")), "weekly_loss"),
        (dict(equity=D("90"), peak_equity=D("100"), day_start_equity=D("90")), "drawdown"),
        (dict(consecutive_losses=3, last_loss_at=NOW - timedelta(hours=2)), "cooldown"),
        (dict(manual_lock=True), "manual"),
    ],
)
def test_locks_stop_every_new_trade(state, lock):
    d = approve(proposal(), S, account(**state), BTC, market(), NOW)
    assert not d.approved and d.lock == lock


def test_cooldown_ends():
    a = account(consecutive_losses=3, last_loss_at=NOW - timedelta(hours=25))
    assert lock_state(S, a, NOW) is None


def test_daily_loss_just_below_limit_still_trades():
    assert approve(proposal(), S, account(equity=D("99.0")), BTC, market(), NOW).approved


def test_trade_risk_never_exceeds_what_is_left_of_the_daily_limit():
    small = replace(BTC, min_notional=D("1"))
    d = approve(proposal(), S, account(equity=D("98.6")), small, market(), NOW)
    assert d.approved and d.risk_amount <= D("0.1")  # 1.5 % of 100 = 1.5, already lost 1.4


def test_target_already_reached_by_the_live_price():
    d = approve(proposal(take=D("60020")), S, account(), BTC, market(), NOW)
    assert not d.approved and d.reasons == ["target_already_reached"]


def test_old_signal_whose_reward_shrank_is_refused():
    # the price ran up since the signal: from 61000 the target 62410 no longer pays for the risk to 58810
    late = market(bid=D("61000"), ask=D("61010"))
    d = approve(proposal(), S, account(), BTC, late, NOW)
    assert not d.approved and d.reasons == ["reward_too_small"]


@pytest.mark.parametrize(
    ("kwargs", "reason"),
    [
        (dict(acc=dict(open_positions=1)), "max_open_positions"),
        (dict(acc=dict(open_symbols=frozenset({"BTC/EUR"}), open_positions=0)), "duplicate_position"),
        (dict(acc=dict(exchange_ok=False)), "exchange_unavailable"),
        (dict(mkt=dict(data_time=NOW - timedelta(hours=3))), "stale_data"),
        (dict(mkt=dict(bid=D("59000"), ask=D("60010"))), "spread_too_wide"),
        (dict(mkt=dict(bid=D("60020"), ask=D("60010"))), "invalid_quote"),
        (dict(mkt=dict(quote_volume_24h=D("1000"))), "low_liquidity"),
        (dict(mkt=dict(abnormal_volatility=True)), "abnormal_volatility"),
        (dict(prop=dict(stop=D("61000"))), "invalid_levels"),
    ],
)
def test_each_safety_check(kwargs, reason):
    d = approve(
        proposal(**kwargs.get("prop", {})),
        S,
        account(**kwargs.get("acc", {})),
        BTC,
        market(**kwargs.get("mkt", {})),
        NOW,
    )
    assert not d.approved and reason in d.reasons


def test_levels_are_on_the_price_grid_and_stop_rounds_toward_entry():
    d = approve(proposal(stop=D("58810.07"), take=D("62410.09")), S, account(), BTC, market(), NOW)
    assert d.stop == D("58810.1") and d.take == D("62410.0")
    assert ceil_step(D("1.01"), D("0.1")) == D("1.1") and floor_step(D("1.09"), D("0.1")) == D("1.0")


def test_a_position_that_moves_like_an_open_one_is_refused():
    open_eth = dict(open_positions=1, open_symbols=frozenset({"ETH/USDT"}))
    two = replace(S, max_open_positions=2)
    d = approve(proposal(), two, account(**open_eth, correlation=D("0.91")), BTC, market(), NOW)
    assert not d.approved and d.reasons == ["correlated_position"]
    assert approve(proposal(), two, account(**open_eth, correlation=D("0.55")), BTC, market(), NOW).approved
    assert approve(proposal(), two, account(**open_eth), BTC, market(), NOW).approved  # unknown: not blocked


def test_weekly_limit_is_ignored_without_a_week_start_and_caps_the_risk_near_the_limit():
    assert lock_state(S, account(equity=D("90"), peak_equity=D("90"), day_start_equity=D("90")), NOW) is None
    small = replace(BTC, min_notional=D("1"))
    a = account(equity=D("96.2"), day_start_equity=D("96.2"), week_start_equity=D("100"))
    d = approve(proposal(), S, a, small, market(), NOW)
    assert d.approved and d.risk_amount <= D("0.2")  # 4 % of 100 = 4, already lost 3.8


def test_short_levels_mirror_the_long_rules():
    short = proposal(entry=D("60000"), stop=D("61200"), take=D("57600"), side="short")
    d = approve(short, S, account(), BTC, market(), NOW)
    assert d.approved and d.stop > d.entry > d.take
    assert d.entry < D("60000")  # sold at the bid minus slippage
    assert d.risk_amount <= D("0.5") + D("0.001")  # 0.5 % of 100
    wrong = proposal(entry=D("60000"), stop=D("58800"), take=D("62400"), side="short")
    assert approve(wrong, S, account(), BTC, market(), NOW).reasons == ["invalid_levels"]
    tight = proposal(entry=D("60000"), stop=D("61200"), take=D("59500"), side="short")
    assert approve(tight, S, account(), BTC, market(), NOW).reasons == ["reward_too_small"]


def test_leverage_is_the_highest_safe_one_under_the_ceiling():
    from vektor.modules.risk.manager import liquidation_price, safe_leverage

    s = replace(S, max_leverage=100)
    # stop 3 % away: liquidation must be >= 6 % away -> 1 / (0.06 + 0.005) = 15.4 -> 15x
    assert safe_leverage(D("0.03"), s) == 15
    assert safe_leverage(D("0.03"), replace(S, max_leverage=5)) == 5  # never above the owner's ceiling
    assert safe_leverage(D("0.6"), s) == 1
    liq = liquidation_price(D("100"), 15, "long", s)
    assert liq < D("94")  # more than twice the 3 % stop distance away
    assert liquidation_price(D("100"), 15, "short", s) > D("106")


def test_perp_long_risks_the_same_as_spot_but_locks_less_money():
    p = proposal(market="perp")
    spot = approve(proposal(), S, account(), BTC, market(), NOW)
    lev = approve(p, replace(S, max_leverage=10, fee_rate=D("0.00055")), account(), BTC, market(), NOW)
    assert spot.approved and lev.approved and lev.leverage > 1
    assert lev.risk_amount <= D("0.5") + D("0.001") and spot.risk_amount <= D("0.5") + D("0.001")
    assert lev.margin < lev.notional and lev.liquidation < lev.stop < lev.entry


def test_open_risk_in_one_direction_is_capped():
    three = replace(S, max_open_positions=5)
    small = replace(BTC, min_notional=D("1"))
    # 1.5 % of 100 = 1.5 in total; 1.2 already open long: at most 0.3 for a new long
    d = approve(proposal(), three, account(open_risk_long=D("1.2")), small, market(), NOW)
    assert d.approved and d.risk_amount <= D("0.3") + D("0.001")
    full = approve(proposal(), three, account(open_risk_long=D("1.5")), small, market(), NOW)
    assert not full.approved and full.reasons == ["portfolio_heat"]
    # open longs do not block a short: the cap is per direction
    short = proposal(entry=D("60000"), stop=D("61200"), take=D("57600"), side="short")
    assert approve(short, three, account(open_risk_long=D("1.5")), small, market(), NOW).approved


def test_one_position_per_direction_when_limited():
    from datetime import UTC, datetime
    from decimal import Decimal as Dd

    from vektor.modules.risk.manager import AccountState, Instrument, Market, Proposal, RiskSettings, approve

    s = RiskSettings(max_open_positions=2, max_per_side=1, max_leverage=5)
    now = datetime(2026, 1, 1, tzinfo=UTC)
    inst = Instrument("X", Dd("0.001"), Dd("0.001"), Dd("5"), Dd("0.01"))
    m = Market(bid=Dd("100"), ask=Dd("100.02"), data_time=now, quote_volume_24h=Dd("10000000"))
    a = AccountState(
        equity=Dd("3000"),
        available=Dd("3000"),
        peak_equity=Dd("3000"),
        day_start_equity=Dd("3000"),
        open_positions=1,
        open_long=1,
    )
    long = Proposal("X", Dd("100"), Dd("97"), Dd("106"), "t", side="long", market="perp")
    short = Proposal("X", Dd("100"), Dd("103"), Dd("94"), "t", side="short", market="perp")
    assert "side_taken" in approve(long, s, a, inst, m, now).reasons
    assert "side_taken" not in approve(short, s, a, inst, m, now).reasons
