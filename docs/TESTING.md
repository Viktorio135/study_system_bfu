# Тестирование

## 1. Запуск

```bash
# unit + integration (по умолчанию)
pytest

# только линт
ruff check .

# e2e (опционально, нужен Chromium)
uv pip install -e ".[dev,e2e]"
playwright install chromium
RUN_E2E=1 pytest -m e2e
```

Тесты изолированы от `.env`: `tests/conftest.py` принудительно включает
`asr_provider=mock`, `llm_provider=mock`, `tts_provider=browser`,
`embedding_provider=hashing`. Реальные модели в тестах не загружаются.

## 2. Структура

| Уровень | Файлы |
|---|---|
| Smoke / каркас | `test_smoke.py` |
| БД и миграции | `test_db_models.py`, `test_migrations.py` |
| Студенты | `test_students_api.py` |
| Лабы и вопросы | `test_labs_api.py` |
| Методички и чанки | `test_manuals_api.py`, `test_manual_processing.py` |
| Эмбеддинги и RAG | `test_embeddings.py`, `test_rag.py` |
| Предобработка | `test_preprocessing_api.py` |
| Аудио и ASR/TTS | `test_audio.py` |
| Идентификация | `test_identity.py` |
| Защита | `test_defense.py`, `test_offline_cycle.py` |
| Оценивание | `test_grading.py` |
| История и протоколы | `test_attempts_api.py`, `test_attempts_history.py` |
| Настройки | `test_settings_api.py` |
| E2E (опционально) | `tests/e2e/test_student_ui.py` |

## 3. Матрица покрытия ТЗ

| Требование | Что проверяется | Тесты |
|---|---|---|
| T-01 | Импорт CSV/XLSX, заголовки, дубликаты, частичный импорт, экспорт | `test_students_api.py` |
| T-02 | PDF/DOCX/TXT, извлечение, чанки, битый PDF | `test_manuals_api.py`, `test_manual_processing.py` |
| T-03 | Разное количество вопросов у лаб | `test_defense.py::test_question_counts_from_lab_settings`, `test_labs_api.py` |
| T-04 | Перечень преподавателя, импорт TXT/CSV, дедупликация | `test_labs_api.py` |
| T-05 | Автогенерация вопросов из материалов | `test_preprocessing_api.py` |
| T-06 | Значение по умолчанию — 3 вопроса | `test_labs_api.py::test_create_lab_defaults_and_list`, `test_defense.py::test_question_counts_from_lab_settings` |
| T-07 | ≥10 фраз на ФИО/группу/номер лабы, ошибки ASR | `test_identity.py` |
| T-08 | Изоляция индекса по лабе, готовность материалов | `test_rag.py::test_indexes_are_isolated_per_lab`, `test_identity.py` |
| T-09 | Ответы разного качества | `test_grading.py`, `test_defense.py` |
| T-10 | Формирование уточняющих вопросов и лимит | `test_defense.py::test_followup_flow` |
| T-11 | Эталонные кейсы оценивания | `test_grading.py` |
| T-12 | Итоговая оценка 2–5 | `test_grading.py`, `test_defense.py::test_full_defense_cycle` |
| T-13 | Сохранение оригиналов и WAV | `test_attempts_api.py::test_audio_saved_combined_and_served` |
| T-14 | Полнота протокола TXT/PDF | `test_attempts_api.py::test_protocol_generated_and_downloadable` |
| T-15 | Повторные попытки, другие вопросы | `test_defense.py::test_next_attempt_prefers_unused_questions`, `test_attempts_history.py` |
| T-16 | История, фильтры, статистика, динамика | `test_attempts_history.py` |
| T-17 | Полный цикл без сети | `test_offline_cycle.py` + ручной сценарий ниже |
| T-18 | Unit + integration + e2e | все тесты, `tests/e2e/test_student_ui.py` |
| T-19 | Ручные приёмочные сценарии | раздел 5 |

## 4. Офлайн-проверка

1. Построить индекс и подготовить лабу (методичка + вопросы).
2. Отключить сеть/Wi‑Fi.
3. Перезапустить приложение (`bash run.sh`) — миграции и запуск локальны.
4. Пройти полный цикл: идентификация → вопросы → ответы → уточнения →
   оценка → протокол → аудио.
5. Убедиться, что внешние LLM не вызываются (провайдер `mock`/`ollama`).

Автоматическая часть: `pytest tests/test_offline_cycle.py` — блокирует
`httpx.get/post` и проходит защиту с локальными mock-провайдерами, FAISS,
PDF-протоколом.

## 5. Ручные приёмочные сценарии (T-19)

1. Импорт CSV с корректными, пустыми и дублирующимися строками.
2. Загрузка PDF/DOCX/TXT; проверка чанков и предпросмотра.
3. Настройка лабы: 1, 3 и 4 вопроса; перечень вручную и импортом.
4. Предобработка: генерация вопросов, правка эталона/ключевых слов.
5. Идентификация голосом: корректная фраза, ошибка, неизвестный студент,
   повтор.
6. Защита с ответами разного качества: уточнения, лимит, итоговая оценка.
7. Ручная корректировка оценки; в протоколе есть «изменено вручную».
8. Прослушивание аудио, скачивание TXT/PDF.
9. Фильтры истории, динамика, повторная попытка с другими вопросами.
10. Полный цикл при отключённой сети.
11. Три реальные защиты (включая повторную) с протоколами и аудио.

## 6. Ограничения

- E2E использует fake-микрофон Chromium и mock-ASR, проверяет UI и сквозной
  сценарий, но не качество реального распознавания.
- Качество реальных faster-whisper/Ollama проверяется вручную на целевой
  машине (T-09, T-11, T-17).
- PDF-протокол использует системный TTF (Arial/DejaVu); при отсутствии
  кириллического шрифта PDF формируется, но текст может быть нечитаемым.
