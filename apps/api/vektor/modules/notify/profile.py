"""The Telegram bot's public profile: name, descriptions, command menu and menu button.

The bot token was used by earlier projects, which left their own name, descriptions, command list and a web-app
menu button behind. On every worker start the profile is compared with what VEKTOR needs and only differences are
written (Telegram rate-limits these calls, renaming especially).
"""

import logging

log = logging.getLogger("vektor.telegram")

NAME = "VEKTOR"
# language code "" is the default every other language falls back to
LANGS = ("", "ru", "de", "en", "uk")
DESCRIPTION = {
    "": (
        "VEKTOR is a personal trading assistant for crypto.\n\n"
        "It reports every trade of your bot with its result, sends a daily summary and statistics, and warns you "
        "when a protection triggers or something fails.\n\n"
        "To connect: VEKTOR → Settings → Telegram → Get code, then send /start CODE here."
    ),
    "ru": (
        "VEKTOR — личный торговый ассистент для криптовалют.\n\n"
        "Сообщает о каждой сделке бота с результатом, присылает итог дня и статистику, предупреждает о "
        "срабатывании защиты и сбоях.\n\n"
        "Подключение: VEKTOR → Настройки → Telegram → «Получить код», затем отправь сюда /start КОД."
    ),
    "de": (
        "VEKTOR ist ein persönlicher Trading-Assistent für Krypto.\n\n"
        "Meldet jeden Trade deines Bots mit Ergebnis, schickt Tagesbilanz und Statistik und warnt, wenn ein Schutz "
        "greift oder etwas ausfällt.\n\n"
        "Verbinden: VEKTOR → Einstellungen → Telegram → Code holen, dann hier /start CODE senden."
    ),
    "uk": "",  # an earlier project left a Ukrainian text: removed, the default applies
}
SHORT = {
    "": "VEKTOR: trades, statistics and capital protection — straight to your chat.",
    "ru": "VEKTOR: сделки, статистика и защита капитала — прямо в чате.",
    "de": "VEKTOR: Trades, Statistik und Kapitalschutz — direkt im Chat.",
    "uk": "",
}
COMMANDS = {
    "": [
        ("status", "What the bot is doing"),
        ("position", "Open positions"),
        ("stats", "Statistics"),
        ("today", "Today's result"),
        ("balance", "Capital"),
        ("signals", "Latest signals"),
        ("pause", "Pause new trades"),
        ("stop", "Emergency stop: sell everything"),
        ("help", "Help"),
    ],
    "ru": [
        ("status", "Что делает бот"),
        ("position", "Открытые позиции"),
        ("stats", "Статистика"),
        ("today", "Итог дня"),
        ("balance", "Капитал"),
        ("signals", "Последние сигналы"),
        ("pause", "Пауза новых сделок"),
        ("stop", "Экстренная остановка: продать всё"),
        ("help", "Помощь"),
    ],
    "de": [
        ("status", "Was der Bot tut"),
        ("position", "Offene Positionen"),
        ("stats", "Statistik"),
        ("today", "Tagesbilanz"),
        ("balance", "Kapital"),
        ("signals", "Letzte Signale"),
        ("pause", "Neue Trades pausieren"),
        ("stop", "Notstopp: alles verkaufen"),
        ("help", "Hilfe"),
    ],
}
OTHER_SCOPES = ("all_private_chats", "all_group_chats", "all_chat_administrators")


def sync_profile(call) -> list[str]:
    """Bring the bot's profile in line with VEKTOR. Returns what was changed (for the log)."""
    changed = []
    if call("getMyName").get("name") != NAME:
        call("setMyName", name=NAME)
        changed.append("name")
    for lang in LANGS[1:]:
        if call("getMyName", language_code=lang).get("name"):
            call("setMyName", name="", language_code=lang)
            changed.append(f"name:{lang}")
    for lang in LANGS:
        # a language without its own text shows the default; Telegram may report either "" or the default then
        want = DESCRIPTION.get(lang, "")
        have = call("getMyDescription", language_code=lang).get("description", "")
        if have != want and not (lang and not want and have == DESCRIPTION[""]):
            call("setMyDescription", description=want, language_code=lang)
            changed.append(f"description:{lang or 'default'}")
        want = SHORT.get(lang, "")
        have = call("getMyShortDescription", language_code=lang).get("short_description", "")
        if have != want and not (lang and not want and have == SHORT[""]):
            call("setMyShortDescription", short_description=want, language_code=lang)
            changed.append(f"short:{lang or 'default'}")
    default_cmds = [{"command": c, "description": d} for c, d in COMMANDS[""]]
    for lang in LANGS:
        want = [{"command": c, "description": d} for c, d in COMMANDS.get(lang, [])]
        have = call("getMyCommands", scope={"type": "default"}, language_code=lang)
        have = [{"command": c["command"], "description": c["description"]} for c in have]
        if have != want and not (lang and not want and have == default_cmds):
            if want:
                call("setMyCommands", commands=want, scope={"type": "default"}, language_code=lang)
            else:
                call("deleteMyCommands", scope={"type": "default"}, language_code=lang)
            changed.append(f"commands:{lang or 'default'}")
        for scope in OTHER_SCOPES:
            if call("getMyCommands", scope={"type": scope}, language_code=lang):
                call("deleteMyCommands", scope={"type": scope}, language_code=lang)
                changed.append(f"commands:{scope}:{lang or 'default'}")
    want_button = menu_button()
    have = call("getChatMenuButton")
    if have.get("type") != "web_app" or (have.get("web_app") or {}).get("url") != want_button["web_app"]["url"]:
        call("setChatMenuButton", menu_button=want_button)  # the bot's button opens VEKTOR inside Telegram
        changed.append("menu_button")
    return changed


def menu_button() -> dict:
    """The default button next to the message field: VEKTOR as a Telegram Mini App."""
    from vektor.core.config import get_settings

    return {"type": "web_app", "text": NAME, "web_app": {"url": f"{get_settings().app_url.rstrip('/')}/tg"}}


def reset_chat_buttons(call) -> list[str]:
    """Linked chats that got their own button earlier follow the default (the Mini App) again."""
    from sqlalchemy import select

    from vektor.core.db import new_session
    from vektor.modules.notify.models import TelegramLink

    with new_session() as db:
        chats = list(db.scalars(select(TelegramLink.chat_id)))
    changed = []
    for chat in chats:
        if call("getChatMenuButton", chat_id=chat).get("type") == "commands":
            call("setChatMenuButton", chat_id=chat, menu_button={"type": "default"})
            changed.append("chat_menu_button")
    return changed


def sync_on_start() -> None:
    from vektor.modules.notify import service

    if not service.configured():
        return
    try:
        changed = sync_profile(service.call)
        changed += reset_chat_buttons(service.call)
        if changed:
            log.info("telegram profile updated: %s", ", ".join(changed))
    except Exception:  # noqa: BLE001 - a profile detail must never keep the worker from starting
        log.warning("telegram profile sync failed", exc_info=True)
