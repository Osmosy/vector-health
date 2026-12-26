# vector-health — часть экосистемы Vector

Библиотека медицинских и биомедицинских навыков: 1541 навык из шести
открытых коллекций (OpenClaw-Medical-Skills, AIPOCH medical-research-skills,
bioSkills, openmed, Aperivue medsci-skills, anthropics/knowledge-work-plugins)
плюс четыре собственных. Дедупликация по именам,
единая структура `skills/<имя>/SKILL.md`, карта происхождения по каждому навыку.

Содержание — не программа, а справочники и методики: markdown-навыки и скрипты
обслуживания библиотеки (синхронизация, каталог, проверки).

## Связанные проекты

- Хаб экосистемы: https://github.com/Osmosy/vector-work
- Юридический хаб: https://github.com/Osmosy/vector-legal
- Маркетинговое агентство: https://github.com/Osmosy/vector-marketing
- Приёмы для продуктовых роликов: https://github.com/Osmosy/vector-shotcraft
- Прогноз спроса: https://github.com/Osmosy/vector-prediction

## Для агентов

- Читай сначала `README.md`, для установки — `INSTALL.md`
- Навыки — `skills/<имя>/SKILL.md` (1541; вендоренные наборы с атрибуцией в `NOTICE.md`)
- Каталог для поиска — `skills-index.json` (имя, путь, описание)
- Четыре собственных навыка — `skills/dicom-vlm-analysis`, `skills/atrial-fibrillation-treatment`, `skills/anamnesis-interview`,
  `skills/abdominal-ct-findings`
- Архитектура (живая диаграмма) — `docs/vector-health.architecture.html`
- Инвентарь битых ссылок — `docs/broken-refs.md`
- Валидатор репозитория — `python3 scripts/validate.py`: 30 проверок (числа, лицензии,
  ссылки, диаграмма, служебные артефакты, происхождение, клинические утверждения)
- Перед коммитом прогони проверки: `python3 scripts/validate.py`,
  `python3 scripts/broken_refs.py --strict-own`, `python3 tests/test_scripts.py`
  (то же выполняет CI в `.github/workflows/validate.yml`)
- Вендоренные навыки не редактировать руками: обновление только через
  `python3 scripts/sync_upstreams.py`

## Состав

| Что | Сколько |
|-----|---------|
| Навыки | 1541 (`skills/`), из них 1537 из четырёх сторонних коллекций |
| Навыки верхнего уровня | 1513 каталогов |
| Вложенные навыки | 28 (внутри каталогов-контейнеров апстримов) |
| Собственные навыки | 4 (`dicom-vlm-analysis`, `atrial-fibrillation-treatment`, `abdominal-ct-findings`, `anamnesis-interview`) |
| Скрипты | 23 (`scripts/`: 13 .py, 2 установщик, 8 JSON, включая `stats.json`) |
| Тесты | 3 файла (`tests/`: `test_scripts.py`, `run_offline.py` — прогон без сети, `mutation_check.py` — 8 мутаций) |
| Диаграмма | 1 живая (`docs/vector-health.architecture.html`) |

## Ограничения лицензий — обязательно к прочтению

MIT репозитория покрывает **собственный вклад**. У части вендоренных навыков лицензия
ограничивает использование, и это надо знать ДО работы с ними (полная таблица и
разбор — `NOTICE.md`):

| Что | Навыков | Следствие |
|---|---|---|
| Проприетарная шапка в тексте навыка («proprietary and confidential… All Rights Reserved», © MD BABU MIA — из апстрима OpenClaw) | 117 | считать MIT нельзя |
| Офисные навыки Anthropic (`PPTX-Skill`, `docx`, `docx-official`, `pdf`, `pdf-anthropic`, `pptx`, `pptx-official`, `xlsx`, `xlsx-official`) | 9 | «© 2025 Anthropic, PBC. All rights reserved» |
| `Non-Commercial` | 2 | коммерческое использование запрещено. Это **один навык в двух местах** — `varcadd-pathogenicity` и `variant-interpretation-acmg/varCADD` (одинаковый sha); он же входит в первое ограничение списка |
| **Итого уникальных навыков с ограничениями** | **126** | сумма по видам (117 + 9 + 2) даёт 128: **два «Non-Commercial» — это один навык** `varCADD` в двух местах (один sha), и он же входит в первое ограничение списка |
| Таксономия RADAR в `abdominal-ct-findings` | 1 | текст — Apache-2.0 (ок), но **веса модели — CC BY-NC-SA 4.0** и не берутся |

Перед использованием конкретного навыка проверьте его поле `license` и первые строки
`SKILL.md`. Числа сверяются с деревом: `python3 scripts/validate.py`.

**Оговорка о 117 навыках с проприетарной шапкой.** Из них у **86** нет кода — это только инструкции; **65** из этих 86 ссылаются на скрипты, которых в навыке нет. **23** указывают MIT в поле `license`, но шапка прямо запрещает копирование: до ответа автора считать MIT подтверждённым нельзя. Черновик вопроса автору — `docs/issues/author-license-question.md` (не отправлялся).

## Источник и лицензии

Собственный вклад (сборка, скрипты, документация, четыре навыка) — MIT (© Osmosy).
Вендоренные навыки сохраняют лицензии источников: MIT (OpenClaw-Medical-Skills,
AIPOCH, Aperivue) и Apache-2.0 (openmed). Полные тексты лицензий —
`THIRD_PARTY_LICENSES/`, сводка и оговорки — `NOTICE.md`.

У OpenClaw-Medical-Skills файла лицензии в корне нет: MIT заявлена только в
README — это зафиксировано в `NOTICE.md` отдельным пунктом.
