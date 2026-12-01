"""Order execution on Bybit spot through ccxt (used with Demo Trading in this release).

Only three things are sent: a market buy, a conditional stop-loss sell that rests on the exchange, and a market
sell. Every call is made after the Risk Manager approved the trade. Amounts come back from the exchange's own
fill report, never from our assumptions.
"""

import contextlib
import time
from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal

D = Decimal


@dataclass
class Fill:
    order_id: str
    qty: Decimal  # base amount received (buy, after fees paid in base) or sold
    price: Decimal  # average fill price
    fee: Decimal  # fee in quote currency


class ExecutionError(Exception):
    pass


def _d(v) -> Decimal:
    return D(str(v)) if v is not None else D(0)


class BybitExecutor:
    def __init__(self, ex, wait_seconds: float = 0.5, attempts: int = 8):
        self.ex = ex
        self.wait = wait_seconds
        self.attempts = attempts
        self._markets = False

    def _load(self):
        if not self._markets:
            self.ex.load_markets()
            self._markets = True

    def _amount(self, symbol: str, qty: Decimal) -> float:
        self._load()
        step = _d(self.ex.market(symbol)["precision"]["amount"] or "0.00000001")
        return float((qty / step).to_integral_value(rounding=ROUND_DOWN) * step)

    def _fetch(self, order_id: str, symbol: str, stop: bool = False) -> dict:
        params = {"acknowledged": True}
        if stop:
            params["orderFilter"] = "StopOrder"
        return self.ex.fetch_order(order_id, symbol, params)

    def _fill(self, order: dict, symbol: str, side: str) -> Fill:
        base, quote = symbol.split("/")
        filled, price = _d(order.get("filled")), _d(order.get("average") or order.get("price"))
        fees = order.get("fees") or ([order["fee"]] if order.get("fee") else [])
        base_fee = sum((_d(f.get("cost")) for f in fees if f and f.get("currency") == base), D(0))
        quote_fee = sum((_d(f.get("cost")) for f in fees if f and f.get("currency") == quote), D(0))
        qty = filled - base_fee if side == "buy" else filled
        return Fill(order_id=str(order["id"]), qty=qty, price=price, fee=quote_fee + base_fee * price)

    @staticmethod
    def _done(o: dict) -> bool:
        """Finished with something filled: a market order cancelled after a partial fill still moved coins."""
        return o.get("status") in ("closed", "canceled", "expired") and _d(o.get("filled")) > 0

    def _wait_filled(self, order_id: str, symbol: str, side: str) -> Fill:
        for _ in range(self.attempts):
            o = self._fetch(order_id, symbol)
            if self._done(o):
                return self._fill(o, symbol, side)
            if o.get("status") in ("canceled", "rejected", "expired"):
                raise ExecutionError(f"{side} order {o.get('status')}")
            time.sleep(self.wait)
        raise ExecutionError(f"{side} order not filled in time")

    def buy(self, symbol: str, qty: Decimal, client_id: str) -> Fill:
        o = self.ex.create_order(
            symbol,
            "market",
            "buy",
            self._amount(symbol, qty),
            None,
            {"marketUnit": "baseCoin", "orderLinkId": client_id},
        )
        return self._wait_filled(str(o["id"]), symbol, "buy")

    def place_stop(self, symbol: str, qty: Decimal, trigger: Decimal) -> str:
        self._load()
        o = self.ex.create_order(
            symbol,
            "market",
            "sell",
            self._amount(symbol, qty),
            None,
            {"triggerPrice": self.ex.price_to_precision(symbol, float(trigger)), "orderFilter": "StopOrder"},
        )
        return str(o["id"])

    def find(self, symbol: str, client_id: str) -> Fill | str | None:
        """Look an order up by our client id: its Fill, "pending" while it is still working, None if absent.

        Bybit refuses a second order with the same client id, so this tells whether a buy really happened.
        """
        for fetch in (self.ex.fetch_open_orders, self.ex.fetch_closed_orders):
            for o in fetch(symbol, None, None, {"orderLinkId": client_id}):
                if o.get("clientOrderId") != client_id:
                    continue
                if self._done(o):
                    return self._fill(o, symbol, o.get("side") or "buy")
                if o.get("status") == "open":
                    return "pending"
        return None

    def _stop_order(self, symbol: str, order_id: str) -> dict | None:
        """A conditional order by id; older ones are looked up in the order history. None if unknown."""
        import ccxt

        try:
            return self._fetch(order_id, symbol, stop=True)
        except ccxt.OrderNotFound:
            pass
        with contextlib.suppress(ccxt.BaseError):
            for o in self.ex.fetch_closed_orders(symbol, None, 50, {"orderFilter": "StopOrder"}):
                if str(o.get("id")) == str(order_id):
                    return o
        return None

    def order_state(self, symbol: str, order_id: str) -> str:
        """open (resting), filled, or gone (cancelled, rejected, expired or unknown)."""
        o = self._stop_order(symbol, order_id)
        if o is None:
            return "gone"
        if o.get("status") == "open":
            return "open"
        if o.get("status") == "closed" and _d(o.get("filled")) > 0:
            return "filled"
        return "gone"

    def free(self, asset: str) -> Decimal:
        return _d(self.ex.fetch_balance()["free"].get(asset))

    def stop_fill(self, symbol: str, order_id: str) -> Fill | None:
        """The stop's fill if the exchange executed it, else None (still waiting)."""
        o = self._stop_order(symbol, order_id)
        if o is not None and o.get("status") == "closed" and _d(o.get("filled")) > 0:
            return self._fill(o, symbol, "sell")
        return None

    def cancel_stop(self, symbol: str, order_id: str) -> None:
        import ccxt

        # already triggered or cancelled: fine, the caller checks stop_fill
        with contextlib.suppress(ccxt.OrderNotFound):
            self.ex.cancel_order(order_id, symbol, {"orderFilter": "StopOrder"})

    def sell(self, symbol: str, qty: Decimal, client_id: str) -> Fill:
        base = symbol.split("/")[0]
        free = _d(self.ex.fetch_balance()["free"].get(base))
        amount = self._amount(symbol, min(qty, free))
        if amount <= 0:
            raise ExecutionError(f"nothing to sell: {base} free {free}")
        o = self.ex.create_order(symbol, "market", "sell", amount, None, {"orderLinkId": client_id})
        return self._wait_filled(str(o["id"]), symbol, "sell")
