# ATLAS — Roadmap

Статусы: `DONE` — работает и проверено, `IN PROGRESS`, `NEXT`, `PLANNED`.
После каждой фазы приложение остаётся рабочим; фаза закрыта, когда выполнены её критерии и тесты зелёные.

| Phase | Содержание | Статус |
|---|---|---|
| 0 | Аудит, архитектура, схема БД, дорожная карта | IN PROGRESS |
| 1 | Foundation | NEXT |
| 2 | Visual Learning Core | PLANNED |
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
- Docker Compose: gateway, web, api, worker, db, tunnel (профиль); лимиты памяти; healthchecks
- FastAPI-каркас: конфигурация, БД, Alembic, ошибки, лимиты запросов, очередь `jobs`
- Identity: регистрация (16+, согласие), вход, выход, сессии, профиль, язык интерфейса
- Next.js-каркас: дизайн-система, навигация (Home, Learn, Exams, Explore, Knowledge, Lab, Goals, Analytics), i18n en/de/ru
- Command Center: приветствие, быстрый старт (тема, вопрос, документ), «продолжить», честные пустые состояния; разделы будущих фаз помечены `PLANNED`
- AI Service Layer: адаптеры Claude и Gemini, конфигурация, журнал расходов, лимиты, статус `NOT CONFIGURED`
- Резервное копирование БД
- CI: lint, typecheck, тесты backend и frontend

**Критерий:** регистрация → вход → Command Center → выход работают в браузере; тесты изоляции данных зелёные.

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
