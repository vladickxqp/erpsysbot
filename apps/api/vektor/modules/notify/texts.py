"""Telegram texts in the user's interface language (ru / de / en). Numbers come from stored positions only."""

import uuid
from decimal import Decimal

from sqlalchemy.orm import Session

T = {
    "ru": {
        "mode": {"paper": "Paper (симуляция)", "demo": "Демо-счёт Bybit", "live": "Реальный счёт"},
        "entry": "▲ Вход · {symbol}\n{mode}\nКуплено {qty} по {price}\nСтоп {stop} · Цель {take}\nРиск {risk} {cur} · {strategy}",
        "exit": "{mark} Выход · {symbol}: {reason}\nРезультат {pnl} {cur} ({r} R)\nЦена выхода {price}",
        "reason": {
            "market_started_trending": "рынок перешёл в тренд",
            "trend_broken": "тренд сломан",
            "trend_weakened": "тренд ослаб",
            "expansion_failed": "пробой не развился",
            "stop_loss": "стоп-лосс",
            "take_profit": "цель достигнута",
            "time_exit": "выход по времени",
            "emergency_exit": "экстренная остановка",
            "stop_order_failed": "биржа не приняла стоп",
            "trend_end": "тренд закончился",
            "strategy_exit": "сигнал стратегии на выход",
        },
        "status": {
            "RUNNING": "Бот запущен",
            "PAUSED": "Бот на паузе",
            "STOPPED": "Бот остановлен",
            "RISK_LOCKED": "Сработала защита",
        },
        "risk": "⚠ Защита: {what}",
        "riskWhat": {
            "daily_loss": "дневной лимит убытка",
            "drawdown": "максимальная просадка",
            "cooldown": "пауза после серии убытков",
            "manual": "ручная блокировка",
            "capital_floor": "капитал дошёл до нижней границы — всё закрыто, бот остановлен",
        },
        "error": "⚠ Ошибка: {msg}",
        "serverStop": "■ Сервер останавливается (перезапуск или выключение). Стоп-ордера на бирже остаются.",
        "backOnline": "▶ Сервер снова на связи. Перерыв {minutes} мин: {start} – {end} UTC. Бот продолжает работу.",
        "help": "Команды:\n/status — что делает бот\n/position — открытые позиции\n/today — итог дня\n/balance — капитал\n/signals — последние сигналы\n/pause — пауза\n/stop — экстренная остановка",
        "notLinked": "Чат не привязан. Открой VEKTOR → Настройки → Telegram и получи код.",
        "invalid": "Код неверный или истёк. Создай новый в VEKTOR → Настройки.",
        "linked": "Готово, чат привязан. Сюда будут приходить уведомления VEKTOR.\n\n{help}",
        "statusLine": "{state}\nРежим: {mode}\nСтратегии: {strategies}\nПары: {symbols}\nПроверка: {last}",
        "state": {
            "RUNNING": "▶ Работает",
            "PAUSED": "⏸ На паузе",
            "STOPPED": "■ Остановлен",
            "RISK_LOCKED": "⚠ Защита сработала",
            "ERROR": "⚠ Ошибка",
            "STARTING": "Запускается",
        },
        "never": "ещё не было",
        "balance": "Капитал {equity} {cur}\nСегодня {today} · всего {total} %\nПросадка {dd} % · сделок {trades}",
        "noPositions": "Открытых позиций нет.",
        "positionLine": "{symbol}: {qty} по {entry}\nСейчас {price} · {pnl} {cur}\nСтоп {stop} · Цель {take}",
        "today": "Итог дня: {pnl} {cur}\nСделок закрыто: {n} · в плюсе {wins}\nКапитал {equity} {cur}",
        "noSignals": "Сигналов пока не было.",
        "signalLine": "{time} · {symbol} · {strategy} · {status}",
        "signalStatus": {"open": "открыт", "hit_take": "цель", "hit_stop": "стоп", "expired": "истёк"},
        "paused": "Бот на паузе. Новые сделки не открываются.",
        "stopped": "Экстренная остановка: позиции закрыты, бот остановлен.",
        "report": "Итог дня ({mode})\nКапитал {equity} {cur} · сегодня {today}\nСделок {trades} · просадка {dd} %\nБот: {state}",
    },
    "de": {
        "mode": {"paper": "Paper (Simulation)", "demo": "Bybit-Demokonto", "live": "Echtes Konto"},
        "entry": "▲ Einstieg · {symbol}\n{mode}\nGekauft {qty} zu {price}\nStop {stop} · Ziel {take}\nRisiko {risk} {cur} · {strategy}",
        "exit": "{mark} Ausstieg · {symbol}: {reason}\nErgebnis {pnl} {cur} ({r} R)\nAusstiegskurs {price}",
        "reason": {
            "market_started_trending": "Markt geht in Trend über",
            "trend_broken": "Trend gebrochen",
            "trend_weakened": "Trend abgeschwächt",
            "expansion_failed": "Ausbruch nicht fortgesetzt",
            "stop_loss": "Stop-Loss",
            "take_profit": "Ziel erreicht",
            "time_exit": "Zeitausstieg",
            "emergency_exit": "Notstopp",
            "stop_order_failed": "Börse lehnte den Stop ab",
            "trend_end": "Trend beendet",
            "strategy_exit": "Ausstiegssignal der Strategie",
        },
        "status": {
            "RUNNING": "Bot gestartet",
            "PAUSED": "Bot pausiert",
            "STOPPED": "Bot gestoppt",
            "RISK_LOCKED": "Schutz ausgelöst",
        },
        "risk": "⚠ Schutz: {what}",
        "riskWhat": {
            "daily_loss": "Tagesverlustlimit",
            "drawdown": "maximaler Drawdown",
            "cooldown": "Pause nach Verlustserie",
            "manual": "manuelle Sperre",
            "capital_floor": "Kapital an der Untergrenze — alles geschlossen, Bot gestoppt",
        },
        "error": "⚠ Fehler: {msg}",
        "serverStop": "■ Server wird beendet (Neustart oder Abschaltung). Stop-Orders auf der Börse bleiben bestehen.",
        "backOnline": "▶ Server wieder erreichbar. Unterbrechung {minutes} min: {start} – {end} UTC. Der Bot arbeitet weiter.",
        "help": "Befehle:\n/status — was der Bot tut\n/position — offene Positionen\n/today — Tagesbilanz\n/balance — Kapital\n/signals — letzte Signale\n/pause — Pause\n/stop — Notstopp",
        "notLinked": "Dieser Chat ist nicht verknüpft. Öffne VEKTOR → Einstellungen → Telegram für einen Code.",
        "invalid": "Code ungültig oder abgelaufen. Erstelle einen neuen in VEKTOR → Einstellungen.",
        "linked": "Fertig, Chat verknüpft. Hier kommen die VEKTOR-Nachrichten an.\n\n{help}",
        "statusLine": "{state}\nModus: {mode}\nStrategien: {strategies}\nPaare: {symbols}\nGeprüft: {last}",
        "state": {
            "RUNNING": "▶ Läuft",
            "PAUSED": "⏸ Pausiert",
            "STOPPED": "■ Gestoppt",
            "RISK_LOCKED": "⚠ Schutz ausgelöst",
            "ERROR": "⚠ Fehler",
            "STARTING": "Startet",
        },
        "never": "noch nie",
        "balance": "Kapital {equity} {cur}\nHeute {today} · gesamt {total} %\nDrawdown {dd} % · Trades {trades}",
        "noPositions": "Keine offenen Positionen.",
        "positionLine": "{symbol}: {qty} zu {entry}\nJetzt {price} · {pnl} {cur}\nStop {stop} · Ziel {take}",
        "today": "Tagesbilanz: {pnl} {cur}\nGeschlossene Trades: {n} · im Plus {wins}\nKapital {equity} {cur}",
        "noSignals": "Noch keine Signale.",
        "signalLine": "{time} · {symbol} · {strategy} · {status}",
        "signalStatus": {"open": "offen", "hit_take": "Ziel", "hit_stop": "Stop", "expired": "abgelaufen"},
        "paused": "Bot pausiert. Es werden keine neuen Trades eröffnet.",
        "stopped": "Notstopp: Positionen geschlossen, Bot gestoppt.",
        "report": "Tagesbilanz ({mode})\nKapital {equity} {cur} · heute {today}\nTrades {trades} · Drawdown {dd} %\nBot: {state}",
    },
    "en": {
        "mode": {"paper": "Paper (simulation)", "demo": "Bybit demo account", "live": "Real account"},
        "entry": "▲ Entry · {symbol}\n{mode}\nBought {qty} at {price}\nStop {stop} · Target {take}\nRisk {risk} {cur} · {strategy}",
        "exit": "{mark} Exit · {symbol}: {reason}\nResult {pnl} {cur} ({r} R)\nExit price {price}",
        "reason": {
            "market_started_trending": "market started trending",
            "trend_broken": "trend broken",
            "trend_weakened": "trend weakened",
            "expansion_failed": "breakout did not follow through",
            "stop_loss": "stop loss",
            "take_profit": "target reached",
            "time_exit": "time exit",
            "emergency_exit": "emergency stop",
            "stop_order_failed": "exchange refused the stop",
            "trend_end": "trend ended",
            "strategy_exit": "strategy exit signal",
        },
        "status": {
            "RUNNING": "Bot started",
            "PAUSED": "Bot paused",
            "STOPPED": "Bot stopped",
            "RISK_LOCKED": "Protection triggered",
        },
        "risk": "⚠ Protection: {what}",
        "riskWhat": {
            "daily_loss": "daily loss limit",
            "drawdown": "maximum drawdown",
            "cooldown": "pause after a losing streak",
            "manual": "manual lock",
            "capital_floor": "capital reached its floor — everything closed, bot stopped",
        },
        "error": "⚠ Error: {msg}",
        "serverStop": "■ Server is stopping (restart or shutdown). Stop orders on the exchange stay in place.",
        "backOnline": "▶ Server back online. Gap {minutes} min: {start} – {end} UTC. The bot carries on.",
        "help": "Commands:\n/status — what the bot is doing\n/position — open positions\n/today — today's result\n/balance — capital\n/signals — latest signals\n/pause — pause\n/stop — emergency stop",
        "notLinked": "This chat is not linked. Open VEKTOR → Settings → Telegram to get a code.",
        "invalid": "Code invalid or expired. Create a new one in VEKTOR → Settings.",
        "linked": "Done, chat linked. VEKTOR notifications will arrive here.\n\n{help}",
        "statusLine": "{state}\nMode: {mode}\nStrategies: {strategies}\nPairs: {symbols}\nChecked: {last}",
        "state": {
            "RUNNING": "▶ Running",
            "PAUSED": "⏸ Paused",
            "STOPPED": "■ Stopped",
            "RISK_LOCKED": "⚠ Protection triggered",
            "ERROR": "⚠ Error",
            "STARTING": "Starting",
        },
        "never": "never",
        "balance": "Capital {equity} {cur}\nToday {today} · total {total} %\nDrawdown {dd} % · trades {trades}",
        "noPositions": "No open positions.",
        "positionLine": "{symbol}: {qty} at {entry}\nNow {price} · {pnl} {cur}\nStop {stop} · Target {take}",
        "today": "Today: {pnl} {cur}\nTrades closed: {n} · winners {wins}\nCapital {equity} {cur}",
        "noSignals": "No signals yet.",
        "signalLine": "{time} · {symbol} · {strategy} · {status}",
        "signalStatus": {"open": "open", "hit_take": "target", "hit_stop": "stop", "expired": "expired"},
        "paused": "Bot paused. No new trades are opened.",
        "stopped": "Emergency stop: positions closed, bot stopped.",
        "report": "Daily report ({mode})\nCapital {equity} {cur} · today {today}\nTrades {trades} · drawdown {dd} %\nBot: {state}",
    },
}

STRATEGY_NAMES = {
    "trend_pullback": "Trend Pullback",
    "breakout": "Breakout",
    "mean_reversion": "Mean Reversion",
    "trend_momentum": "Trend Momentum",
    "volatility_breakout": "Volatility Breakout",
}


def locale(db: Session, owner_id: uuid.UUID | None) -> str:
    if owner_id is None:
        return "en"
    from vektor.modules.identity.models import UserProfile

    profile = db.get(UserProfile, owner_id)
    return profile.interface_locale if profile and profile.interface_locale in T else "en"


def p(value, digits: int = 2) -> str:
    """Plain number: trailing zeros removed for prices, fixed decimals for money."""
    d = Decimal(str(value))
    return f"{d:.{digits}f}"


def price(value) -> str:
    d = Decimal(str(value)).normalize()
    return f"{d:f}" if abs(d) >= 1 else f"{d:.6g}"


def signed(value, digits: int = 2) -> str:
    d = Decimal(str(value))
    return f"{'+' if d > 0 else ''}{d:.{digits}f}"


def entry(pos, loc: str, cur: str = "USDT") -> str:
    t = T[loc]
    return t["entry"].format(
        symbol=pos.symbol,
        mode=t["mode"].get(pos.mode, pos.mode),
        qty=price(pos.qty),
        price=price(pos.entry_price),
        stop=price(pos.stop),
        take=price(pos.take),
        risk=p(pos.initial_risk),
        cur=cur,
        strategy=STRATEGY_NAMES.get(pos.strategy_id, pos.strategy_id),
    )


def exit_(pos, loc: str, cur: str = "USDT") -> str:
    t = T[loc]
    pnl = pos.pnl or Decimal(0)
    r = pnl / pos.initial_risk if pos.initial_risk else Decimal(0)
    return t["exit"].format(
        mark="▲" if pnl > 0 else "▼" if pnl < 0 else "●",
        symbol=pos.symbol,
        reason=t["reason"].get(pos.exit_reason, pos.exit_reason),
        pnl=signed(pnl),
        cur=cur,
        r=signed(r, 1),
        price=price(pos.exit_price),
    )
