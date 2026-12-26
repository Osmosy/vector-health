# Что проверить повторно (для внешней проверки)

Коммит: `7b90202`. Хеши ниже — sha256 файлов в этом коммите: если присланный архив совпадает по ним, значит он не из кеша.

## Файлы

| Файл | Байт | sha256 |
|---|---|---|
| `README.md` | 26928 | `4bc5b91c3118c6ee…` |
| `NOTICE.md` | 15671 | `b75e2c7b20114b87…` |
| `AGENTS.md` | 10326 | `0424b3e5d2e80b06…` |
| `INSTALL.md` | 15011 | `d38fbcca2f83b03a…` |
| `agent-description.md` | 6814 | `920b8551986e802c…` |
| `scripts/validate.py` | 120780 | `4ecc28db1d73126c…` |
| `scripts/build_stats.py` | 14643 | `f3d3a46654a9137f…` |
| `scripts/stats.json` | 5773 | `460a756a804ed2f3…` |
| `scripts/broken_refs.py` | 44515 | `3c8eded9866123f6…` |
| `scripts/service_artifacts.py` | 11725 | `44225b6cfcd489d9…` |
| `scripts/refs.py` | 12625 | `b9b6b77b259c9a6a…` |
| `docs/broken-refs.md` | 49972 | `58df1182969696fa…` |
| `docs/tree-digest.json` | 513768 | `561883127f02be4d…` |
| `docs/trials-verified.json` | 4828 | `e2d97fbf98b97664…` |
| `tests/test_scripts.py` | 64960 | `63f4eeecfaf5b125…` |
| `tests/mutation_check.py` | 12660 | `bc5730d8cc8f00b2…` |
| `tests/run_offline.py` | 2826 | `0650da41909a0490…` |
| `skills/atrial-fibrillation-treatment/SKILL.md` | 13021 | `a3369865c38266d0…` |
| `.github/workflows/validate.yml` | 8850 | `77ae928ac4e16ff5…` |

## Ключевые числа

Все — из `scripts/stats.json`, который генерируется из дерева (`python3 scripts/build_stats.py --check` падает при расхождении):

- навыков всего 1541 = верхних 1513 + вложенных 28
- по источникам: aipoch=599, bioSkills=415, OpenClaw=388, openmed=74, Aperivue=59, own=4, anthropics=2
- уникальных навыков с ограничениями **126**: проприетарных шапок 117, Anthropic 9, Non-Commercial 2 (сумма видов 128 завышена: два NC — это один навык varCADD в двух местах, и он же входит в проприетарные)
- ссылок 3528, битых 492, категорий 11
- копий общих файлов: 5 | пар идентичных навыков: 4 | почти-дублей: 2
- файлов в `scripts/`: 23 (13 .py, 2 установщик, 8 JSON) | тестовых файлов: 3
- **проверок валидатора: 30** (число из прогона, сверяется в каждом документе)
- тестов: прогон `python3 tests/run_offline.py` (сеть заблокирована в процессе)

## Что изменилось с прошлой проверки

Шесть коммитов по плану `docs/fix-plan.md`: уборка служебных артефактов апстримов (1100 файлов, 8.4 МБ), сверка испытаний `atrial-fibrillation-treatment` по первоисточнику (Europe PMC), отказ перезаписывать отчёт деградировавшими числами, тесты без сети, происхождение вложенных навыков, числа из stats.json.

## Как проверить, не запуская репозиторий

- `docs/tree-digest.json` — по каждому навыку путь, sha256, размер SKILL.md, `name` из frontmatter, признак расхождения, наличие description, проприетарная шапка. Пересчёт навыков, вложенных, расхождений и шапок идёт по нему.
- `docs/trials-verified.json` — семь испытаний: журнал, год, том, страницы, PMID, тип публикации, цифра первичной точки.
- `docs/broken-refs.md` — инвентарь ссылок с категориями.
