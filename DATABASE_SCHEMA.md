# ATLAS — схема базы данных

PostgreSQL 17. Миграции — Alembic. Первичные ключи — UUID; у каждой таблицы `created_at`, у изменяемых — `updated_at` (`timestamptz`).
Таблицы создаются по мере фаз; ниже — то, что нужно для MVP (Phase 1–2), остальное — в конце.

Правила:
- Все пользовательские данные имеют `owner_id → users.id ON DELETE CASCADE`; удаление аккаунта удаляет всё.
- JSONB — только для действительно динамических структур (конфигурация визуализации, параметры симуляции, рубрика). Понятия, вопросы, попытки — нормальные таблицы.
- Перечисления — `text` + `CHECK`, чтобы новые значения не требовали `ALTER TYPE`.

## ERD (MVP)

```mermaid
erDiagram
  users ||--|| user_profiles : has
  users ||--o{ sessions : has
  users ||--o{ user_consents : gives
  users ||--o{ learning_topics : owns
  users ||--o{ uploaded_documents : uploads
  uploaded_documents ||--o{ document_pages : has
  document_pages ||--o{ document_chunks : split
  learning_topics ||--o{ topic_documents : uses
  uploaded_documents ||--o{ topic_documents : in
  learning_topics ||--o{ concepts : contains
  concepts ||--o{ concept_relationships : from
  learning_topics ||--o{ lessons : has
  lessons ||--o{ lesson_sections : has
  lesson_sections ||--o{ visualizations : shows
  lessons ||--o{ quiz_questions : checks
  quiz_questions ||--o{ question_options : has
  users ||--o{ assessment_attempts : makes
  assessment_attempts ||--o{ assessment_answers : contains
  users ||--o{ concept_mastery : has
  users ||--o{ review_cards : has
  users ||--o{ learning_events : logs
  users ||--o{ ai_conversations : has
  ai_conversations ||--o{ ai_messages : has
  users ||--o{ ai_usage_logs : spends
```

## Identity (Phase 1)

| Таблица | Поля | Ограничения и индексы |
|---|---|---|
| `users` | id, email, password_hash, status (`active`/`disabled`), email_verified_at, last_login_at | `UNIQUE lower(email)` |
| `user_profiles` | user_id PK/FK, display_name, interface_locale (`en`/`de`/`ru`), learning_locale, education_level, goal_text, birth_year | `CHECK birth_year` → 16+ при регистрации |
| `sessions` | id, user_id, token_hash, created_at, last_seen_at, expires_at, revoked_at, user_agent | `UNIQUE token_hash`, индекс (user_id) |
| `user_consents` | id, user_id, kind (`terms`/`privacy`/`ai_processing`), version, granted_at, revoked_at | индекс (user_id, kind) |
| `rate_limits` | key, window_start, count | PK (key, window_start) |
| `jobs` | id, owner_id, kind, payload JSONB, status (`queued`/`running`/`done`/`failed`), attempts, error, run_after, started_at, finished_at | индекс (status, run_after) |
| `audit_log` | id, user_id, action, target, ip_hash, created_at | индекс (user_id, created_at) |

## Документы (Phase 2)

| Таблица | Поля | Примечание |
|---|---|---|
| `uploaded_documents` | id, owner_id, title, original_name, mime, size_bytes, sha256, storage_key, status (`uploaded`/`extracting`/`ready`/`failed`), page_count, language, error | `UNIQUE (owner_id, sha256)` — повтор не загружается дважды |
| `document_pages` | id, document_id, page_no, text, ocr (bool), confidence | `UNIQUE (document_id, page_no)` |
| `document_chunks` | id, document_id, page_id, ord, heading, text, tsv tsvector | GIN-индекс по `tsv`; позже — `embedding vector` |

Файлы хранятся в томе `uploads` под случайным `storage_key`, а не под исходным именем.

## Учебное содержание (Phase 2)

| Таблица | Поля | Примечание |
|---|---|---|
| `subjects` | id, slug, name_key | справочник дисциплин, расширяется без кода |
| `learning_topics` | id, owner_id, subject_id, title, description, level, language, source_kind (`topic`/`question`/`text`/`document`), status, analysis_version | |
| `topic_documents` | topic_id, document_id | PK (topic_id, document_id) |
| `concepts` | id, topic_id, name, definition, kind (`concept`/`definition`/`formula`/`example`), origin (`source`/`supplement`/`analogy`/`uncertain`), source_chunk_id, page_no | индекс (topic_id) |
| `concept_relationships` | id, topic_id, from_id, to_id, relation (`prerequisite`/`part_of`/`causes`/`example_of`/`related`), source_chunk_id | `UNIQUE (from_id, to_id, relation)`, `CHECK from_id <> to_id` |
| `lessons` | id, topic_id, ord, title, objectives text[], estimated_minutes, status (`draft`/`ready`) | `UNIQUE (topic_id, ord)` |
| `lesson_sections` | id, lesson_id, ord, stage (`hook`/`intuition`/`visual`/`deep`/`explore`/`practice`/`recall`/`challenge`/`summary`), body_md, concept_ids uuid[] | `UNIQUE (lesson_id, ord)` |
| `visualizations` | id, section_id, kind (`concept_map`/`process_steps`/`comparison`/`function_graph`/`simulation`/`timeline`/`model_3d`), config JSONB, config_version, alt_text | config проверяется схемой своего типа |

## Проверка и обучение (Phase 2)

| Таблица | Поля | Примечание |
|---|---|---|
| `quiz_questions` | id, lesson_id, concept_id, kind (`single`/`multiple`/`short`/`numeric`/`order`/`match`/`explain`), prompt_md, answer JSONB, rubric JSONB, difficulty, explanation_md | answer и rubric зависят от типа задания |
| `question_options` | id, question_id, ord, text, is_correct | для single, multiple, order, match |
| `assessment_attempts` | id, owner_id, lesson_id, kind (`practice`/`check`/`review`), started_at, finished_at, score | |
| `assessment_answers` | id, attempt_id, question_id, response JSONB, correct (bool, null для ожидающих оценки), score, confidence (1–4), error_type, feedback_md, graded_by (`rule`/`ai`) | |
| `concept_mastery` | owner_id, concept_id, state (`new`/`learning`/`mastered`/`review_due`/`needs_practice`), evidence_count, last_result_at | PK (owner_id, concept_id) |
| `review_cards` | id, owner_id, concept_id, question_id, fsrs_state, stability, difficulty, due_at, last_review_at, reps, lapses | индекс (owner_id, due_at) |
| `learning_events` | id, owner_id, kind, topic_id, lesson_id, payload JSONB, created_at | основа честной аналитики |
| `lesson_progress` | owner_id, lesson_id, last_section_id, completed_at | PK (owner_id, lesson_id) — «продолжить с места» |

## AI (Phase 1–2)

| Таблица | Поля |
|---|---|
| `ai_conversations` | id, owner_id, lesson_id, role, title |
| `ai_messages` | id, conversation_id, sender (`user`/`assistant`), content_md, cited_chunk_ids uuid[] |
| `ai_usage_logs` | id, owner_id (nullable для системных задач), provider, model, task, input_tokens, output_tokens, cost_micros, duration_ms, status, error_code, cache_hit |
| `ai_cache` | key (sha256), task, model, response JSONB, created_at, expires_at |

## Позже

- **Phase 4:** `error_patterns`, расширение `concept_mastery` (отложенное вспоминание, перенос).
- **Phase 5:** `exams`, `exam_profiles`, `exam_syllabi`, `exam_topics`, `exam_plans`, `exam_sessions`, `exam_results`, `assessment_rubrics`.
- **Phase 6:** `knowledge_nodes`, `knowledge_edges` (из реальных объектов), `user_notes`, `user_collections`, `user_memories`, эмбеддинги в `document_chunks`.
- **Phase 7–8:** `skills`, `user_skills`, `skill_assessments`, `goals`, `missions`, `mission_tasks`, `daily_discoveries`, `experiments`, `experiment_runs`, `experiment_observations`.
