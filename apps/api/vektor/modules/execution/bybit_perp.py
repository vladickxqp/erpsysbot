"""Order execution on Bybit USDT perpetuals (linear futures), used with Demo Trading.

It offers the same calls as the spot executor, so the bot manages a futures position exactly like a spot one:
- buy  = open the position in its direction (long: buy, short: sell), after setting isolated margin and leverage
- sell = close it with a reduce-only market order (long: sell, short: buy)
- place_stop = a reduce-only conditional market order that rests on the exchange
- free(base) = the size of the open position (where the spot executor reports the coins held)
Symbols are given as spot pairs ("SOL/USDT") and mapped to the perpetual ("SOL/USDT:USDT").
"""

import contextlib
from decimal import Decimal

from vektor.modules.execution.bybit import BybitExecutor, ExecutionError, Fill, _d


def perp(symbol: str) -> str:
    return symbol if ":" in symbol else f"{symbol}:{symbol.split('/')[1]}"


class BybitPerpExecutor(BybitExecutor):
    market = "perp"

    def __init__(self, ex, side: str = "long", leverage: int = 1, **kw):
        super().__init__(ex, **kw)
        if side not in ("long", "short"):
            raise ValueError(side)
        self.side = side
        self.leverage = max(1, int(leverage))
        self._isolated = False

    @property
    def _open_side(self) -> str:
        return "buy" if self.side == "long" else "sell"

    @property
    def _close_side(self) -> str:
        return "sell" if self.side == "long" else "buy"

    def _prepare(self, symbol: str) -> None:
        """Isolated margin and the trade's leverage; "not modified" answers are fine."""
        import ccxt

        self._load()
        if not self._isolated:
            with contextlib.suppress(ccxt.BaseError):  # already isolated, or the account sets it per symbol
                self.ex.set_margin_mode("isolated", symbol)
            self._isolated = True
        try:
            self.ex.set_leverage(self.leverage, symbol)
        except ccxt.BaseError as exc:
            if "not modified" not in str(exc).lower() and "110043" not in str(exc):
                raise ExecutionError(f"leverage {self.leverage}x refused: {str(exc)[:120]}") from exc

    def buy(self, symbol: str, qty: Decimal, client_id: str) -> Fill:
        s = perp(symbol)
        self._prepare(s)
        o = self.ex.create_order(s, "market", self._open_side, self._amount(s, qty), None, {"orderLinkId": client_id})
        return self._wait_filled(str(o["id"]), s, "buy")

    def sell(self, symbol: str, qty: Decimal, client_id: str) -> Fill:
        s = perp(symbol)
        held = self.free(symbol)
        amount = self._amount(s, min(qty, held))
        if amount <= 0:
            raise ExecutionError(f"nothing to close: position {held}")
        o = self.ex.create_order(
            s, "market", self._close_side, amount, None, {"orderLinkId": client_id, "reduceOnly": True}
        )
        return self._wait_filled(str(o["id"]), s, "sell")

    def place_stop(self, symbol: str, qty: Decimal, trigger: Decimal) -> str:
        s = perp(symbol)
        self._load()
        o = self.ex.create_order(
            s,
            "market",
            self._close_side,
            self._amount(s, qty),
            None,
            {
                "triggerPrice": self.ex.price_to_precision(s, float(trigger)),
                "triggerDirection": "descending" if self.side == "long" else "ascending",
                "reduceOnly": True,
            },
        )
        return str(o["id"])

    def free(self, asset: str) -> Decimal:
        """Quote currency: free USDT. A coin or pair: the size of our open position in that direction."""
        if asset.upper() in ("USDT", "USDC"):
            return super().free(asset)
        symbol = asset if "/" in asset else f"{asset}/USDT"
        for p in self.ex.fetch_positions([perp(symbol)]):
            if p.get("side") == self.side:
                return _d(p.get("contracts"))
        return Decimal(0)

    def position(self, symbol: str) -> dict | None:
        """The exchange's view of the open position: size, entry, mark, liquidation, margin, unrealized result."""
        for p in self.ex.fetch_positions([perp(symbol)]):
            if p.get("side") == self.side and _d(p.get("contracts")) > 0:
                return {
                    "size": _d(p.get("contracts")),
                    "entry": _d(p.get("entryPrice")),
                    "mark": _d(p.get("markPrice")),
                    "liquidation": _d(p.get("liquidationPrice")),
                    "margin": _d(p.get("initialMargin") or p.get("collateral")),
                    "leverage": _d(p.get("leverage")),
                    "unrealized": _d(p.get("unrealizedPnl")),
                }
        return None

    def _fill(self, order: dict, symbol: str, side: str) -> Fill:
        return super()._fill(order, symbol.split(":")[0], side)  # fees are paid in USDT

    # the inherited lookups need the perpetual's symbol
    def find(self, symbol: str, client_id: str):
        return super().find(perp(symbol), client_id)

    def order_state(self, symbol: str, order_id: str) -> str:
        return super().order_state(perp(symbol), order_id)

    def stop_fill(self, symbol: str, order_id: str) -> Fill | None:
        return super().stop_fill(perp(symbol), order_id)

    def cancel_stop(self, symbol: str, order_id: str) -> None:
        super().cancel_stop(perp(symbol), order_id)
