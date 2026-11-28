# ATLAS

Personal AI Learning Universe: материал превращается в интерактивный урок, который объясняет, показывает, тренирует и проверяет.
**Explain → Demonstrate → Train → Verify.**

Статус: **Phase 1 готова** — вход, Command Center, AI-слой, инфраструктура. Обучающие функции начинаются в Phase 2. См. [ROADMAP.md](ROADMAP.md).

## Документы

| Файл | О чём |
|---|---|
| [ATLAS_ARCHITECTURE.md](ATLAS_ARCHITECTURE.md) | Сервисы, модули, потоки данных, AI-слой, безопасность |
| [ROADMAP.md](ROADMAP.md) | Фазы, статусы, критерии завершения, MVP |
| [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) | Таблицы MVP и ERD |
| [DESIGN_SYSTEM.md](DESIGN_SYSTEM.md) | Цвета, типографика, компоненты, рабочая область урока |
| [PROJECT_AUDIT.md](PROJECT_AUDIT.md) | Окружение и риски |
| [SECURITY.md](SECURITY.md) | Модель угроз, приватность, резервные копии |
| [DEVELOPMENT_LOG.md](DEVELOPMENT_LOG.md) | Что сделано и почему |

## Запуск

1. Скопировать `.env.example` в `.env`, задать `POSTGRES_PASSWORD`, `SECRET_KEY` (и тот же пароль в `DATABASE_URL`).
2. `docker compose up -d` — сайт на http://localhost:8080 (миграции применяются при старте api).
3. Внешний доступ: `CLOUDFLARE_TUNNEL_TOKEN` в `.env`, затем `docker compose --profile tunnel up -d`.
4. AI: `ANTHROPIC_API_KEY` или `GEMINI_API_KEY` в `.env`, затем `docker compose up -d api worker`.

| Команда | Что делает |
|---|---|
| `docker compose --profile test run --rm api-test` | ruff и pytest backend на отдельной базе `atlas_test` |
| `cd apps/web && npm run lint && npm test && npm run build && npm run typecheck` | проверки frontend |
| `docker compose logs -f api worker` | журналы |

Резервные копии — `./backups`, восстановление описано в [SECURITY.md](SECURITY.md).
