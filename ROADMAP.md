# ATLAS — Roadmap

Статусы: `DONE` — работает и проверено, `IN PROGRESS`, `NEXT`, `PLANNED`.
После каждой фазы приложение остаётся рабочим; фаза закрыта, когда выполнены её критерии и тесты зелёные.

| Phase | Содержание | Статус |
|---|---|---|
| 0 | Аудит, архитектура, схема БД, дорожная карта | DONE |
| 1 | Foundation | DONE (ждёт проверки в CI) |
| 2 | Visual Learning Core | NEXT |
| 3 | Visualization Engine | PLANNED |
| 4 | Adaptive Learning | PLANNED |
| 5 | Exam Preparation | PLANNED |
| 6 | Knowledge Ecosystem | PLANNED |
| 7 | Intelligence & Discovery | PLANNED |
| 8 | Advanced Lab | PLANNED |
| 9 | Production Readiness | PLANNED |

## Phase 0 — Audit
- [x] Аудит окружения → `PROJECT_AUDIT.md`
- [x] Архитектура → `ATLAS_ARCHITECTURE.md`
- [x] Схема БД для MVP → `DATABASE_SCHEMA.md`
- [x] Дизайн-система → `DESIGN_SYSTEM.md`
- [x] `.env.example`, `DEVELOPMENT_LOG.md`

## Phase 1 — Foundation
- [x] Docker Compose: gateway (Caddy), web, api, worker, db, backup, tunnel (профиль); лимиты памяти; healthchecks
- [x] FastAPI: конфигурация, БД, Alembic (миграция `0001`), единый формат ошибок, лимиты запросов в PostgreSQL, очередь `jobs` + worker
- [x] Identity: регистрация (16+, три согласия), вход, выход, сессии и их отзыв, смена пароля, профиль, экспорт данных, удаление аккаунта
- [x] Next.js 16: дизайн-система, навигация (8 разделов, мобильное меню), i18n en/de/ru
- [x] Command Center: приветствие, цель из профиля, статус AI, разделы будущих фаз честно помечены `PLANNED`
- [x] AI Service Layer: адаптеры Claude (SDK 1.17) и Gemini, роли, проверка JSON-схемы с одним исправлением, запасной провайдер, кэш, журнал расходов, бюджет месяца и дневной лимит, `NOT CONFIGURED`
- [x] Резервное копирование БД (ежедневно, 14 копий)
- [x] CI: GitHub Actions — ruff, pytest на PostgreSQL, eslint, vitest, сборка, typecheck
- [ ] Проверка e-mail и сброс пароля по почте — нужен SMTP (перенесено)

**Проверено:** 27 тестов backend, 5 тестов frontend, сквозная проверка через gateway (19 шагов: вход, страницы, CSRF, экспорт, удаление), стек в покое ~250 МБ RAM.

## Phase 2 — Visual Learning Core (ядро MVP)
- Ввод темы, вопроса, текста; загрузка PDF, DOCX, PPTX, TXT, MD (drag and drop, несколько файлов, прогресс)
- Извлечение текста по страницам, OCR (Tesseract) для сканов и фото, проверка результата пользователем
- Анализ материала → структура темы (понятия, связи, предварительные знания)
- Генерация урока по стадиям, просмотр урока, ссылки на страницы источника
- Визуализации: `concept_map`, `process_steps`, `comparison`
- AI Teacher в контексте урока: «проще», «пример», «почему», «подсказка», «проверь меня»
- Задания и проверка, разбор ошибок, сохранение результатов, продолжение с места остановки
- Базовое повторение FSRS

**Критерий:** E2E-сценарии 1 и 2 из мастер-промпта (тема → урок → проверка; PDF → урок → AI Teacher по документу → тест).

## Phase 3 — Visualization Engine
`function_graph`, 8 стартовых симуляций с формулами и тестами, `timeline`, базовое 3D, проверка конфигураций.

## Phase 4 — Adaptive Learning
Состояние знаний по понятию, классификация ошибок, адаптивные объяснения и сложность, перемешанная практика, рекомендации с объяснением причины.

## Phase 5 — Exam Preparation
Экзаменационная программа, анализ программы, карта знаний экзамена, план по дням с пересчётом, тренировка, симулятор с таймером, рубрики, готовность с диапазоном уверенности.

## Phase 6–9
Knowledge Universe и Memory Core (семантический поиск при наличии эмбеддингов) → AI Mentor, Discovery, Skills, Mission Control → расширенная лаборатория и портфолио → аудит безопасности, производительность, мониторинг, перенос на VPS.

## MVP
Phase 1 + Phase 2 + `function_graph` и одна симуляция из Phase 3 (интерактивная модель с параметрами). MVP — это не готовая платформа.
