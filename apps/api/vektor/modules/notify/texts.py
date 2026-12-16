"""Telegram texts in the user's interface language (ru / de / en), written as Telegram HTML.

Every message has the same shape: an emoji and a bold title, an italic line for context, then a monospace card
whose labels and values line up. Numbers come from stored positions only; every value is escaped.
"""

import html
import uuid
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

D = Decimal
CUR = "USDT"

T = {
    "ru": {
        "mode": {"paper": "Paper (симуляция)", "demo": "Демо-счёт Bybit", "live": "Реальный счёт"},
        "reason": {
            "market_started_trending": "рынок перешёл в тренд",
            "trend_broken": "тренд сломан",
            "trend_weakened": "тренд ослаб",
            "expansion_failed": "пробой не развился",
            "stop_loss": "сработал стоп",
            "take_profit": "цель достигнута",
            "time_exit": "выход по времени",
            "emergency_exit": "экстренная остановка",
            "manual_exit": "закрыта тобой вручную",
            "stop_order_failed": "биржа не приняла стоп",
            "trend_end": "тренд закончился",
            "strategy_exit": "сигнал стратегии на выход",
            "closed_outside": "монеты проданы вне бота",
            "test_done": "проверка завершена",
        },
        "status": {
            "RUNNING": "Бот запущен",
            "PAUSED": "Бот на паузе",
            "STOPPED": "Бот остановлен",
            "RISK_LOCKED": "Сработала защита",
        },
        "statusNote": {
            "RUNNING": "Ищет сигналы и открывает сделки по правилам риска.",
            "PAUSED": "Новые сделки не открываются, открытые позиции под защитой.",
            "STOPPED": "Новые сделки не открываются, открытые позиции под защитой.",
            "RISK_LOCKED": "Новые сделки не открываются до снятия защиты.",
        },
        "state": {
            "RUNNING": "работает",
            "PAUSED": "на паузе",
            "STOPPED": "остановлен",
            "RISK_LOCKED": "защита",
            "ERROR": "ошибка",
            "STARTING": "запускается",
        },
        "riskWhat": {
            "daily_loss": "достигнут дневной лимит убытка",
            "weekly_loss": "достигнут недельный лимит убытка",
            "drawdown": "достигнута максимальная просадка",
            "cooldown": "пауза после серии убытков",
            "manual": "ручная блокировка",
            "capital_floor": "капитал дошёл до нижней границы — всё закрыто, бот остановлен",
        },
        "signalStatus": {
            "open": "открыт",
            "hit_take": "дошёл до цели",
            "hit_stop": "дошёл до стопа",
            "expired": "истёк",
        },
        "l": {
            "price": "Цена",
            "qty": "Объём",
            "stop": "Стоп",
            "take": "Цель",
            "risk": "Риск",
            "entry": "Вход",
            "exit": "Выход",
            "held": "В сделке",
            "capital": "Капитал",
            "ret": "Доходность",
            "profit": "Прибыль",
            "dd": "Просадка",
            "trades": "Сделок",
            "wins": "В плюсе",
            "pf": "Profit factor",
            "avgwin": "Средний +",
            "avgloss": "Средний −",
            "best": "Лучшая",
            "worst": "Худшая",
            "today": "Сегодня",
            "week": "Неделя",
            "month": "Месяц",
            "now": "Сейчас",
            "result": "Результат",
            "mode": "Режим",
            "strategies": "Стратегии",
            "pairs": "Пары",
            "checked": "Проверка",
            "free": "Свободно",
            "positions": "Позиций",
            "closed": "Закрыто",
        },
        "buy": "Покупка",
        "profit": "Прибыль",
        "loss": "Убыток",
        "flat": "Без изменений",
        "stats": "Статистика",
        "today": "Итог дня",
        "positions": "Открытые позиции",
        "signals": "Последние сигналы",
        "protection": "Защита сработала",
        "error": "Сбой",
        "modeChanged": "Режим изменён",
        "botState": "Бот",
        "balance": "Капитал",
        "curve": "Капитал по сделкам",
        "serverStop": "Сервер останавливается",
        "serverStopText": "Перезапуск или выключение. Стоп-ордера на бирже остаются.",
        "backOnline": "Сервер снова на связи",
        "backOnlineText": "Перерыв {minutes} мин · {start} – {end} UTC\nБот продолжает работу.",
        "publicDown": "Сайт недоступен из интернета",
        "publicDownText": "С {start} UTC сайт не открывается снаружи (туннель или интернет ноутбука). Бот внутри продолжает работать, стопы лежат на бирже.",
        "publicUp": "Сайт снова доступен",
        "publicUpText": "Перерыв {minutes} мин · {start} – {end} UTC",
        "never": "ещё не было",
        "noPositions": "Открытых позиций нет.",
        "noSignals": "Сигналов пока не было.",
        "noTrades": "Закрытых сделок пока нет.",
        "dur": ("д", "ч", "мин"),
        "paused": "Бот на паузе. Новые сделки не открываются, открытые позиции под защитой.",
        "stopped": "Экстренная остановка: позиции закрыты, бот остановлен.",
        "notLinked": "Чат не привязан. Открой VEKTOR → Настройки → Telegram и получи код.",
        "invalid": "Код неверный или истёк. Создай новый в VEKTOR → Настройки → Telegram.",
        "linked": "Готово, чат привязан. Сюда будут приходить сделки, итоги дня и предупреждения.",
        "help": (
            "/status — что делает бот\n/position — открытые позиции\n/stats — статистика\n/today — итог дня\n"
            "/balance — капитал\n/signals — последние сигналы\n/pause — пауза (позиции остаются под защитой)\n"
            "/stop — экстренная остановка: продать всё\n\nКнопки внизу делают то же в одно касание."
        ),
        "helpTitle": "Команды",
        "testTrade": "Проверочная сделка",
        "research": "Исследование стратегий",
        "researchSub": "{n} комбинаций · 4 года данных",
        "researchTop": "Лучшие по оценке",
        "researchChanges": "Изменения статуса",
        "researchNote": "Настройки бота не менялись.",
        "discovery": "Поиск настроек",
        "discoverySub": "{n} вариантов · выбор только по истории",
        "discoveryCandidates": "Кандидаты",
        "discoveryNone": "Кандидатов нет: ни один вариант не прошёл проверку на новых данных.",
        "discoveryNote": "Торговля не менялась. Кандидат — это предложение.",
        "buttons": {
            "stats": "📊 Статистика",
            "live": "⚙️ Live",
            "position": "💼 Позиции",
            "today": "📅 Сегодня",
            "status": "🤖 Статус",
            "signals": "📡 Сигналы",
            "help": "❓ Помощь",
        },
    },
    "de": {
        "mode": {"paper": "Paper (Simulation)", "demo": "Bybit-Demokonto", "live": "Echtes Konto"},
        "reason": {
            "market_started_trending": "Markt geht in Trend über",
            "trend_broken": "Trend gebrochen",
            "trend_weakened": "Trend abgeschwächt",
            "expansion_failed": "Ausbruch nicht fortgesetzt",
            "stop_loss": "Stop ausgelöst",
            "take_profit": "Ziel erreicht",
            "time_exit": "Zeitausstieg",
            "emergency_exit": "Notstopp",
            "manual_exit": "von dir von Hand geschlossen",
            "stop_order_failed": "Börse lehnte den Stop ab",
            "trend_end": "Trend beendet",
            "strategy_exit": "Ausstiegssignal der Strategie",
            "closed_outside": "außerhalb des Bots verkauft",
            "test_done": "Test beendet",
        },
        "status": {
            "RUNNING": "Bot gestartet",
            "PAUSED": "Bot pausiert",
            "STOPPED": "Bot gestoppt",
            "RISK_LOCKED": "Schutz ausgelöst",
        },
        "statusNote": {
            "RUNNING": "Sucht Signale und handelt nach den Risikoregeln.",
            "PAUSED": "Keine neuen Trades, offene Positionen bleiben geschützt.",
            "STOPPED": "Keine neuen Trades, offene Positionen bleiben geschützt.",
            "RISK_LOCKED": "Keine neuen Trades, bis der Schutz aufgehoben ist.",
        },
        "state": {
            "RUNNING": "läuft",
            "PAUSED": "pausiert",
            "STOPPED": "gestoppt",
            "RISK_LOCKED": "Schutz",
            "ERROR": "Fehler",
            "STARTING": "startet",
        },
        "riskWhat": {
            "daily_loss": "Tagesverlustlimit erreicht",
            "weekly_loss": "Wochenverlustlimit erreicht",
            "drawdown": "maximaler Drawdown erreicht",
            "cooldown": "Pause nach Verlustserie",
            "manual": "manuelle Sperre",
            "capital_floor": "Kapital an der Untergrenze — alles geschlossen, Bot gestoppt",
        },
        "signalStatus": {
            "open": "offen",
            "hit_take": "Ziel erreicht",
            "hit_stop": "Stop erreicht",
            "expired": "abgelaufen",
        },
        "l": {
            "price": "Kurs",
            "qty": "Menge",
            "stop": "Stop",
            "take": "Ziel",
            "risk": "Risiko",
            "entry": "Einstieg",
            "exit": "Ausstieg",
            "held": "Dauer",
            "capital": "Kapital",
            "ret": "Rendite",
            "profit": "Gewinn",
            "dd": "Drawdown",
            "trades": "Trades",
            "wins": "Im Plus",
            "pf": "Profit-Faktor",
            "avgwin": "Schnitt +",
            "avgloss": "Schnitt −",
            "best": "Bester",
            "worst": "Schlechtester",
            "today": "Heute",
            "week": "Woche",
            "month": "Monat",
            "now": "Jetzt",
            "result": "Ergebnis",
            "mode": "Modus",
            "strategies": "Strategien",
            "pairs": "Paare",
            "checked": "Geprüft",
            "free": "Frei",
            "positions": "Positionen",
            "closed": "Geschlossen",
        },
        "buy": "Kauf",
        "profit": "Gewinn",
        "loss": "Verlust",
        "flat": "Unverändert",
        "stats": "Statistik",
        "today": "Tagesbilanz",
        "positions": "Offene Positionen",
        "signals": "Letzte Signale",
        "protection": "Schutz ausgelöst",
        "error": "Störung",
        "modeChanged": "Modus geändert",
        "botState": "Bot",
        "balance": "Kapital",
        "curve": "Kapital je Trade",
        "serverStop": "Server wird beendet",
        "serverStopText": "Neustart oder Abschaltung. Stop-Orders auf der Börse bleiben bestehen.",
        "backOnline": "Server wieder erreichbar",
        "backOnlineText": "Unterbrechung {minutes} min · {start} – {end} UTC\nDer Bot arbeitet weiter.",
        "publicDown": "Website von außen nicht erreichbar",
        "publicDownText": "Seit {start} UTC öffnet sich die Website von außen nicht (Tunnel oder Internet des Laptops). Der Bot arbeitet intern weiter, die Stops liegen an der Börse.",
        "publicUp": "Website wieder erreichbar",
        "publicUpText": "Unterbrechung {minutes} min · {start} – {end} UTC",
        "never": "noch nie",
        "noPositions": "Keine offenen Positionen.",
        "noSignals": "Noch keine Signale.",
        "noTrades": "Noch keine abgeschlossenen Trades.",
        "dur": ("T", "h", "min"),
        "paused": "Bot pausiert. Keine neuen Trades, offene Positionen bleiben geschützt.",
        "stopped": "Notstopp: Positionen geschlossen, Bot gestoppt.",
        "notLinked": "Dieser Chat ist nicht verknüpft. Öffne VEKTOR → Einstellungen → Telegram für einen Code.",
        "invalid": "Code ungültig oder abgelaufen. Erstelle einen neuen in VEKTOR → Einstellungen → Telegram.",
        "linked": "Fertig, Chat verknüpft. Hier kommen Trades, Tagesbilanzen und Warnungen an.",
        "help": (
            "/status — was der Bot tut\n/position — offene Positionen\n/stats — Statistik\n/today — Tagesbilanz\n"
            "/balance — Kapital\n/signals — letzte Signale\n/pause — Pause (Positionen bleiben geschützt)\n"
            "/stop — Notstopp: alles verkaufen\n\nDie Knöpfe unten tun dasselbe mit einem Tipp."
        ),
        "helpTitle": "Befehle",
        "testTrade": "Testtrade",
        "research": "Strategie-Forschung",
        "researchSub": "{n} Kombinationen · 4 Jahre Daten",
        "researchTop": "Beste nach Bewertung",
        "researchChanges": "Status geändert",
        "researchNote": "Die Bot-Einstellungen wurden nicht geändert.",
        "discovery": "Suche nach Einstellungen",
        "discoverySub": "{n} Varianten · Auswahl nur auf der Historie",
        "discoveryCandidates": "Kandidaten",
        "discoveryNone": "Keine Kandidaten: keine Variante hat die Prüfung auf neuen Daten bestanden.",
        "discoveryNote": "Der Handel wurde nicht geändert. Ein Kandidat ist ein Vorschlag.",
        "buttons": {
            "stats": "📊 Statistik",
            "live": "⚙️ Live",
            "position": "💼 Positionen",
            "today": "📅 Heute",
            "status": "🤖 Status",
            "signals": "📡 Signale",
            "help": "❓ Hilfe",
        },
    },
    "en": {
        "mode": {"paper": "Paper (simulation)", "demo": "Bybit demo account", "live": "Real account"},
        "reason": {
            "market_started_trending": "market started trending",
            "trend_broken": "trend broken",
            "trend_weakened": "trend weakened",
            "expansion_failed": "breakout did not follow through",
            "stop_loss": "stop hit",
            "take_profit": "target reached",
            "time_exit": "time exit",
            "emergency_exit": "emergency stop",
            "manual_exit": "closed by you by hand",
            "stop_order_failed": "exchange refused the stop",
            "trend_end": "trend ended",
            "strategy_exit": "strategy exit signal",
            "closed_outside": "sold outside the bot",
            "test_done": "check finished",
        },
        "status": {
            "RUNNING": "Bot started",
            "PAUSED": "Bot paused",
            "STOPPED": "Bot stopped",
            "RISK_LOCKED": "Protection triggered",
        },
        "statusNote": {
            "RUNNING": "Looks for signals and trades within the risk rules.",
            "PAUSED": "No new trades; open positions stay protected.",
            "STOPPED": "No new trades; open positions stay protected.",
            "RISK_LOCKED": "No new trades until the protection is lifted.",
        },
        "state": {
            "RUNNING": "running",
            "PAUSED": "paused",
            "STOPPED": "stopped",
            "RISK_LOCKED": "protection",
            "ERROR": "error",
            "STARTING": "starting",
        },
        "riskWhat": {
            "daily_loss": "daily loss limit reached",
            "weekly_loss": "weekly loss limit reached",
            "drawdown": "maximum drawdown reached",
            "cooldown": "pause after a losing streak",
            "manual": "manual lock",
            "capital_floor": "capital reached its floor — everything closed, bot stopped",
        },
        "signalStatus": {
            "open": "open",
            "hit_take": "reached target",
            "hit_stop": "reached stop",
            "expired": "expired",
        },
        "l": {
            "price": "Price",
            "qty": "Amount",
            "stop": "Stop",
            "take": "Target",
            "risk": "Risk",
            "entry": "Entry",
            "exit": "Exit",
            "held": "Held",
            "capital": "Capital",
            "ret": "Return",
            "profit": "Profit",
            "dd": "Drawdown",
            "trades": "Trades",
            "wins": "Winners",
            "pf": "Profit factor",
            "avgwin": "Avg win",
            "avgloss": "Avg loss",
            "best": "Best",
            "worst": "Worst",
            "today": "Today",
            "week": "Week",
            "month": "Month",
            "now": "Now",
            "result": "Result",
            "mode": "Mode",
            "strategies": "Strategies",
            "pairs": "Pairs",
            "checked": "Checked",
            "free": "Free",
            "positions": "Positions",
            "closed": "Closed",
        },
        "buy": "Buy",
        "profit": "Profit",
        "loss": "Loss",
        "flat": "Break-even",
        "stats": "Statistics",
        "today": "Today",
        "positions": "Open positions",
        "signals": "Latest signals",
        "protection": "Protection triggered",
        "error": "Error",
        "modeChanged": "Mode changed",
        "botState": "Bot",
        "balance": "Capital",
        "curve": "Capital per trade",
        "serverStop": "Server is stopping",
        "serverStopText": "Restart or shutdown. Stop orders on the exchange stay in place.",
        "backOnline": "Server back online",
        "backOnlineText": "Gap {minutes} min · {start} – {end} UTC\nThe bot carries on.",
        "publicDown": "Website not reachable from the internet",
        "publicDownText": "Since {start} UTC the website does not open from outside (tunnel or the laptop's internet). The bot keeps working inside, the stops rest on the exchange.",
        "publicUp": "Website reachable again",
        "publicUpText": "Break {minutes} min · {start} – {end} UTC",
        "never": "never",
        "noPositions": "No open positions.",
        "noSignals": "No signals yet.",
        "noTrades": "No closed trades yet.",
        "dur": ("d", "h", "min"),
        "paused": "Bot paused. No new trades; open positions stay protected.",
        "stopped": "Emergency stop: positions closed, bot stopped.",
        "notLinked": "This chat is not linked. Open VEKTOR → Settings → Telegram to get a code.",
        "invalid": "Code invalid or expired. Create a new one in VEKTOR → Settings → Telegram.",
        "linked": "Done, chat linked. Trades, daily reports and warnings will arrive here.",
        "help": (
            "/status — what the bot is doing\n/position — open positions\n/stats — statistics\n/today — today\n"
            "/balance — capital\n/signals — latest signals\n/pause — pause (positions stay protected)\n"
            "/stop — emergency stop: sell everything\n\nThe buttons below do the same with one tap."
        ),
        "helpTitle": "Commands",
        "testTrade": "Check trade",
        "research": "Strategy research",
        "researchSub": "{n} combinations · 4 years of data",
        "researchTop": "Best by score",
        "researchChanges": "Status changes",
        "researchNote": "The bot settings were not changed.",
        "discovery": "Search for settings",
        "discoverySub": "{n} variants · chosen on history only",
        "discoveryCandidates": "Candidates",
        "discoveryNone": "No candidates: no variant passed the check on unseen data.",
        "discoveryNote": "Trading was not changed. A candidate is a proposal.",
        "buttons": {
            "stats": "📊 Statistics",
            "live": "⚙️ Live",
            "position": "💼 Positions",
            "today": "📅 Today",
            "status": "🤖 Status",
            "signals": "📡 Signals",
            "help": "❓ Help",
        },
    },
}

STRATEGY_NAMES = {
    "trend_pullback": "Trend Pullback",
    "breakout": "Breakout",
    "mean_reversion": "Mean Reversion",
    "trend_momentum": "Trend Momentum",
    "volatility_breakout": "Volatility Breakout",
    "donchian_trend": "Donchian Trend",
    "donchian_slow": "Donchian Slow",
}
STATUS_ICON = {"RUNNING": "▶️", "PAUSED": "⏸", "STOPPED": "⏹", "RISK_LOCKED": "🛡", "ERROR": "⛔", "STARTING": "⏳"}
SIGNAL_ICON = {"open": "⏳", "hit_take": "🎯", "hit_stop": "🛑", "expired": "⌛"}
BUTTON_ROWS = (("stats", "position"), ("today", "status"), ("signals", "help"))
ADMIN_ROW = (("live",),)  # only the administrator gets this button


def locale(db: Session, owner_id: uuid.UUID | None) -> str:
    if owner_id is None:
        return "en"
    from vektor.modules.identity.models import UserProfile

    profile = db.get(UserProfile, owner_id)
    return profile.interface_locale if profile and profile.interface_locale in T else "en"


# --- small formatting helpers -------------------------------------------------------------------------------


def esc(value) -> str:
    return html.escape(str(value), quote=False)


def p(value, digits: int = 2) -> str:
    """Money with fixed decimals."""
    return f"{D(str(value)):.{digits}f}"


def price(value) -> str:
    """Prices and amounts without trailing zeros."""
    d = D(str(value)).normalize()
    return f"{d:f}" if abs(d) >= 1 else f"{d:.6g}"


def signed(value, digits: int = 2) -> str:
    d = D(str(value))
    if d == 0:
        return f"{D(0):.{digits}f}"
    return f"{'+' if d > 0 else '−'}{abs(d):.{digits}f}"


def change(new, old) -> str:
    """Percent change from old to new, signed."""
    old = D(str(old))
    return f"{signed((D(str(new)) / old - 1) * 100, 1)} %" if old else ""


def duration(delta: timedelta, loc: str) -> str:
    d, h, m = T[loc]["dur"]
    minutes = int(delta.total_seconds() // 60)
    days, rest = divmod(minutes, 1440)
    hours, mins = divmod(rest, 60)
    if days:
        return f"{days} {d} {hours} {h}"
    return f"{hours} {h} {mins} {m}" if hours else f"{mins} {m}"


def card(rows) -> str:
    """A monospace block: labels padded so the values form one column. `None` draws a thin rule."""
    rows = list(rows)
    width = max((len(r[0]) for r in rows if r), default=0) + 2
    lines = []
    for r in rows:
        if r is None:
            lines.append("─" * (width + 12))
        else:
            lines.append(f"{r[0]:<{width}}{r[1]}")
    return "<pre>" + esc("\n".join(lines)) + "</pre>"


def head(icon: str, title: str, sub: str | None = None) -> str:
    out = f"{icon} <b>{esc(title)}</b>"
    return out + (f"\n<i>{esc(sub)}</i>" if sub else "")


def spark(values) -> str:
    """Unicode sparkline of a series (capital after each trade)."""
    vals = [float(v) for v in values]
    if len(vals) < 2:
        return ""
    lo, hi = min(vals), max(vals)
    blocks = "▁▂▃▄▅▆▇█"
    if hi == lo:
        return "▄" * len(vals)
    return "".join(blocks[round((v - lo) / (hi - lo) * 7)] for v in vals)


def strategy(sid: str, loc: str = "en") -> str:
    if sid == "test":
        return T[loc]["testTrade"]
    if sid.endswith(".short"):
        return f"{STRATEGY_NAMES.get(sid[:-6], sid[:-6])} · Short"
    return STRATEGY_NAMES.get(sid, sid)


# --- trade events -------------------------------------------------------------------------------------------


def entry(pos, loc: str, cur: str = CUR) -> str:
    t, lab = T[loc], T[loc]["l"]
    base = pos.symbol.split("/")[0]
    body = card(
        [
            (lab["price"], price(pos.entry_price)),
            (lab["qty"], f"{price(pos.qty)} {base}"),
            (lab["stop"], f"{price(pos.stop)}  {change(pos.stop, pos.entry_price)}"),
            (lab["take"], f"{price(pos.take)}  {change(pos.take, pos.entry_price)}"),
            (lab["risk"], f"{p(pos.initial_risk)} {cur}"),
        ]
    )
    sub = f"{t['mode'].get(pos.mode, pos.mode)} · {strategy(pos.strategy_id, loc)}"
    title = f"{t['buy']} · {pos.symbol}"
    return f"{head('🟢', title, sub)}\n{body}"


def exit_(pos, loc: str, cur: str = CUR, capital=None) -> str:
    t, lab = T[loc], T[loc]["l"]
    pnl = pos.pnl or D(0)
    r = pnl / pos.initial_risk if pos.initial_risk else D(0)
    icon, word = ("✅", t["profit"]) if pnl > 0 else ("🔻", t["loss"]) if pnl < 0 else ("⚪", t["flat"])
    rows = [
        (lab["entry"], price(pos.entry_price)),
        (lab["exit"], f"{price(pos.exit_price)}  {change(pos.exit_price, pos.entry_price)}"),
    ]
    opened, closed = getattr(pos, "opened_at", None), getattr(pos, "closed_at", None)
    if isinstance(opened, datetime) and isinstance(closed, datetime):
        rows.append((lab["held"], duration(closed - opened, loc)))
    if capital is not None:
        rows.append((lab["capital"], f"{p(capital)} {cur}"))
    reason = t["reason"].get(pos.exit_reason, pos.exit_reason)
    title = f"{word} {signed(pnl)} {cur} · {pos.symbol}"
    return f"{head(icon, title, f'{reason} · {signed(r, 1)} R')}\n{card(rows)}"


def status_msg(loc: str, status: str, mode: str | None = None) -> str:
    t = T[loc]
    sub = t["statusNote"].get(status)
    if mode:
        sub = f"{t['mode'].get(mode, mode)} · {sub}" if sub else t["mode"].get(mode, mode)
    return head(STATUS_ICON.get(status, "•"), t["status"].get(status, status), sub)


def mode_msg(loc: str, mode: str) -> str:
    t = T[loc]
    return head("🔁", t["modeChanged"], t["mode"].get(mode, mode))


def risk_msg(loc: str, lock: str) -> str:
    t = T[loc]
    return head("🛡", t["protection"], t["riskWhat"].get(lock, lock))


def error_msg(loc: str, message: str) -> str:
    return f"{head('⛔', T[loc]['error'])}\n<code>{esc(message)}</code>"


def server_stop(loc: str) -> str:
    t = T[loc]
    return head("⏹", t["serverStop"], t["serverStopText"])


def back_online(loc: str, minutes: int, start: str, end: str) -> str:
    t = T[loc]
    return head("🔌", t["backOnline"], t["backOnlineText"].format(minutes=minutes, start=start, end=end))


def public_down(loc: str, start: str) -> str:
    t = T[loc]
    return head("🌐", t["publicDown"], t["publicDownText"].format(start=start))


def public_up(loc: str, minutes: int, start: str, end: str) -> str:
    t = T[loc]
    return head("🌐", t["publicUp"], t["publicUpText"].format(minutes=minutes, start=start, end=end))


# --- replies to commands ------------------------------------------------------------------------------------


def plain(loc: str, key: str, icon: str = "") -> str:
    return f"{icon} {esc(T[loc][key])}".strip()


def help_msg(loc: str) -> str:
    t = T[loc]
    return f"{head('🧭', 'VEKTOR · ' + t['helpTitle'])}\n\n{esc(t['help'])}"


def linked(loc: str) -> str:
    return f"{head('✅', T[loc]['linked'])}\n\n{help_msg(loc)}"


def status_card(loc: str, bot, last: datetime | None) -> str:
    t, lab = T[loc], T[loc]["l"]
    rows = [
        (lab["mode"], t["mode"].get(bot.mode, bot.mode)),
        (lab["strategies"], ", ".join(strategy(s, loc) for s in bot.strategies)),
        (lab["pairs"], ", ".join(bot.symbols)),
        (lab["checked"], last.strftime("%d.%m %H:%M UTC") if last else t["never"]),
    ]
    title = f"{t['botState']}: {t['state'].get(bot.status, bot.status)}"
    return f"{head(STATUS_ICON.get(bot.status, '🤖'), title, t['statusNote'].get(bot.status))}\n{card(rows)}"


def balance_card(loc: str, s: dict) -> str:
    t, lab = T[loc], T[loc]["l"]
    cur = s["currency"]
    rows = [
        (lab["capital"], f"{p(s['equity'])} {cur}"),
        (lab["free"], f"{p(s['cash'])} {cur}"),
        (lab["today"], f"{signed(s['pnl_today'])} {cur}"),
        (lab["ret"], f"{signed(s['return_pct'])} %"),
        (lab["dd"], f"{p(s['drawdown_pct'])} %"),
    ]
    return f"{head('💰', t['balance'], t['mode'].get(s['mode'], s['mode']))}\n{card(rows)}"


def position_card(loc: str, pos, now_price, cur: str = CUR) -> str:
    lab = T[loc]["l"]
    pnl = (D(str(now_price)) - pos.entry_price) * pos.qty - pos.entry_fee
    icon = "🟢" if pnl > 0 else "🔴" if pnl < 0 else "⚪"
    rows = [
        (lab["entry"], price(pos.entry_price)),
        (lab["now"], f"{price(now_price)}  {change(now_price, pos.entry_price)}"),
        (lab["result"], f"{signed(pnl)} {cur}"),
        (lab["stop"], price(pos.stop)),
        (lab["take"], price(pos.take)),
        (lab["qty"], price(pos.qty)),
    ]
    title = f"{pos.symbol} · {strategy(pos.strategy_id, loc)}"
    return f"{head(icon, title)}\n{card(rows)}"


def positions_msg(loc: str, cards: list[str]) -> str:
    if not cards:
        return plain(loc, "noPositions", "💼")
    return f"{head('💼', T[loc]['positions'])}\n\n" + "\n\n".join(cards)


def today_card(loc: str, pnl, n: int, wins: int, equity, cur: str = CUR) -> str:
    t, lab = T[loc], T[loc]["l"]
    rows = [
        (lab["result"], f"{signed(pnl)} {cur}"),
        (lab["closed"], f"{n} · {lab['wins'].lower()} {wins}"),
        (lab["capital"], f"{p(equity)} {cur}"),
    ]
    return f"{head('📅', t['today'])}\n{card(rows)}"


def signals_msg(loc: str, rows) -> str:
    t = T[loc]
    if not rows:
        return plain(loc, "noSignals", "📡")
    lines = [
        f"{SIGNAL_ICON.get(r.status, '•')} <code>{r.candle_time:%d.%m %H:%M}</code> <b>{esc(r.symbol)}</b> · "
        f"{esc(strategy(r.strategy_id, loc))} · {esc(t['signalStatus'].get(r.status, r.status))}"
        for r in rows
    ]
    return f"{head('📡', t['signals'])}\n\n" + "\n".join(lines)


def stats_card(loc: str, s: dict, closed: list) -> str:
    """The same numbers as the website's dashboard, plus a sparkline of capital after each trade."""
    t, lab = T[loc], T[loc]["l"]
    cur = s["currency"]
    rows = [
        (lab["capital"], f"{p(s['equity'])} {cur}"),
        (lab["ret"], f"{signed(s['return_pct'])} %"),
        (lab["profit"], f"{signed(s['realized_pnl'])} {cur}"),
        (lab["dd"], f"{p(s['drawdown_pct'])} %"),
        (lab["week"], f"{signed(s['pnl_week'])} {cur}"),
        (lab["month"], f"{signed(s['pnl_month'])} {cur}"),
    ]
    out = f"{head('📊', t['stats'], t['mode'].get(s['mode'], s['mode']))}\n"
    if not closed:
        return out + card(rows) + f"\n<i>{esc(t['noTrades'])}</i>"
    pnls = [c.pnl or D(0) for c in closed]
    wins = sum(1 for x in pnls if x > 0)
    rows += [
        None,
        (lab["trades"], str(len(closed))),
        (lab["wins"], f"{wins}/{len(closed)} · {round(wins / len(closed) * 100)} %"),
        (lab["pf"], f"{s['profit_factor']:.2f}" if s.get("profit_factor") is not None else "—"),
        (lab["avgwin"], f"{signed(s['avg_win'])} {cur}" if s.get("avg_win") else "—"),
        (lab["avgloss"], f"{signed(s['avg_loss'])} {cur}" if s.get("avg_loss") else "—"),
        (lab["best"], f"{signed(max(pnls))} {cur}"),
        (lab["worst"], f"{signed(min(pnls))} {cur}"),
    ]
    out += card(rows)
    curve, level = [], D(str(s["initial_balance"]))
    for x in pnls[-30:]:
        level += x
        curve.append(level)
    line = spark([D(str(s["initial_balance"])), *curve])
    if line:
        out += f"\n{esc(t['curve'])}\n<code>{line}</code>"
    return out


def report(loc: str, s: dict, bot, n: int, wins: int, day: datetime) -> str:
    t, lab = T[loc], T[loc]["l"]
    cur = s["currency"]
    rows = [
        (lab["capital"], f"{p(s['equity'])} {cur}"),
        (lab["today"], f"{signed(s['pnl_today'])} {cur}"),
        (lab["closed"], f"{n} · {lab['wins'].lower()} {wins}"),
        (lab["positions"], str(s.get("open_positions", 0))),
        (lab["ret"], f"{signed(s['return_pct'])} %"),
        (lab["dd"], f"{p(s['drawdown_pct'])} %"),
    ]
    sub = f"{t['mode'].get(bot.mode, bot.mode)} · {t['botState'].lower()} {t['state'].get(bot.status, bot.status)}"
    title = f"{t['today']} · {day:%d.%m}"
    return f"{head('🗓', title, sub)}\n{card(rows)}"


def research_done(loc: str, rows: list, changes: list) -> str:
    """Summary of a research run: verdict counts, the best combinations and every verdict that changed."""
    t = T[loc]
    counts: dict[str, int] = {}
    for ev in rows:
        counts[ev.status] = counts.get(ev.status, 0) + 1

    def name(ev) -> str:
        return f"{strategy(ev.strategy_id, loc)} {ev.symbol.split('/')[0]}"

    out = [head("🔬", t["research"], t["researchSub"].format(n=len(rows)))]
    out.append(card([(k, str(counts[k])) for k in ("PASS", "WATCH", "REJECT", "ERROR") if k in counts]))
    best = sorted((ev for ev in rows if ev.status != "ERROR"), key=lambda ev: -ev.score)[:3]
    if best:
        out.append(esc(t["researchTop"]))
        out.append(card([(name(ev), f"{ev.score:.0f}  {ev.status}") for ev in best]))
    if changes:
        out.append(esc(t["researchChanges"]))
        out.append(card([(name(ev), f"{old} → {ev.status}") for ev, old in changes]))
    out.append(f"<i>{esc(t['researchNote'])}</i>")
    return "\n".join(out)


def discovery_done(loc: str, rows: list) -> str:
    """Summary of a search: how many settings were tried, how they ended and which became candidates."""
    t = T[loc]
    counts: dict[str, int] = {}
    for e in rows:
        counts[e.status] = counts.get(e.status, 0) + 1
    out = [head("🧪", t["discovery"], t["discoverySub"].format(n=len(rows)))]
    out.append(card([(k, str(v)) for k, v in sorted(counts.items())]))
    found = [e for e in rows if e.status == "CANDIDATE"]
    if found:
        out.append(esc(t["discoveryCandidates"]))
        for e in found:
            name = f"{strategy(e.strategy_id, loc)} {e.symbol.split('/')[0]}"
            changes = ", ".join(f"{k}={v}" for k, v in e.params.items())
            out.append(card([(name, f"{e.score:.0f}"), ("", changes)]))
    else:
        out.append(esc(t["discoveryNone"]))
    out.append(f"<i>{esc(t['discoveryNote'])}</i>")
    return "\n".join(out)


REGIME_TEXT = {
    "ru": {
        "title": "Смена фазы рынка",
        "sub": "4-часовые свечи",
        "bullish": "рост",
        "bearish": "падение",
        "sideways": "боковик",
        "uncertain": "неясно",
        "high": "высокая волатильность",
        "low": "низкая волатильность",
        "expansion": "волатильность растёт",
        "compression": "волатильность сжимается",
        "normal": "обычная волатильность",
    },
    "de": {
        "title": "Marktphase gewechselt",
        "sub": "4-Stunden-Kerzen",
        "bullish": "Aufwärtstrend",
        "bearish": "Abwärtstrend",
        "sideways": "seitwärts",
        "uncertain": "unklar",
        "high": "hohe Volatilität",
        "low": "niedrige Volatilität",
        "expansion": "Volatilität steigt",
        "compression": "Volatilität zieht sich zusammen",
        "normal": "normale Volatilität",
    },
    "en": {
        "title": "Market phase changed",
        "sub": "4-hour candles",
        "bullish": "uptrend",
        "bearish": "downtrend",
        "sideways": "sideways",
        "uncertain": "unclear",
        "high": "high volatility",
        "low": "low volatility",
        "expansion": "volatility rising",
        "compression": "volatility contracting",
        "normal": "normal volatility",
    },
}


def regime_changed(loc: str, changes: list[tuple]) -> str:
    """One card per pair: the market state before and now."""
    t = REGIME_TEXT[loc]

    def words(state: str) -> str:
        trend, vol = state.split("/")
        return f"{t.get(trend, trend)}, {t.get(vol, vol)}"

    out = [head("🧭", t["title"], t["sub"])]
    for symbol, old, new in changes:
        out.append(card([(symbol.split("/")[0], words(new)), ("←", words(old))]))
    return "\n".join(out)


PERF_TEXT = {
    "ru": {
        "title": "Качество торговли · 30 дней",
        "empty": "Сделок пока нет — оценивать нечего.",
        "trades": "Сделок",
        "expectancy": "Ожидание",
        "pf": "Profit factor",
        "win": "Доля прибыльных",
        "fees": "Комиссии от валовой прибыли",
        "slip": "Проскальзывание входа",
        "mfe": "Средний MFE / MAE",
        "kept": "Прибыльные удержали от MFE",
        "sortino": "Sortino",
        "dd": "Дней в просадке (макс.)",
    },
    "de": {
        "title": "Qualität des Handels · 30 Tage",
        "empty": "Noch keine Trades — nichts zu bewerten.",
        "trades": "Trades",
        "expectancy": "Erwartung",
        "pf": "Profit-Faktor",
        "win": "Trefferquote",
        "fees": "Gebühren vom Bruttogewinn",
        "slip": "Schlupf beim Einstieg",
        "mfe": "Mittl. MFE / MAE",
        "kept": "Gewinner behielten vom MFE",
        "sortino": "Sortino",
        "dd": "Tage im Drawdown (max.)",
    },
    "en": {
        "title": "Trading quality · 30 days",
        "empty": "No trades yet — nothing to judge.",
        "trades": "Trades",
        "expectancy": "Expectancy",
        "pf": "Profit factor",
        "win": "Win rate",
        "fees": "Fees of gross profit",
        "slip": "Entry slippage",
        "mfe": "Avg MFE / MAE",
        "kept": "Winners kept of MFE",
        "sortino": "Sortino",
        "dd": "Days in drawdown (max)",
    },
}


def performance_msg(loc: str, r: dict) -> str:
    """The weekly health card: expectancy in R, costs, excursions, drawdown time (check trades excluded)."""
    t = PERF_TEXT[loc]
    if not r["trades"]:
        return f"{head('📐', t['title'])}\n{esc(t['empty'])}"

    def num(v, fmt="{:.2f}", unit=""):
        return "—" if v is None else fmt.format(v) + unit

    rows = [
        (t["trades"], str(r["trades"])),
        (t["expectancy"], num(r["expectancy_r"], "{:+.2f}", " R")),
        (t["pf"], num(r["profit_factor"])),
        (t["win"], num(r["win_rate"], "{:.0f}", " %")),
        (t["fees"], num(r["fee_share_of_gross"], "{:.0f}", " %")),
        (t["slip"], num(r["slippage_pct_avg"], "{:+.3f}", " %")),
        (t["mfe"], f"{num(r['mfe_r_avg'], '{:+.2f}')} / {num(r['mae_r_avg'], '{:+.2f}')} R"),
        (t["kept"], num(None if r["winners_kept_of_mfe"] is None else r["winners_kept_of_mfe"] * 100, "{:.0f}", " %")),
        (t["sortino"], num(r["sortino"])),
        (t["dd"], f"{r['days_in_drawdown']:.0f} ({r['longest_drawdown_days']:.0f})"),
    ]
    return f"{head('📐', t['title'])}\n{card(rows)}"


STAGE_NAMES = {
    "ru": {"none": "не выбрана", "paper": "Paper (наблюдение)", "demo": "Demo", "paused": "приостановлена"},
    "de": {"none": "nicht gewählt", "paper": "Paper (Beobachtung)", "demo": "Demo", "paused": "pausiert"},
    "en": {"none": "not selected", "paper": "Paper (watching)", "demo": "Demo", "paused": "paused"},
}
DECISION_REASONS = {
    "ru": {
        "configured_by_user": "была включена тобой — сохраняется",
        "evaluation_pass": "прошла оценку (PASS)",
        "forward_confirmed": "сигналы в реальном времени подтвердили тест",
        "evaluation_lost_pass": "оценка больше не PASS",
        "forward_test": "проверка живыми сигналами в Paper",
        "fragile_to_costs": "результат исчезает при удвоенном проскальзывании",
        "family_unproven": "стратегия не зарабатывает по всем монетам вместе — возможно, удача",
        "family_proven": "стратегия доказана по всем монетам вместе — торгуется на каждой",
        "forward_negative": "сигналы в реальном времени в минусе",
        "evaluation_reject": "новая оценка: REJECT",
        "demo_losing_streak": "серия убытков в Demo",
        "demo_loss_limit": "убыток в Demo превысил лимит",
        "re_evaluated_pass": "повторная оценка снова PASS",
        "owner_forward_test": "включена тобой как проверка в Demo — история её не доказала",
        "owner_test_ended": "твоя проверка в Demo выключена",
    },
    "de": {
        "configured_by_user": "von dir eingeschaltet — bleibt",
        "evaluation_pass": "Bewertung bestanden (PASS)",
        "forward_confirmed": "Echtzeit-Signale bestätigen den Test",
        "evaluation_lost_pass": "Bewertung nicht mehr PASS",
        "forward_test": "Prüfung mit Echtzeit-Signalen in Paper",
        "fragile_to_costs": "Ergebnis verschwindet bei doppeltem Schlupf",
        "family_unproven": "Strategie verdient über alle Coins zusammen nichts — womöglich Glück",
        "family_proven": "Strategie über alle Coins zusammen belegt — handelt auf jeder",
        "forward_negative": "Echtzeit-Signale im Minus",
        "evaluation_reject": "neue Bewertung: REJECT",
        "demo_losing_streak": "Verlustserie im Demo",
        "demo_loss_limit": "Demo-Verlust über dem Limit",
        "re_evaluated_pass": "neue Bewertung wieder PASS",
        "owner_forward_test": "von dir als Prüfung im Demo eingeschaltet — die Historie belegt sie nicht",
        "owner_test_ended": "deine Prüfung im Demo ist beendet",
    },
    "en": {
        "configured_by_user": "switched on by you — kept",
        "evaluation_pass": "passed the evaluation (PASS)",
        "forward_confirmed": "real-time signals confirmed the test",
        "evaluation_lost_pass": "evaluation no longer PASS",
        "forward_test": "forward test with real-time signals in Paper",
        "fragile_to_costs": "the result is gone once slippage is doubled",
        "family_unproven": "the strategy does not earn over all coins together — possibly luck",
        "family_proven": "the strategy is proven over all coins together — it trades on each",
        "forward_negative": "real-time signals are negative",
        "evaluation_reject": "new evaluation: REJECT",
        "demo_losing_streak": "losing streak in demo",
        "demo_loss_limit": "demo loss over the limit",
        "re_evaluated_pass": "re-evaluation PASS again",
        "owner_forward_test": "switched on by you as a test in Demo — the history has not proven it",
        "owner_test_ended": "your test in Demo has ended",
    },
}
DECISION_ICON = {"paper": "🧪", "demo": "🟢", "paused": "⏸", "none": "•"}
DECISION_TITLE = {"ru": "Автоуправление стратегиями", "de": "Automatische Strategiewahl", "en": "Strategy management"}
DECISION_LABELS = {
    "ru": ("Оценка", "Сигналов вперёд", "Сделок Demo"),
    "de": ("Bewertung", "Signale seither", "Demo-Trades"),
    "en": ("Score", "Forward signals", "Demo trades"),
}


def decision_msg(loc: str, d) -> str:
    """One stage change of a (strategy, pair) with the reasons and the numbers behind it."""
    names, why = STAGE_NAMES[loc], DECISION_REASONS[loc]
    score_l, fwd_l, demo_l = DECISION_LABELS[loc]
    ev = d.evidence or {}
    title = (
        f"{strategy(d.strategy_id, loc)} · {d.symbol}: {names.get(d.stage_from, d.stage_from)} → "
        f"{names.get(d.stage_to, d.stage_to)}"
    )
    sub = ", ".join(why.get(r, r) for r in d.reasons)
    rows = []
    if ev.get("score") is not None:
        rows.append((score_l, f"{ev['score']:.0f} / 100 · {ev.get('evaluation') or '—'}"))
    if ev.get("forward_signals"):
        rows.append((fwd_l, f"{ev['forward_signals']} · {ev['forward_avg_r']:+.2f} R"))
    if ev.get("demo_trades"):
        rows.append((demo_l, f"{ev['demo_trades']} · {ev['demo_total_r']:+.2f} R"))
    out = head(DECISION_ICON.get(d.stage_to, "•"), DECISION_TITLE[loc]) + f"\n<b>{esc(title)}</b>\n<i>{esc(sub)}</i>"
    return out + (f"\n{card(rows)}" if rows else "")


WEEK_TEXT = {
    "ru": {
        "title": "Итоги недели",
        "result": "Результат",
        "trades": "Сделки",
        "wl": "Плюс / минус",
        "r": "Сумма в R",
        "uptime": "Бот онлайн",
        "combos": "Связок в торговле",
        "changes": "Изменения отбора",
        "none": "без изменений",
        "low": "Ноутбук часто был выключен — часть сигналов бот не видел.",
    },
    "de": {
        "title": "Wochenbilanz",
        "result": "Ergebnis",
        "trades": "Trades",
        "wl": "Gewinne / Verluste",
        "r": "Summe in R",
        "uptime": "Bot online",
        "combos": "Kombinationen im Handel",
        "changes": "Änderungen der Auswahl",
        "none": "keine",
        "low": "Der Rechner war oft aus — einen Teil der Signale hat der Bot nicht gesehen.",
    },
    "en": {
        "title": "Week in review",
        "result": "Result",
        "trades": "Trades",
        "wl": "Wins / losses",
        "r": "Total in R",
        "uptime": "Bot online",
        "combos": "Combinations trading",
        "changes": "Selection changes",
        "none": "none",
        "low": "The computer was often off — the bot missed part of the signals.",
    },
}


def weekly_msg(loc: str, w: dict) -> str:
    """Monday summary: the week's result, how long the bot was really watching, what the selection changed."""
    t = WEEK_TEXT[loc]
    names = STAGE_NAMES[loc]
    up = w.get("uptime")
    rows = [
        (t["result"], f"{signed(w['pnl'])} {w['currency']}"),
        (t["trades"], str(w["trades"])),
        (t["wl"], f"{w['wins']} / {w['trades'] - w['wins']}"),
        (t["r"], f"{w['sum_r']:+.2f} R"),
        (t["uptime"], "-" if up is None else f"{up:.0f} %"),
        (t["combos"], str(w["combos"])),
    ]
    lines = [head("🗓", t["title"]), card(rows), f"<b>{esc(t['changes'])}</b>"]
    changes = w.get("changes") or []
    if not changes:
        lines.append(esc(t["none"]))
    for c in changes[:10]:
        frm, to = names.get(c["from"], c["from"]), names.get(c["to"], c["to"])
        lines.append(f"• {esc(strategy(c['strategy'], loc))} · {esc(c['symbol'])}: {esc(frm)} → {esc(to)}")
    if up is not None and up < 90:
        lines += ["", f"<i>{esc(t['low'])}</i>"]
    return "\n".join(lines)
